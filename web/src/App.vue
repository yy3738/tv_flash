<template>
  <div class="app">
    <Login v-if="!loggedIn" @login-success="onLogin" />
    <template v-else>
      <!-- 手机：顶部栏 + 抽屉 -->
      <header v-if="isMobile" class="topbar">
        <el-button text @click="drawer = true">☰</el-button>
        <span class="title">TV Flash</span>
        <span class="spacer"></span>
        <el-tag v-if="current" size="small">{{ current.name || current.id.slice(0, 6) }}</el-tag>
      </header>

      <!-- 桌面：侧栏 + 主区 -->
      <el-container v-if="!isMobile" class="main">
        <el-aside width="280px" class="aside">
          <Devices
            :devices="devices"
            :current="current ? current.id : ''"
            :must-change-password="mustChangePassword"
            @refresh="loadDevices"
            @select="selectDevice"
            @password-changed="onPasswordChanged"
            @logout="doLogout"
          />
        </el-aside>
        <el-main>
          <Remote
            v-if="current"
            :key="current.id + '-' + remoteGeneration"
            :device="current"
            @refresh="loadDevices"
            @auth-expired="onAuthExpired"
          />
          <el-empty v-else description="在左侧选择一台电视" />
        </el-main>
      </el-container>

      <!-- 手机：抽屉 + 全宽遥控 -->
      <template v-else>
        <el-drawer v-model="drawer" direction="ltr" size="84%" :with-header="false">
          <Devices
            :devices="devices"
            :current="current ? current.id : ''"
            :must-change-password="mustChangePassword"
            @refresh="loadDevices"
            @select="onSelectMobile"
            @password-changed="onPasswordChanged"
            @logout="doLogout"
          />
        </el-drawer>
        <div class="mobile-main">
          <Devices
            v-if="mustChangePassword"
            :devices="devices"
            :current="''"
            :must-change-password="true"
            @password-changed="onPasswordChanged"
          />
          <Remote
            v-else-if="current"
            :key="current.id + '-' + remoteGeneration"
            :device="current"
            @refresh="loadDevices"
            @auth-expired="onAuthExpired"
          />
          <el-empty v-else description="点左上角 ☰ 选择电视" />
        </div>
      </template>
    </template>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import Login from './views/Login.vue'
import Devices from './views/Devices.vue'
import Remote from './views/Remote.vue'
import { listDevices, logout, getAccount } from './api'
import { useIsMobile } from './composables/useIsMobile'

const { isMobile } = useIsMobile(768)

const loggedIn = ref(false)
const mustChangePassword = ref(false)
const devices = ref([])
const current = ref(null)
const remoteGeneration = ref(0)
const drawer = ref(false)

async function loadDevices() {
  try {
    const d = await listDevices()
    devices.value = d.devices
    loggedIn.value = true
    mustChangePassword.value = false
    if (current.value) {
      current.value = devices.value.find((x) => x.id === current.value.id) || null
    }
  } catch (error) {
    if (error.status === 403) {
      loggedIn.value = true
      mustChangePassword.value = true
      current.value = null
    } else {
      loggedIn.value = false
    }
  }
}

function onLogin(result) {
  loggedIn.value = true
  mustChangePassword.value = result.must_change_password
  current.value = null
  if (!mustChangePassword.value) loadDevices()
}

function onPasswordChanged() {
  mustChangePassword.value = false
  loadDevices()
}

async function onAuthExpired() {
  await restoreSession()
  if (!loggedIn.value) {
    loggedIn.value = false
    mustChangePassword.value = false
    devices.value = []
    current.value = null
    drawer.value = false
  }
}

async function restoreSession() {
  try {
    const result = await getAccount()
    loggedIn.value = true
    mustChangePassword.value = result.must_change_password
    if (!mustChangePassword.value) await loadDevices()
    remoteGeneration.value += 1
  } catch (error) {
    loggedIn.value = false
  }
}

function selectDevice(dev) {
  current.value = dev
}

function onSelectMobile(dev) {
  current.value = dev
  drawer.value = false
}

async function doLogout() {
  try {
    await logout()
  } catch (e) {
    /* ignore */
  }
  loggedIn.value = false
  mustChangePassword.value = false
  devices.value = []
  current.value = null
  drawer.value = false
}

onMounted(restoreSession)
</script>

<style>
html, body, #app { height: 100%; margin: 0; }
body { background: #f5f7fa; }
.app { height: 100dvh; display: flex; flex-direction: column; }
.main { flex: 1; min-height: 0; }
.aside { background: #fff; border-right: 1px solid #ebeef5; }
.topbar {
  display: flex; align-items: center; gap: 8px;
  padding: 4px 8px; background: #fff; border-bottom: 1px solid #ebeef5;
}
.topbar .title { font-weight: 600; }
.topbar .spacer { flex: 1; }
.mobile-main { flex: 1; min-height: 0; padding: 8px; display: flex; flex-direction: column; }
.mobile-main > * { flex: 1; min-height: 0; }
</style>
