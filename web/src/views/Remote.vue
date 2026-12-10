<template>
  <div class="remote">
    <div class="toolbar">
      <el-tag :type="online ? 'success' : 'danger'">{{ online ? '在线' : '离线' }}</el-tag>

      <el-switch v-model="autoOn" size="small" active-text="自动刷新" @change="onAutoToggle" />

      <el-radio-group v-model="interval" size="small" :disabled="!autoOn" @change="onIntervalChange">
        <el-radio-button :value="3000">慢</el-radio-button>
        <el-radio-button :value="1500">标准</el-radio-button>
        <el-radio-button :value="800">快</el-radio-button>
        <el-radio-button :value="0">超快</el-radio-button>
      </el-radio-group>

      <span v-if="autoOn && refreshing" class="spinner"></span>
      <span v-else-if="autoOn && !paused && nextIn > 0" class="hint">下一帧 {{ nextIn }}s</span>
      <span v-if="autoOn && paused" class="hint paused">已暂停：{{ pausedReason }}</span>

      <el-button size="small" @click="showInput = true">输入</el-button>
      <el-button size="small" @click="snapshotNow">截屏</el-button>
      <el-button size="small" @click="key('back')">返回</el-button>
      <el-button size="small" @click="key('home')">主页</el-button>
      <el-button size="small" @click="key('vol_up')">音量 +</el-button>
      <el-button size="small" @click="key('vol_down')">音量 -</el-button>
      <el-button size="small" type="danger" plain @click="kick">断开</el-button>
    </div>

    <div
      ref="screenEl"
      class="screen"
      @pointerdown="onPointerDown"
      @pointermove="onPointerMove"
      @pointerup="onPointerUp"
      @pointercancel="onPointerCancel"
    >
      <img v-if="imgUrl" :src="imgUrl" class="shot" draggable="false" />
      <el-empty v-else description="点击「截屏」查看画面" />
    </div>

    <el-dialog v-model="showInput" title="发送文字到被控端" width="420px">
      <el-input
        v-model="inputText"
        type="textarea"
        :rows="3"
        :maxlength="512"
        show-word-limit
        placeholder="先在被控端点击输入框聚焦，再在这里发送"
      />
      <el-checkbox v-model="inputEnter" style="margin-top: 8px">发送后按回车</el-checkbox>
      <template #footer>
        <el-button @click="showInput = false">取消</el-button>
        <el-button type="primary" @click="sendText">发送</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, onMounted, onBeforeUnmount } from 'vue'
import { ElMessage } from 'element-plus'
import { RemoteSocket } from '../ws'
import { kickDevice } from '../api'

const props = defineProps({ device: { type: Object, required: true } })
const emit = defineEmits(['refresh', 'auth-expired'])

const online = ref(props.device.online === 1 || props.device.online === true)
const imgUrl = ref('')
const screenEl = ref(null)

const autoOn = ref(false)
const interval = ref(1500)
const refreshing = ref(false)
const nextIn = ref(0)
const paused = ref(false)
const pausedReason = ref('')

const showInput = ref(false)
const inputText = ref('')
const inputEnter = ref(false)

const SWIPE_THRESHOLD = 0.02 // 归一化坐标下 2% 屏宽
const LONG_PRESS_MS = 600

let sock = null
let refreshActive = false
let loopBusy = false
let refreshNow = false
let refreshTimer = null
let countdownTimer = null
let pendingResolve = null
let timeoutStreak = 0
let gesture = null
let firstShot = true

