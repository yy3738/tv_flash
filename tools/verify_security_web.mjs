import assert from 'node:assert/strict'
import { mkdir } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'

const moduleUrl = process.env.PLAYWRIGHT_MODULE || 'file:///D:/playwright/node_modules/@playwright/test/index.mjs'
const { chromium, expect } = await import(moduleUrl)
const base = process.env.TVFLASH_TEST_URL || 'http://127.0.0.1:8080'
const newPassword = process.env.TVFLASH_TEST_NEW_PASSWORD || 'Browser-test-2026-safe'
const captureDir = fileURLToPath(new URL('../captures/', import.meta.url))

const browser = await chromium.launch({ headless: true })
const page = await browser.newPage({ viewport: { width: 1280, height: 900 } })
const errors = []
page.on('pageerror', (error) => errors.push(String(error)))

async function fillPasswords(oldPassword, nextPassword, selector = '.password-change') {
  const fields = page.locator(`${selector} input`)
  await fields.nth(0).fill(oldPassword)
  await fields.nth(1).fill(nextPassword)
  await fields.nth(2).fill(nextPassword)
}

try {
  await page.goto(base)
  await page.fill('.login-card input[placeholder="密码"]', 'admin123')
  await page.click('button:has-text("登录")')
  await expect(page.getByText('首次登录必须改成强密码，完成后才能遥控电视')).toBeVisible()
  await expect(page.locator('.dev')).toHaveCount(0)
  const mobilePage = await browser.newPage({ viewport: { width: 375, height: 812 } })
  mobilePage.on('pageerror', (error) => errors.push(String(error)))
  await mobilePage.goto(base)
  await mobilePage.fill('.login-card input[placeholder="密码"]', 'admin123')
  await mobilePage.click('button:has-text("登录")')
  await expect(mobilePage.locator('.mobile-main .password-gate')).toBeVisible()
  assert.equal(
    await mobilePage.evaluate('document.documentElement.scrollWidth <= window.innerWidth'),
    true,
  )
  await mobilePage.close()
  await fillPasswords('admin123', newPassword, '.password-gate .password-change')
  await page.click('button:has-text("确认修改")')
  await expect(page.getByRole('button', { name: '添加电视' })).toBeVisible()
  console.log('OK 初始密码强制改密')

  await page.click('button:has-text("添加电视")')
  await page.fill('input[placeholder="设备名，如 客厅电视"]', '安全联调电视')
  await page.click('button:has-text("生成令牌")')
  const addDialog = page.getByRole('dialog', { name: '添加电视', exact: true })
  await expect(addDialog.locator('code.token')).toBeVisible()
  const firstToken = await addDialog.locator('code.token').innerText()
  await page.getByRole('button', { name: '关闭', exact: true }).click()
  await expect(addDialog).toBeHidden()
  await expect(page.locator('.dev')).toHaveCount(1)
  await page.click('button:has-text("重置令牌")')
  await expect(page.getByText('旧令牌会立即失效，电视将停止连接，必须把新令牌重新填写到电视端。')).toBeVisible()
  await page.click('button:has-text("确认重置")')
  const resetDialog = page.getByRole('dialog', { name: '新令牌（仅显示一次）', exact: true })
  await expect(resetDialog.locator('code.token')).toBeVisible()
  const secondToken = await resetDialog.locator('code.token').innerText()
  if (!secondToken || secondToken === firstToken) throw new Error('重置后未获得不同的新令牌')
  await page.click('button:has-text("我已保存")')
  console.log('OK 设备令牌重置且一次性显示')

  await page.click('button:has-text("登出")')
  await page.fill('.login-card input[placeholder="密码"]', 'admin123')
  await page.click('button:has-text("登录")')
  await expect(page.locator('.login-card .el-alert')).toContainText('账号或密码错误')
  await page.fill('.login-card input[placeholder="密码"]', newPassword)
  await page.click('button:has-text("登录")')
  await expect(page.locator('.dev')).toHaveCount(1)
  await page.reload()
  await expect(page.locator('.dev')).toHaveCount(1)
  console.log('OK 旧密码失效、新密码及会话恢复')

  await page.setViewportSize({ width: 375, height: 812 })
  await page.locator('header.topbar button').click()
  await expect(page.getByRole('button', { name: '重置令牌' })).toBeVisible()
  assert.equal(await page.evaluate('document.documentElement.scrollWidth <= window.innerWidth'), true)
  await mkdir(captureDir, { recursive: true })
  await page.screenshot({ path: captureDir + 'security-web.png', fullPage: true })
  assert.deepEqual(errors, [])
  console.log('SECURITY WEB OK')
} catch (error) {
  await mkdir(captureDir, { recursive: true })
  await page.screenshot({ path: captureDir + 'security-web-error.png', fullPage: true })
  throw error
} finally {
  await browser.close()
}
