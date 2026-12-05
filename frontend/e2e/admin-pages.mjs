/**
 * 管理员端页面端到端冒烟（T3.4）。
 *
 * 覆盖：
 *   1. 管理员登录后进入管理端；
 *   2. 科目列表渲染出多条记录，且带启用状态；
 *   3. 勋章规则渲染出连续天数输入框；
 *   4. 页面明确写着「系统不提供代学生补记时长」；
 *   5. 页面上找不到任何补记 / 代录 / 分钟类输入入口；
 *   6. 浏览器控制台无 error。
 *
 * 运行：set E2E_PASSWORD=<demo 密码>
 *       node e2e/admin-pages.mjs
 * 没有 Playwright 自带 Chromium 时：set E2E_CHANNEL=msedge
 */

import { chromium } from 'playwright'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const HERE = path.dirname(fileURLToPath(import.meta.url))
const ARTIFACTS = path.join(HERE, 'artifacts')

const BASE = process.env.E2E_BASE || 'http://127.0.0.1:5173'
const PASSWORD = process.env.E2E_PASSWORD
const ADMIN = process.env.E2E_ADMIN || 'demo_admin'

const steps = []
function ok(label) {
  steps.push(label)
  console.log(`  ok  ${label}`)
}

async function run() {
  if (!PASSWORD) {
    console.error('缺少 E2E_PASSWORD 环境变量')
    process.exit(2)
  }
  fs.mkdirSync(ARTIFACTS, { recursive: true })

  const launchOptions = process.env.E2E_CHANNEL ? { channel: process.env.E2E_CHANNEL } : {}
  const browser = await chromium.launch(launchOptions)
  const page = await browser.newPage({ viewport: { width: 1360, height: 960 } })
  const consoleErrors = []
  page.on('console', (msg) => {
    if (msg.type() === 'error') consoleErrors.push(msg.text())
  })

  try {
    await page.goto(BASE, { waitUntil: 'networkidle' })
    await page.getByRole('textbox', { name: '用户名' }).fill(ADMIN)
    await page.getByRole('textbox', { name: '密码' }).fill(PASSWORD)
    await page.getByRole('button', { name: '登 录' }).click()
    await page.locator('.admin-shell').waitFor({ timeout: 15000 })
    ok('管理员登录后进入管理端')

    const shellText = await page.locator('.admin-shell').innerText()
    assert.match(shellText, /管理员/)
    assert.match(shellText, /基础配置/)
    ok('侧边栏显示管理员角色与「基础配置」')

    const subjectRows = page.locator('.panel', { hasText: '科目维护' }).locator('.rows li')
    await subjectRows.first().waitFor({ timeout: 15000 })
    const subjectCount = await subjectRows.count()
    assert.ok(subjectCount >= 3, `科目行数异常：${subjectCount}`)
    assert.match(await subjectRows.first().innerText(), /启用中|已停用/)
    ok(`科目维护渲染 ${subjectCount} 行，带启用状态`)

    const ruleRows = page.locator('.panel', { hasText: '勋章规则' }).locator('.rows li')
    const ruleCount = await ruleRows.count()
    assert.ok(ruleCount >= 1, '勋章规则至少一条')
    const daysInput = ruleRows.first().locator('input.days')
    assert.equal(await daysInput.count(), 1, '勋章规则应有连续天数输入框')
    assert.equal(await daysInput.inputValue(), '7')
    ok('勋章规则渲染连续天数输入框（当前 7 天）')

    assert.match(shellText, /系统不提供「代学生补记时长」/)
    ok('页面明确声明不提供代学生补记时长')

    const forbiddenInputs = await page.locator(
      'input[aria-label*="分钟"], input[aria-label*="时长"], ' +
      'input[aria-label*="补记"], input[placeholder*="分钟"], input[placeholder*="补记"]'
    ).count()
    assert.equal(forbiddenInputs, 0, '不应存在分钟 / 补记类输入框')
    const forbiddenButtons = await page.locator(
      'button:has-text("补记"), button:has-text("代录"), button:has-text("补录")'
    ).count()
    assert.equal(forbiddenButtons, 0, '不应存在补记 / 代录按钮')
    ok('页面没有任何补记 / 代录入口')

    await page.screenshot({ path: path.join(ARTIFACTS, 'admin-console.png'), fullPage: true })

    await page.waitForTimeout(500)
    assert.equal(consoleErrors.length, 0, `控制台报错：${consoleErrors.join(' | ')}`)
    ok('浏览器控制台无 error')

    console.log(`\n全部通过：${steps.length} 项检查`)
    console.log(`截图：${ARTIFACTS}`)
  } finally {
    await browser.close()
  }
}

run().catch((err) => {
  console.error('\n失败：', err.message)
  process.exit(1)
})