// ---------- 消息处理 ----------
function handle(msg) {
  if (msg.kind === 'binary') {
    const buf = msg.data
    // 帧头：[0x01=快照][0x01=JPEG / 0x02=WebP][data]
    if (buf.byteLength > 2 && new Uint8Array(buf)[0] === 0x01) {
      const isWebp = new Uint8Array(buf)[1] === 0x02
      const blob = new Blob([buf.slice(2)], { type: isWebp ? 'image/webp' : 'image/jpeg' })
      if (imgUrl.value) URL.revokeObjectURL(imgUrl.value)
      imgUrl.value = URL.createObjectURL(blob)
    }
    if (pendingResolve) {
      const r = pendingResolve
      pendingResolve = null
      r({ ok: true, sent: true })
    }
    return
  }
  const d = msg.data
  if (d.type === 'device_status') {
    online.value = !!d.online
    if (d.online) resumeIfPaused()
    else pause('设备离线')
  } else if (d.type === 'session_state') {
    online.value = d.state === 'active'
    if (!online.value) {
      pause('设备离线')
    } else {
      resumeIfPaused()
      if (firstShot) {
        firstShot = false
        requestSnapshot()
      }
    }
  } else if (d.type === 'error') {
    ElMessage.warning(d.message)
    if (pendingResolve && d.message === 'device offline') {
      const r = pendingResolve
      pendingResolve = null
      r({ ok: false, sent: false })
    }
  }
}

function onStateChange(s) {
  if (!s.connected) stopLoop()
  if (s.code === 4401 || s.code === 4403) emit('auth-expired')
}

// ---------- 生命周期 ----------
onMounted(() => {
  sock = new RemoteSocket(handle, onStateChange)
  sock.deviceId = props.device.id
  sock.connect()
})

onBeforeUnmount(() => {
  stopLoop()
  if (imgUrl.value) URL.revokeObjectURL(imgUrl.value)
  if (sock) sock.close()
})

// ---------- 自动刷新 ----------
function onAutoToggle(v) {
  if (v) {
    paused.value = false
    startLoop()
  } else {
    stopLoop()
  }
}

function onIntervalChange() {
  refreshNow = true
  if (!loopBusy) scheduleNext(0)
}

function startLoop() {
  if (refreshActive) return
  refreshActive = true
  refreshLoop()
}

function stopLoop() {
  refreshActive = false
  clearTimeout(refreshTimer)
  clearInterval(countdownTimer)
  nextIn.value = 0
  refreshing.value = false
  if (pendingResolve) {
    const r = pendingResolve
    pendingResolve = null
    r({ ok: false, sent: false })
  }
}

function pause(reason) {
  paused.value = true
  pausedReason.value = reason
  stopLoop()
}

function resumeIfPaused() {
  if (autoOn.value && paused.value) {
    paused.value = false
    startLoop()
  }
}

function scheduleNext(delay) {
  clearTimeout(refreshTimer)
  clearInterval(countdownTimer)
  if (!refreshActive) return
  nextIn.value = Math.ceil(delay / 1000)
  countdownTimer = setInterval(() => {
    if (nextIn.value > 0) nextIn.value -= 1
  }, 1000)
  refreshTimer = setTimeout(refreshLoop, delay)
}

async function refreshLoop() {
  if (!refreshActive || loopBusy) return
  loopBusy = true
  refreshing.value = true
  const res = await requestSnapshot()
  refreshing.value = false
  loopBusy = false
  if (!refreshActive) return
  if (res.ok) {
    timeoutStreak = 0
    paused.value = false
    const d = refreshNow ? 0 : interval.value
    refreshNow = false
    scheduleNext(d)
  } else if (!res.sent) {
    pause('设备离线')
  } else {
    timeoutStreak += 1
    if (timeoutStreak >= 3) {
      pause('连续超时')
      ElMessage.warning('连续超时，已暂停自动刷新')
      return
    }
    scheduleNext(500)
  }
}

function requestSnapshot(timeoutMs = 6000) {
  return new Promise((resolve) => {
    if (!sock || !sock.isOpen()) {
      resolve({ ok: false, sent: false })
      return
    }
    pendingResolve = resolve
    sock.send({ type: 'snapshot_request', deviceId: props.device.id })
    setTimeout(() => {
      if (pendingResolve === resolve) {
        pendingResolve = null
        resolve({ ok: false, sent: true })
      }
    }, timeoutMs)
  })
}

// 手动截屏 / 操作后补帧：自动刷新开着就由循环立即补一帧（保持串行），否则单次请求
function snapshotNow() {
  refreshNow = true
  if (!autoOn.value) {
    requestSnapshot()
    return
  }
  if (!refreshActive) {
    paused.value = false
    startLoop()
    return
  }
  if (!loopBusy) {
    clearTimeout(refreshTimer)
    clearInterval(countdownTimer)
    refreshLoop()
  }
}

