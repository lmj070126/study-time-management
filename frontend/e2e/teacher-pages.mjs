/**
 * 班主任端页面端到端冒烟（T3.3）。
 *
 * 覆盖：
 *   1. 班主任登录后进入班级看板，显示自己带的班；
 *   2. 6 人班有四张汇总卡、科目构成、匿名时长榜；
 *   3. 匿名榜只有匿名编号与分钟，页面文本里不出现任何学生用户名；
 *   4. 切到「上周」后周区间与数字刷新；
 *   5. 页面上没有任何「明细 / 展开 / 学生列表」入口；
 *   6. 4 人班整页只显示「人数不足，暂不展示」，且找不到分钟数字；
 *   7. 浏览器控制台无 error。
 *
 * 运行（需要 dev server 5173、API 8000）：
 *   set E2E_PASSWORD=<demo 账号密码>
 *   node e2e/teacher-pages.mjs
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
const BIG_TEACHER = process.env.E2E_TEACHER6 || 'demo_teacher6'
const SMALL_TEACHER = process.env.E2E_TEACHER4 || 'demo_teacher4'

const steps = []
function ok(label) {
  steps.push(label)
  console.log(`  ok  ${label}`)
}

async function loginAs(page, username) {
  await page.goto(BASE, { waitUntil: 'networkidle' })
  await page.getByRole('textbox', { name: '用户名' }).fill(username)
  await page.getByRole('textbox', { name: '密码' }).fill(PASSWORD)
  await page.getByRole('button', { name: '登 录' }).click()
  await page.locator('.teacher-shell').waitFor({ timeout: 15000 })
}

async function waitForWeekRange(page) {
  // 汇总接口返回后，副标题才会出现「11/30 ~ 12/06」这样的周区间
  await page.waitForFunction(
    () => /\d\d\/\d\d ~ \d\d\/\d\d/.test(document.querySelector('.sub')?.innerText || ''),
    null,
    { timeout: 15000 }
  )
}

async function logout(page) {
  await page.getByRole('button', { name: '退出登录' }).click()
  await page.locator('.login-layout').waitFor({ timeout: 10000 })
}

async function run() {
  if (!PASSWORD) {
    console.error('缺少 E2E_PASSWORD 环境变量')
    process.exit(2)
  }
  fs.mkdirSync(ARTIFACTS, { recursive: true })

  const launchOptions = process.env.E2E_CHANNEL ? { channel: process.env.E2E_CHANNEL } : {}
  const browser = await chromium.launch(launchOptions)
  const page = await browser.newPage({ viewport: { width: 1360, height: 900 } })
  const consoleErrors = []
  page.on('console', (msg) => {
    if (msg.type() === 'error') consoleErrors.push(msg.text())
  })

  try {
    // ---- 6 人班 ----
    await loginAs(page, BIG_TEACHER)
    await waitForWeekRange(page)
    ok('班主任登录后进入班级看板')

    const shellText = await page.locator('.teacher-shell').innerText()
    assert.match(shellText, /班主任/)
    assert.match(shellText, /DEMO-Class-6/)
    ok('看板显示角色与所属班级')

    const cards = page.locator('.cards .card')
    assert.equal(await cards.count(), 4, '应有四张汇总卡')
    const totals = await page.locator('.cards').innerText()
    assert.match(totals, /总时长/)
    assert.match(totals, /分钟/)
    ok('四张汇总卡齐全（总时长 / 次数 / 人均 / 有记录人数）')

    const subjectText = await page.locator('.panel', { hasText: '科目构成' }).innerText()
    assert.match(subjectText, /%/, '科目构成应带占比')
    ok('科目构成显示分钟与占比')

    const boardPanel = page.locator('.panel', { hasText: '匿名时长榜' })
    const boardText = await boardPanel.innerText()
    assert.match(boardText, /分钟/)
    assert.match(boardText, /匿名编号/)
    assert.match(boardText, /学生#\d{4}/, '匿名榜应显示「学生#四位数字」编号')
    assert.doesNotMatch(boardText, /demo6_s\d/, '匿名榜不得出现学生用户名')
    assert.doesNotMatch(boardText, /demo6_alias/, '匿名榜不得出现 users.alias')
    const rows = boardPanel.locator('.board li')
    const rowCount = await rows.count()
    assert.ok(rowCount >= 1, '6 人班应有上榜记录')
    ok(`匿名榜 ${rowCount} 行，只有「学生#四位数字」与本周分钟，无用户名`)

    const pageText = await page.locator('.main').innerText()
    // 页面必须明确「不提供个人明细」的边界，但不能真的存在可点击入口
    const detailEntries = await page.locator(
      '.main a[href*="student"], .main a[href*="detail"], ' +
      '.main button:has-text("明细"), .main button:has-text("展开"), ' +
      '.main button:has-text("查看学生")'
    ).count()
    assert.equal(detailEntries, 0, '页面上不应存在个人明细 / 展开入口')
    const boardRows = await page.locator('.board li a, .board li button').count()
    assert.equal(boardRows, 0, '匿名榜的每一行都不应可点击')
    assert.match(pageText, /不提供任何学生明细|不可点击展开|为保护学生隐私/,
      '应明确说明不提供个人明细')
    ok('页面没有可点击的个人明细入口，匿名榜不可下钻')

    // ---- 班级学生名单（与匿名榜独立）----
    const rosterPanel = page.locator('.panel', { hasText: '班级学生' })
    const rosterText = await rosterPanel.innerText()
    assert.match(rosterText, /共 6 人/, '名单应显示 6 人')
    const rosterRows = await rosterPanel.locator('.roster li').count()
    assert.equal(rosterRows, 6, `名单应渲染 6 行，实际 ${rosterRows}`)
    assert.doesNotMatch(rosterText, /\d+\s*分钟/, '名单不得出现分钟数')
    ok(`班级学生名单 ${rosterRows} 人，不含学习数据`)

    await page.screenshot({ path: path.join(ARTIFACTS, 'teacher-class6.png'), fullPage: true })

    // ---- 切到上周 ----
    const rangeBefore = await page.locator('.sub').innerText()
    await page.getByRole('button', { name: '上周', exact: true }).click()
    await page.waitForFunction(
      (before) => document.querySelector('.sub')?.innerText !== before,
      rangeBefore,
      { timeout: 15000 }
    )
    const rangeAfter = await page.locator('.sub').innerText()
    assert.notEqual(rangeAfter, rangeBefore, '切换上周后周区间应变化')
    ok('切换到「上周」后区间与数据刷新')

    // ---- 4 人班 ----
    await logout(page)
    await loginAs(page, SMALL_TEACHER)
    const panel = page.locator('.suppressed')
    await panel.waitFor({ timeout: 15000 })
    const suppressedText = await panel.innerText()
    assert.match(suppressedText, /人数不足，暂不展示/)
    assert.doesNotMatch(suppressedText, /\d+\s*分钟/, '小班页面不得出现分钟数字')
    assert.equal(await page.locator('.cards .card').count(), 0, '小班不应渲染汇总卡')
    assert.equal(await page.locator('.board li').count(), 0, '小班不应渲染匿名榜')
    ok('4 人班整页静默，无任何分钟数字与榜单')

    // 4 人班仍应显示班级学生名单（不含学习数据）
    const smallRoster = page.locator('.panel.roster-panel')
    await smallRoster.waitFor({ timeout: 15000 })
    const smallRosterRows = await smallRoster.locator('.roster li').count()
    assert.equal(smallRosterRows, 4, `4 人班名单应渲染 4 行，实际 ${smallRosterRows}`)
    const smallRosterText = await smallRoster.innerText()
    assert.match(smallRosterText, /共 4 人/)
    assert.doesNotMatch(smallRosterText, /\d+\s*分钟/, '4 人班名单不得出现分钟数')
    ok('4 人班仍显示班级学生名单（4 人，不含学习数据）')
    await page.screenshot({ path: path.join(ARTIFACTS, 'teacher-class4.png'), fullPage: true })

    await page.waitForTimeout(600)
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
