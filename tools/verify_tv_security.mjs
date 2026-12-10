import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { rm, writeFile } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'

const base = process.env.TVFLASH_TEST_URL || 'http://127.0.0.1:8080'
const password = process.env.TVFLASH_TEST_NEW_PASSWORD || 'Browser-test-2026-safe'
const serial = process.env.TVFLASH_ANDROID_SERIAL || 'emulator-5556'
const adb = process.env.ADB || 'D:/Android/Sdk/platform-tools/adb.exe'
const packageName = 'com.tvflash.remote'
const localPrefs = fileURLToPath(new URL('../server/data/e2e-security/legacy-prefs.xml', import.meta.url))
const remotePrefs = '/data/local/tmp/tvflash-e2e-prefs.xml'
const runAdb = (...args) => execFileSync(adb, ['-s', serial, ...args], { encoding: 'utf8' }).trim()

const login = await fetch(base + '/api/login', {
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({ username: 'admin', password }),
})
if (!login.ok) throw new Error(`测试登录失败 HTTP ${login.status}`)
const cookie = login.headers.getSetCookie()[0].split(';', 1)[0]
const deviceResponse = await fetch(base + '/api/devices', {
  method: 'POST',
  headers: { 'Content-Type': 'application/json', Cookie: cookie },
  body: JSON.stringify({ name: '端到端迁移验证电视' }),
})
if (!deviceResponse.ok) throw new Error(`创建设备失败 HTTP ${deviceResponse.status}`)
const device = await deviceResponse.json()

try {
  const prefs = `<?xml version='1.0' encoding='utf-8' standalone='yes' ?>\n<map>\n` +
    `<string name="url">http://127.0.0.1:8080</string>\n` +
    `<string name="token">${device.token}</string>\n</map>\n`
  await writeFile(localPrefs, prefs, { encoding: 'utf8', mode: 0o600 })
  runAdb('reverse', 'tcp:8080', 'tcp:8080')
  runAdb('shell', 'am', 'force-stop', packageName)
  runAdb('push', localPrefs, remotePrefs)
  runAdb('shell', 'run-as', packageName, 'mkdir', '-p', 'shared_prefs')
  runAdb('shell', 'run-as', packageName, 'cp', remotePrefs, 'shared_prefs/tvflash.xml')
  runAdb('shell', 'rm', '-f', remotePrefs)
  runAdb('shell', 'am', 'start', '-W', '-n', `${packageName}/.MainActivity`)

  let online = false
  for (let attempt = 0; attempt < 20 && !online; attempt += 1) {
    await new Promise((resolve) => setTimeout(resolve, 1000))
    const devicesResponse = await fetch(base + '/api/devices', { headers: { Cookie: cookie } })
    const devices = (await devicesResponse.json()).devices || []
    online = devices.some((entry) => entry.id === device.deviceId && !!entry.online)
  }
  if (!online) throw new Error('电视端未在 20 秒内通过 Bearer 上线')

  const stored = runAdb('exec-out', 'run-as', packageName, 'cat', 'shared_prefs/tvflash.xml')
  assert.equal(stored.includes('name="token"'), false)
  assert.equal(stored.includes(device.token), false)
  assert.equal(stored.includes('token_encrypted_v1'), true)
  console.log('TV SECURITY E2E OK')
} finally {
  await rm(localPrefs, { force: true })
  runAdb('shell', 'rm', '-f', remotePrefs)
}