// ---------- 触摸手势（点按 / 滑动 / 长按） ----------
function imgRect() {
  const img = screenEl.value && screenEl.value.querySelector('img')
  if (!img) return null
  return img.getBoundingClientRect()
}

function toNorm(ev, r) {
  return {
    x: (ev.clientX - r.left) / r.width,
    y: (ev.clientY - r.top) / r.height,
  }
}

function sendAction(action) {
  if (sock) sock.send({ ...action, deviceId: props.device.id })
}

function onPointerDown(ev) {
  const r = imgRect()
  if (!r) return
  const p = toNorm(ev, r)
  if (p.x < 0 || p.x > 1 || p.y < 0 || p.y > 1) return
  gesture = {
    pointerId: ev.pointerId,
    x0: p.x,
    y0: p.y,
    t0: Date.now(),
    moved: false,
    longPressFired: false,
    timer: null,
  }
  gesture.timer = setTimeout(() => {
    if (gesture && !gesture.moved && ev.pointerId === gesture.pointerId) {
      gesture.longPressFired = true
      sendAction({ type: 'tap', x: gesture.x0, y: gesture.y0, durationMs: LONG_PRESS_MS })
      snapshotNow()
    }
  }, LONG_PRESS_MS)
}

function onPointerMove(ev) {
  if (!gesture || ev.pointerId !== gesture.pointerId) return
  const r = imgRect()
  if (!r) return
  const p = toNorm(ev, r)
  if (Math.abs(p.x - gesture.x0) >= SWIPE_THRESHOLD || Math.abs(p.y - gesture.y0) >= SWIPE_THRESHOLD) {
    gesture.moved = true
    clearTimeout(gesture.timer)
  }
}

function onPointerUp(ev) {
  if (!gesture || ev.pointerId !== gesture.pointerId) return
  clearTimeout(gesture.timer)
  const g = gesture
  gesture = null
  if (g.longPressFired) return
  const r = imgRect()
  if (!r) return
  const p = toNorm(ev, r)
  if (g.moved) {
    sendAction({
      type: 'swipe',
      x1: g.x0,
      y1: g.y0,
      x2: p.x,
      y2: p.y,
      durationMs: Math.max(80, Date.now() - g.t0),
    })
  } else {
    sendAction({ type: 'tap', x: p.x, y: p.y, durationMs: 80 })
  }
  snapshotNow()
}

function onPointerCancel(ev) {
  if (gesture && ev.pointerId === gesture.pointerId) {
    clearTimeout(gesture.timer)
    gesture = null
  }
}

// ---------- 遥控操作 ----------
function key(k) {
  sendAction({ type: 'system_key', key: k })
  snapshotNow()
}

function sendText() {
  if (!inputText.value) {
    ElMessage.warning('请输入文字')
    return
  }
  sendAction({ type: 'text', value: inputText.value, enter: inputEnter.value })
  showInput.value = false
  ElMessage.success('已发送')
  snapshotNow()
}

async function kick() {
  try {
    await kickDevice(props.device.id)
  } catch (e) {
    /* ignore */
  }
  emit('refresh')
}
</script>

<style scoped>
.remote { display: flex; flex-direction: column; height: 100%; }
.toolbar { display: flex; gap: 8px; align-items: center; margin-bottom: 12px; flex-wrap: wrap; }
.hint { font-size: 12px; color: #909399; }
.hint.paused { color: #e6a23c; }
.spinner {
  width: 14px; height: 14px; display: inline-block;
  border: 2px solid #dcdfe6; border-top-color: #409eff; border-radius: 50%;
  animation: spin 0.8s linear infinite;
}
@keyframes spin { to { transform: rotate(360deg); } }
.screen {
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  background: #111;
  border-radius: 6px;
  overflow: hidden;
  touch-action: none;
  user-select: none;
}
.shot {
  max-width: 100%; max-height: 100%; object-fit: contain;
  cursor: crosshair; touch-action: none; user-select: none;
  -webkit-user-drag: none;
}
</style>
