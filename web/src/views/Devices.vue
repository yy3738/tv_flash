<template>
  <div class="devices">
    <div v-if="mustChangePassword" class="password-gate">
      <h2>设置强密码</h2>
      <p>当前账号仍在使用初始密码。</p>
      <ChangePassword forced @changed="$emit('password-changed')" />
    </div>
    <template v-else>
    <div class="header">
      <span class="title">电视列表 <span class="build">v{{ BUILD }}</span></span>
      <span class="actions">
        <el-button size="small" @click="showPwd = true">改密</el-button>
        <el-button size="small" @click="$emit('logout')">登出</el-button>
      </span>
    </div>

    <el-button size="small" type="primary" style="width: 100%; margin-bottom: 8px" @click="showAdd = true">
      添加电视
    </el-button>

    <el-scrollbar height="62vh">
      <el-card
        v-for="d in devices"
        :key="d.id"
        class="dev"
        :class="{ active: d.id === current }"
        @click="$emit('select', d)"
      >
        <div class="row">
          <b>{{ d.name || d.id.slice(0, 8) }}</b>
          <span class="row-actions">
            <el-tag :type="truthy(d.online) ? 'success' : 'info'" size="small">
              {{ truthy(d.online) ? '在线' : '离线' }}
            </el-tag>
            <el-button size="small" type="warning" text @click.stop="askResetToken(d)">重置令牌</el-button>
            <el-button size="small" type="danger" text @click.stop="remove(d)">删除</el-button>
          </span>
        </div>
      </el-card>
      <el-empty v-if="!devices.length" description="还没有电视" />
    </el-scrollbar>

    <el-dialog v-model="showAdd" title="添加电视" width="440px" @close="newToken = ''">
      <el-input v-model="newName" placeholder="设备名，如 客厅电视" />
      <el-alert v-if="newToken" type="success" :closable="false" style="margin-top: 12px">
        <div>令牌（仅显示一次，请填入电视端）：</div>
        <code class="token">{{ newToken }}</code>
      </el-alert>
      <template #footer>
        <el-button @click="showAdd = false">关闭</el-button>
        <el-button type="primary" @click="add">生成令牌</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="showPwd" title="修改密码" width="420px">
      <ChangePassword @changed="showPwd = false" />
    </el-dialog>

    <el-dialog v-model="showResetConfirm" title="重置设备令牌" width="420px">
      <p>旧令牌会立即失效，电视将停止连接，必须把新令牌重新填写到电视端。</p>
      <p><b>{{ tokenTarget?.name || tokenTarget?.id?.slice(0, 8) }}</b></p>
      <template #footer>
        <el-button :disabled="resetLoading" @click="showResetConfirm = false">取消</el-button>
        <el-button type="warning" :loading="resetLoading" @click="doResetToken">确认重置</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="showNewToken" title="新令牌（仅显示一次）" width="440px" @close="newToken = ''">
      <el-alert type="success" :closable="false">
        <div>请立即填写到电视端，关闭后无法再次查看：</div>
        <code class="token">{{ newToken }}</code>
      </el-alert>
      <template #footer>
        <el-button type="primary" @click="showNewToken = false">我已保存</el-button>
      </template>
    </el-dialog>
    </template>
  </div>
</template>

<script setup>
import { ref } from 'vue'
import { ElMessage } from 'element-plus'
import { createDevice, deleteDevice, resetDeviceToken } from '../api'
import ChangePassword from './ChangePassword.vue'

defineProps({
  devices: { type: Array, default: () => [] },
  current: { type: String, default: '' },
  mustChangePassword: { type: Boolean, default: false },
})
const emit = defineEmits(['select', 'logout', 'refresh', 'password-changed'])
const BUILD = typeof __BUILD_TIME__ !== 'undefined' ? __BUILD_TIME__.slice(0, 16).replace('T', ' ') : 'dev'

const showAdd = ref(false)
const newName = ref('')
const newToken = ref('')

const showPwd = ref(false)
const showResetConfirm = ref(false)
const showNewToken = ref(false)
const tokenTarget = ref(null)
const resetLoading = ref(false)

function truthy(v) {
  return v === 1 || v === true
}

async function add() {
  const d = await createDevice(newName.value || 'TV')
  newToken.value = d.token
  emit('refresh')
}

async function remove(d) {
  const label = d.name || d.id.slice(0, 8)
  if (!confirm(`删除「${label}」？`)) return
  await deleteDevice(d.id)
  emit('refresh')
}

function askResetToken(device) {
  tokenTarget.value = device
  showResetConfirm.value = true
}

async function doResetToken() {
  if (resetLoading.value || !tokenTarget.value) return
  resetLoading.value = true
  try {
    const result = await resetDeviceToken(tokenTarget.value.id)
    newToken.value = result.token
    showResetConfirm.value = false
    showNewToken.value = true
    emit('refresh')
  } catch (error) {
    ElMessage.error('重置失败：' + error.message)
  } finally {
    resetLoading.value = false
  }
}
</script>

<style scoped>
.devices { padding: 12px; }
.header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px; }
.title { font-weight: 600; }
.build { font-size: 10px; color: #c0c4cc; font-weight: normal; }
.actions { display: flex; gap: 4px; }
.dev { margin-bottom: 8px; cursor: pointer; }
.dev.active { border-color: var(--el-color-primary); }
.row { display: flex; justify-content: space-between; align-items: center; }
.row-actions { display: flex; align-items: center; gap: 4px; }
.token { word-break: break-all; }
.password-gate { max-width: 420px; margin: 32px auto; }
.password-gate h2 { margin: 0 0 8px; font-size: 20px; }
.password-gate p { color: #909399; font-size: 13px; }
@media (max-width: 767px) {
  .password-gate { margin: 16px auto; }
  .row { gap: 8px; }
  .row-actions { gap: 0; }
}
</style>
