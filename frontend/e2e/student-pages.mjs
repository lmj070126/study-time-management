/**
 * 学生端页面端到端冒烟（T2.6 第 1 批用例的页面部分）。
 *
 * 覆盖：
 *   1. 登录后导航里有「学习周报」；
 *   2. 周报页的本周 / 上周 / 差值三个数字满足 diff = 本周 − 上周，符号与数值一致；
 *   3. 学习分析页有本周对比条、科目占比标注「云端计算」、有勋章区块；
 *   4. 云函数切到 error 模式后，占比区显示「统计暂不可用」且该区域内不出现任何分钟数字；
 *   5. 恢复 ok 模式后占比区重新出现科目行。
 *
 * 运行（需要 dev server 已在 5173、API 在 8000、替身在 9101）：
 *   set E2E_PASSWORD=<demo 账号密码>
 *   npm run e2e
 */

import { chromium } from 'playwright'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const HERE = path.dirname(fileURLToPath(import.meta.url))
const REPO = path.resolve(HERE, '..', '..')
const MODE_FILE = path.join(REPO, 'cloud', 'subject_ratio', 'mode.txt')
const ARTIFACTS = path.join(HERE, 'artifacts')

const BASE = process.env.E2E_BASE || 'http://127.0.0.1:5173'
const USER = process.env.E2E_USER || 'demo6_s03'
const PASSWORD = process.env.E2E_PASSWORD

// 下载完成后再关浏览器时，Chromium 会补发 TargetClosedError；
// 它不代表检查失败，吞掉即可，避免"全部通过但退出码 1"。
process.on('unhandledRejection', (reason) => {
  if (reason && (reason.name === 'TargetClosedError' || /Target page, context or browser has been closed/.test(String(reason)))) {
    return
  }
  console.error('未处理的异常：', reason)
  process.exit(1)
})

const steps = []
function ok(label) {
  steps.push(label)
  console.log(`  ok  ${label}`)
}

function setMode(mode) {
  fs.writeFileSync(MODE_FILE, mode, 'utf8')
}

async function cardNumbers(page) {
  // 只取顶部「本周 / 上周 / 差值」三张卡，避免把下周预估区块里的 4 周卡片算进来
  const values = await page.locator('.weekly > .week-grid .week-card strong').allInnerTexts()
  return values.map((text) => Number.parseInt(text.replace(/[^\d-]/g, ''), 10))
}

