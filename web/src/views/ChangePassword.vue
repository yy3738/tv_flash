<template>
  <el-form class="password-change" label-width="90px" @submit.prevent="submit">
    <el-alert
      v-if="forced"
      title="首次登录必须改成强密码，完成后才能遥控电视"
      type="warning"
      :closable="false"
      style="margin-bottom: 16px"
    />
    <el-form-item label="旧密码">
      <el-input v-model="oldPassword" type="password" autocomplete="current-password" show-password />
    </el-form-item>
    <el-form-item label="新密码">
      <el-input
        v-model="newPassword"
        type="password"
        autocomplete="new-password"
        placeholder="至少 12 字符，非账号名或常见弱密码"
        show-password
      />
    </el-form-item>
    <el-form-item label="确认新密码">
      <el-input
        v-model="confirmation"
        type="password"
        autocomplete="new-password"
        show-password
        @keyup.enter="submit"
      />
    </el-form-item>
    <el-form-item>
      <el-button type="primary" native-type="submit" :loading="loading">确认修改</el-button>
    </el-form-item>
  </el-form>
</template>

<script setup>
import { ref } from 'vue'
import { ElMessage } from 'element-plus'
import { changePassword } from '../api'

defineProps({ forced: { type: Boolean, default: false } })
const emit = defineEmits(['changed'])
const oldPassword = ref('')
const newPassword = ref('')
const confirmation = ref('')
const loading = ref(false)

async function submit() {
  if (loading.value) return
  if (newPassword.value.length < 12) {
    ElMessage.warning('新密码至少 12 字符，且 UTF-8 不能超过 72 字节')
    return
  }
  if (newPassword.value !== confirmation.value) {
    ElMessage.warning('两次输入的新密码不一致')
    return
  }
  loading.value = true
  try {
    await changePassword(oldPassword.value, newPassword.value)
    oldPassword.value = ''
    newPassword.value = ''
    confirmation.value = ''
    ElMessage.success('密码已修改')
    emit('changed')
  } catch (error) {
    ElMessage.error('修改失败：' + error.message)
  } finally {
    loading.value = false
  }
}
</script>
