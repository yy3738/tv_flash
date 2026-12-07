<template>
  <div class="devices">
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
            <el-button size="small" type="danger" text @click.stop="remove(d)">删除</el-button>
          </span>
        </div>
      </el-card>
      <el-empty v-if="!devices.length" description="还没有电视" />
    </el-scrollbar>

    <el-dialog v-model="showAdd" title="添加电视" width="440px">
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
      <el-form label-width="80px">
        <el-form-item label="旧密码">
          <el-input v-model="oldPwd" type="password" show-password />
        </el-form-item>
        <el-form-item label="新密码">
          <el-input v-model="newPwd" type="password" show-password placeholder="至少 6 位" />
        </el-form-item>
        <el-form-item label="确认新密码">
          <el-input v-model="newPwd2" type="password" show-password />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="showPwd = false">取消</el-button>
        <el-button type="primary" :loading="pwdLoading" @click="doChangePwd">确认修改</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref } from 'vue'
import { ElMessage } from 'element-plus'
import { createDevice, deleteDevice, changePassword } from '../api'

defineProps({
  devices: { type: Array, default: () => [] },
  current: { type: String, default: '' },
})
const emit = defineEmits(['select', 'logout', 'refresh'])
const BUILD = typeof __BUILD_TIME__ !== 'undefined' ? __BUILD_TIME__.slice(0, 16).replace('T', ' ') : 'dev'

const showAdd = ref(false)
const newName = ref('')
const newToken = ref('')

const showPwd = ref(false)
const oldPwd = ref('')
const newPwd = ref('')
const newPwd2 = ref('')
const pwdLoading = ref(false)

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

async function doChangePwd() {
  if (newPwd.value.length < 6) {
    ElMessage.warning('新密码至少 6 位')
    return
  }
  if (newPwd.value !== newPwd2.value) {
    ElMessage.warning('两次输入的新密码不一致')
    return
  }
  pwdLoading.value = true
  try {
    await changePassword(oldPwd.value, newPwd.value)
    ElMessage.success('密码已修改')
    showPwd.value = false
    oldPwd.value = ''
    newPwd.value = ''
    newPwd2.value = ''
  } catch (e) {
    ElMessage.error('修改失败：' + e.message)
  } finally {
    pwdLoading.value = false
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
</style>