async function run() {
  if (!PASSWORD) {
    console.error('缺少 E2E_PASSWORD 环境变量')
    process.exit(2)
  }
  fs.mkdirSync(ARTIFACTS, { recursive: true })
  setMode('ok')

  // 本机没有 Playwright 自带 Chromium 时，可用 E2E_CHANNEL=msedge 走系统浏览器
  const launchOptions = process.env.E2E_CHANNEL ? { channel: process.env.E2E_CHANNEL } : {}
  const browser = await chromium.launch(launchOptions)
  const page = await browser.newPage({ viewport: { width: 1280, height: 900 } })
  const consoleErrors = []
  let degradedWindow = false
  page.on('console', (msg) => {
    if (msg.type() !== 'error') return
    const text = msg.text()
    // 降级分支里 503 是预期行为，不算缺陷
    if (degradedWindow && /503/.test(text)) return
    consoleErrors.push(text)
  })

  try {
    await page.goto(BASE, { waitUntil: 'networkidle' })
    await page.getByRole('textbox', { name: '用户名' }).fill(USER)
    await page.getByRole('textbox', { name: '密码' }).fill(PASSWORD)
    await page.getByRole('button', { name: '登 录' }).click()
    await page.waitForURL(/\/#\/student\/overview/, { timeout: 15000 })
    ok('登录成功，进入学生工作台')

    assert.ok(await page.getByRole('button', { name: /学习周报/ }).count(),
      '导航中应有「学习周报」入口')
    ok('导航包含「学习周报」')

    // ---- 专注模式：推荐（25+5）与自定义（1–120）----
    await page.getByRole('button', { name: /专注番茄钟/ }).click()
    await page.waitForURL(/\/#\/student\/focus/)
    await page.locator('.mode-switch').waitFor({ timeout: 15000 })
    assert.match(await page.locator('.controls-card').innerText(), /25 分钟专注 \+ 5 分钟休息/)
    await page.getByRole('button', { name: '自定义时长' }).click()
    const minutesInput = page.locator('#focus-minutes')
    await minutesInput.waitFor()
    assert.equal(await minutesInput.getAttribute('min'), '1')
    assert.equal(await minutesInput.getAttribute('max'), '120')
    ok('专注页提供推荐模式（25 分钟 + 5 分钟休息）与自定义时长（1–120 分钟）')

    // ---- 周报页 ----
    await page.getByRole('button', { name: /学习周报/ }).click()
    await page.waitForURL(/\/#\/student\/weekly/)
    await page.locator('.weekly .week-card').first().waitFor()
    assert.match(await page.locator('.scope-banner').innerText(), /仅本人数据/)
    ok('周报页声明「仅本人数据」')

    const [current, previous, diff] = await cardNumbers(page)
    assert.ok(Number.isInteger(current) && current >= 0, `本周分钟异常：${current}`)
    assert.ok(Number.isInteger(previous) && previous >= 0, `上周分钟异常：${previous}`)
    assert.equal(diff, current - previous, '页面差值应等于本周减上周')
    ok(`差值自洽：${current} − ${previous} = ${diff}`)

    const diffText = await page.locator('.weekly .week-card.diff strong').innerText()
    if (diff > 0) assert.match(diffText, /^\+/)
    else if (diff < 0) assert.match(diffText, /^-/)
    ok(`差值符号正确：${diffText.replace(/\s+/g, '')}`)

    // ---- 下周预估（T4.1）----
    const forecastPanel = page.locator('.weekly .forecast-panel')
    await forecastPanel.waitFor({ timeout: 15000 })
    // 预估是异步拉取的：等 4 周卡片真正渲染出来，再读数字
    await page.locator('.weekly .forecast-panel .week-card strong').first().waitFor({ timeout: 15000 })
    const forecastText = await forecastPanel.innerText()
    assert.match(forecastText, /下周学习分钟预估/)
    const weekTexts = await page.locator('.weekly .forecast-panel .week-card strong').allInnerTexts()
    const weekMinutes = weekTexts.map((text) => Number.parseInt(text.replace(/[^\d]/g, ''), 10))
    assert.equal(weekMinutes.length, 4, `应列出 4 个完整周，实际 ${weekMinutes.length}`)
    const expectedForecast = Math.floor(weekMinutes.reduce((a, b) => a + b, 0) / 4 + 0.5)
    const shownForecastText = await page.locator('.weekly .forecast-number strong').innerText()
    const shownForecast = Number.parseInt(shownForecastText.replace(/[^\d]/g, ''), 10)
    assert.equal(shownForecast, expectedForecast,
      `预估应等于 4 周 [${weekMinutes}] 平均值四舍五入 = ${expectedForecast}`)
    assert.match(forecastText, /不计入预估/, '页面必须声明本周不计入预估')
    ok(`下周预估 ${shownForecast} 分钟 = 4 周 [${weekMinutes}] 平均四舍五入`)
    await page.screenshot({ path: path.join(ARTIFACTS, 'weekly-forecast.png'), fullPage: true })

    // ---- 周报导出（T4.2，Excel 带列宽）----
    const exportPath = path.join(ARTIFACTS, 'weekly-report-export.xlsx')
    const [download] = await Promise.all([
      page.waitForEvent('download', { timeout: 20000 }),
      page.getByRole('button', { name: /导出 Excel/ }).click(),
    ])
    await download.saveAs(exportPath)
    assert.match(download.suggestedFilename(), /\.xlsx$/, '导出文件应为 .xlsx')
    const exportBytes = fs.readFileSync(exportPath)
    assert.ok(exportBytes.length > 1000, `导出文件应有内容，实际 ${exportBytes.length} 字节`)
    assert.equal(exportBytes[0], 0x50, 'xlsx 应以 ZIP 头 PK 开始')
    assert.equal(exportBytes[1], 0x4b)
    ok(`导出 Excel ${exportBytes.length} 字节，页面预估 ${shownForecast} 分钟`)

    const ratioPanel = page.locator('.weekly .ratio-panel')
    assert.doesNotMatch(await ratioPanel.innerText(), /统计暂不可用/)
    const ratioText = await ratioPanel.innerText()
    assert.match(ratioText, /%|本周暂无科目学习记录/, '正常模式应显示占比或空态')
    ok('云端占比正常渲染')
    await page.screenshot({ path: path.join(ARTIFACTS, 'weekly-ok.png'), fullPage: true })

    // ---- 学习分析页 ----
    await page.getByRole('button', { name: /学习分析/ }).click()
    await page.waitForURL(/\/#\/student\/analytics/)
    await page.locator('.analytics .weekly-strip').waitFor()
    assert.match(await page.locator('.analytics .weekly-strip').innerText(), /本周/)
    ok('分析页出现本周/上周对比条')

    const ratioHeading = await page.locator('.analytics .chart-panel', { hasText: '科目时间分布' }).innerText()
    assert.match(ratioHeading, /云端计算/)
    assert.match(await page.locator('.analytics .badge-panel').innerText(), /学习勋章/)
    ok('科目占比标注「云端计算」，勋章区块存在')
    await page.screenshot({ path: path.join(ARTIFACTS, 'analytics.png'), fullPage: true })

    // ---- 降级分支 ----
    setMode('error')
    degradedWindow = true
    await page.getByRole('button', { name: /学习周报/ }).click()
    await page.waitForURL(/\/#\/student\/weekly/)
    await page.getByRole('button', { name: '刷新周报' }).click()
    await page.locator('.weekly .ratio-panel .empty.warning').waitFor({ timeout: 15000 })
    const degraded = await page.locator('.weekly .ratio-panel').innerText()
    assert.match(degraded, /统计暂不可用/)
    assert.doesNotMatch(degraded, /\d+\s*分钟/, '降级时不得出现替代数字')
    assert.doesNotMatch(degraded, /\d+%/, '降级时不得出现替代占比')
    ok('云函数不可用时只提示「统计暂不可用」，无替代数字')
    await page.screenshot({ path: path.join(ARTIFACTS, 'weekly-degraded.png'), fullPage: true })

    // ---- 恢复 ----
    setMode('ok')
    await page.getByRole('button', { name: '刷新周报' }).click()
    await page.locator('.weekly .ratio-panel .ratio-list, .weekly .ratio-panel .empty:not(.warning)')
      .first().waitFor({ timeout: 15000 })
    assert.doesNotMatch(await page.locator('.weekly .ratio-panel').innerText(), /统计暂不可用/)
    ok('恢复 ok 模式后占比正常返回')
    degradedWindow = false
    await page.waitForTimeout(500)

    assert.equal(consoleErrors.length, 0, `控制台报错：${consoleErrors.join(' | ')}`)
    ok('浏览器控制台无 error')

    console.log(`\n全部通过：${steps.length} 项检查`)
    console.log(`截图：${ARTIFACTS}`)
  } finally {
    setMode('ok')
    try {
      await page.close()
    } catch {
      // 页面可能已随浏览器关闭
    }
    try {
      await browser.close()
    } catch {
      // 关闭竞态忽略，不影响检查结论
    }
  }
}

run()
  .then(() => {
    // Chromium 关闭后仍可能补发 TargetClosedError，直接以成功状态退出，
    // 避免"检查全过但退出码 1"被 CI 误判。
    process.exit(0)
  })
  .catch((err) => {
    setMode('ok')
    console.error('\n失败：', err.message)
    process.exit(1)
  })
