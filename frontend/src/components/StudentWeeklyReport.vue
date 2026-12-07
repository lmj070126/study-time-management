<script setup>
import { computed, onMounted, ref } from 'vue'
import axios from 'axios'

const props = defineProps({
  token: { type: String, required: true },
})
const emit = defineEmits(['unauthorized'])

const report = ref(null)
const ratio = ref(null)
const forecast = ref(null)
const loading = ref(false)
const exporting = ref(false)
const error = ref('')
const cloudError = ref('')
const forecastError = ref('')
const exportError = ref('')
const exportedAt = ref('')

const auth = () => ({ headers: { Authorization: `Bearer ${props.token}` } })

const diffValue = computed(() => {
  const value = report.value?.diff_minutes
  if (value == null) return '—'
  return value > 0 ? `+${value}` : `${value}`
})
const diffTone = computed(() => {
  const value = report.value?.diff_minutes
  if (value == null || value === 0) return 'flat'
  return value > 0 ? 'up' : 'down'
})
const diffSentence = computed(() => {
  const value = report.value?.diff_minutes
  if (value == null) return ''
  if (value > 0) return `本周比上周多学 ${value} 分钟。`
  if (value < 0) return `本周比上周少学 ${Math.abs(value)} 分钟。`
  return '本周与上周总分钟持平。'
})

const forecastDiffText = computed(() => {
  const value = forecast.value?.diff_vs_last_week
  if (value == null) return '—'
  return value > 0 ? `+${value} 分钟` : `${value} 分钟`
})
const forecastDiffTone = computed(() => {
  const value = forecast.value?.diff_vs_last_week
  if (value == null || value === 0) return 'flat'
  return value > 0 ? 'up' : 'down'
})
const lastCompleteWeek = computed(() => {
  const weeks = forecast.value?.weeks
  return weeks && weeks.length ? weeks[weeks.length - 1] : null
})

function shortDate(isoDate) {
  // "2026-11-09" -> "11-09"，四张周卡并排时更紧凑
  return String(isoDate || '').slice(5)
}

async function loadReport() {
  if (loading.value || !props.token) return
  loading.value = true
  error.value = ''
  try {
    const response = await axios.get('/api/analytics/weekly-report', auth())
    report.value = response.data
  } catch (err) {
    if (err.response?.status === 401) {
      emit('unauthorized')
      return
    }
    error.value = err.response?.status === 403
      ? '周报仅对学生账号开放。'
      : '暂时无法获取周报，请检查后端服务后重试。'
  } finally {
    loading.value = false
  }
  await loadRatio()
}

async function loadRatio() {
  cloudError.value = ''
  ratio.value = null
  try {
    const response = await axios.get('/api/analytics/subject-ratio', auth())
    ratio.value = response.data
  } catch (err) {
    if (err.response?.status === 401) {
      emit('unauthorized')
      return
    }
    cloudError.value = '统计暂不可用'
  }
}

async function loadForecast() {
  forecastError.value = ''
  forecast.value = null
  try {
    const response = await axios.get('/api/analytics/forecast', auth())
    forecast.value = response.data
  } catch (err) {
    if (err.response?.status === 401) {
      emit('unauthorized')
      return
    }
    forecastError.value = '预估暂不可用'
  }
}

async function exportReport() {
  if (exporting.value) return
  exporting.value = true
  exportError.value = ''
  exportedAt.value = ''
  try {
    const response = await axios.get('/api/analytics/weekly-report/export', {
      ...auth(),
      responseType: 'blob',
    })
    const disposition = response.headers?.['content-disposition'] || ''
    const matched = disposition.match(/filename="?([^";]+)"?/)
    const filename = matched ? matched[1] : 'study-weekly-report.csv'
    const url = URL.createObjectURL(response.data)
    const link = document.createElement('a')
    link.href = url
    link.download = filename
    document.body.appendChild(link)
    link.click()
    link.remove()
    URL.revokeObjectURL(url)
    exportedAt.value = new Date().toLocaleTimeString('zh-CN', { hour12: false })
  } catch (err) {
    if (err.response?.status === 401) {
      emit('unauthorized')
      return
    }
    exportError.value = '导出失败，请稍后重试。'
  } finally {
    exporting.value = false
  }
}

onMounted(() => {
  loadReport()
  loadForecast()
})
</script>

<template>
  <section class="weekly">
    <header class="weekly-header">
      <div>
        <span class="eyebrow">WEEKLY REPORT</span>
        <h2>我的学习周报</h2>
        <p>本周与上周的本人学习时长对比，数据范围仅限当前登录账号。</p>
      </div>
      <div class="header-actions">
        <span v-if="exportedAt" class="export-hint">已导出 {{ exportedAt }}</span>
        <button class="export" type="button" :disabled="exporting" @click="exportReport">
          {{ exporting ? '导出中...' : '导出 CSV' }}
        </button>
        <button class="refresh" type="button" :disabled="loading" @click="loadReport">
          {{ loading ? '加载中...' : '刷新周报' }}
        </button>
      </div>
    </header>

    <p v-if="error" class="error" role="alert">{{ error }}</p>
    <p v-if="exportError" class="error" role="alert">{{ exportError }}</p>
    <p v-if="loading && !report" class="loading" role="status">正在读取本人学习记录...</p>

    <template v-if="report">
      <div class="scope-banner">
        <span aria-hidden="true">◈</span>
        <div>
          <strong>仅本人数据</strong>
          <p>本页只查询你本人名下已完成的专注记录，不含同班任何其他同学的分钟数。</p>
        </div>
      </div>

      <div class="week-grid">
        <article class="week-card">
          <span class="week-label">本周</span>
          <strong>{{ report.current_week.minutes }}<small>分钟</small></strong>
          <p>{{ report.current_week.start_date }} 至 {{ report.current_week.end_date }}</p>
          <em>进行中 · {{ report.current_week.sessions }} 次专注</em>
        </article>
        <article class="week-card">
          <span class="week-label">上周</span>
          <strong>{{ report.previous_week.minutes }}<small>分钟</small></strong>
          <p>{{ report.previous_week.start_date }} 至 {{ report.previous_week.end_date }}</p>
          <em>完整周 · {{ report.previous_week.sessions }} 次专注</em>
        </article>
        <article class="week-card diff" :class="`diff-${diffTone}`">
          <span class="week-label">差值（本周 − 上周）</span>
          <strong>{{ diffValue }}<small>分钟</small></strong>
          <p>{{ diffSentence }}</p>
          <em v-if="report.diff_ratio != null">相对变化 {{ report.diff_ratio }}%</em>
          <em v-else>上周无记录，不计算百分比</em>
        </article>
      </div>

      <article class="ratio-panel">
        <div class="panel-heading">
          <div>
            <h3>本周科目时间占比</h3>
            <p>由云端函数计算，页面只展示云端返回值</p>
          </div>
          <span v-if="!cloudError && ratio">{{ ratio.total_minutes }} 分钟</span>
        </div>
        <div v-if="cloudError" class="empty warning">
          <strong>{{ cloudError }}</strong>
          <small>云函数超时或不可用时不展示替代数字，请稍后刷新。</small>
        </div>
        <div v-else-if="ratio && ratio.subjects.length" class="ratio-list">
          <div v-for="item in ratio.subjects" :key="item.subject_id" class="ratio-row">
            <div class="ratio-labels">
              <strong>{{ item.subject_name }}</strong>
              <span>{{ item.minutes }} 分钟 · {{ item.ratio }}%</span>
            </div>
            <div class="ratio-track"><div :style="{ width: `${item.ratio}%` }"></div></div>
          </div>
        </div>
        <div v-else-if="ratio" class="empty">本周暂无科目学习记录</div>
        <div v-else class="empty">正在读取云端占比...</div>
      </article>

      <article class="forecast-panel">
        <div class="panel-heading">
          <div>
            <h3>下周学习分钟预估</h3>
            <p>取最近 4 个已结束完整周的平均值，四舍五入取整；本周进行中的分钟不计入</p>
          </div>
          <span v-if="forecast">较上周 {{ forecastDiffText }}</span>
        </div>
        <div v-if="forecastError" class="empty warning">
          <strong>{{ forecastError }}</strong>
          <small>预估依赖本人历史记录，请稍后刷新重试。</small>
        </div>
        <template v-else-if="forecast">
          <div class="forecast-summary">
            <div class="forecast-number">
              <span>下周预估</span>
              <strong>{{ forecast.forecast_minutes }}<small>分钟</small></strong>
              <em>4 周平均 {{ forecast.average_minutes }} 分钟（四舍五入）</em>
            </div>
            <div class="forecast-delta" :class="`delta-${forecastDiffTone}`">
              <span>较上周{{ lastCompleteWeek ? `（${lastCompleteWeek.minutes} 分钟）` : '' }}</span>
              <strong>{{ forecastDiffText }}</strong>
              <em>
                本周进行中 {{ forecast.current_week.minutes }} 分钟，
                {{ forecast.current_week.included ? '已计入' : '不计入预估' }}
              </em>
            </div>
          </div>
          <div class="week-grid week-grid-four">
            <article
              v-for="(week, index) in forecast.weeks"
              :key="week.start_date"
              class="week-card"
            >
              <span class="week-label">
                {{ index === forecast.weeks.length - 1 ? '上周（完整）' : `第 ${index + 1} 个完整周` }}
              </span>
              <strong>{{ week.minutes }}<small>分钟</small></strong>
              <p class="week-range">{{ shortDate(week.start_date) }} ~ {{ shortDate(week.end_date) }}</p>
              <em>{{ week.sessions }} 次专注</em>
            </article>
          </div>
        </template>
        <div v-else class="empty">正在计算下周预估...</div>
      </article>

      <p class="footnote">
        周窗口按 Asia/Shanghai 周一 00:00 起算；本周为进行中的周，数字会随新记录变化。
        下周预估只取已结束的 4 个完整周，本周数据不计入。
      </p>
    </template>
  </section>
</template>

<style scoped>
.weekly{margin:32px auto;max-width:1400px;padding:32px;border:1px solid #e7ebf4;border-radius:22px;background:white;color:#233354;box-shadow:0 12px 45px #1526500b}
.weekly-header{display:flex;justify-content:space-between;align-items:center;gap:16px}
.eyebrow{font-size:11px;letter-spacing:2.5px;font-weight:800;color:#5269cb}
.weekly-header h2{margin:8px 0 10px;font-size:28px;color:#1f2c51}
.weekly-header p{margin:0;color:#8994ab;font-size:14px}
.refresh{flex-shrink:0;padding:10px 16px;border:1px solid #dde4f2;background:white;border-radius:10px;color:#485b81;cursor:pointer}
.refresh:disabled{opacity:.5;cursor:wait}
.header-actions{display:flex;align-items:center;gap:10px;flex-shrink:0}
.export{padding:10px 16px;border:1px solid #5269cb;background:#5269cb;border-radius:10px;color:white;cursor:pointer;font-weight:600}
.export:disabled{opacity:.6;cursor:wait}
.export-hint{font-size:11px;color:#237a5c}
.error{padding:12px 15px;border-radius:10px;background:#fff1f1;color:#9e3249}
.loading{color:#687893;padding:28px 0}
.scope-banner{display:flex;align-items:flex-start;gap:14px;margin:20px 0 18px;padding:16px 18px;border-radius:14px;background:#f3f8ff;border:1px solid #dce9ff}
.scope-banner>span{color:#5269cb;font-size:20px}
.scope-banner strong{font-size:14px;color:#28406e}
.scope-banner p{margin:6px 0 0;font-size:12px;color:#7d8ca4;line-height:1.7}
.week-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:16px}
.week-card{padding:22px;border-radius:16px;border:1px solid #e8edf8;background:linear-gradient(155deg,#f8faff,#f0f5ff);display:grid;gap:8px;min-width:0}
.week-label{font-size:12px;color:#7c89a2}
.week-card strong{font-size:34px;font-weight:800;letter-spacing:-1.5px;color:#24345d}
.week-card strong small{font-size:12px;color:#93a0b6;font-weight:500;letter-spacing:0;margin-left:4px}
.week-card p{margin:0;font-size:12px;color:#8d99ae}
.week-card em{font-style:normal;font-size:11px;color:#9aa6ba}
.week-card.diff-up strong{color:#237a5c}
.week-card.diff-down strong{color:#b4485f}
.ratio-panel{margin-top:18px;padding:23px;border:1px solid #e8edf5;border-radius:16px}
.panel-heading{display:flex;align-items:center;justify-content:space-between;gap:12px}
.panel-heading h3{margin:0 0 6px;font-size:17px;color:#233354}
.panel-heading p{margin:0;font-size:12px;color:#93a0b6}
.panel-heading>span{font-size:12px;color:#8995ae}
.ratio-list{display:grid;gap:18px;margin-top:24px}
.ratio-labels{display:flex;justify-content:space-between;gap:12px;font-size:13px;margin-bottom:9px}
.ratio-labels span{font-size:12px;color:#8995ab}
.ratio-track{height:10px;border-radius:999px;background:#edf1fa;overflow:hidden}
.ratio-track>div{height:100%;background:linear-gradient(90deg,#526bd1,#899af1);border-radius:999px}
.empty{padding:36px 10px;text-align:center;color:#96a0b3;font-size:13px}
.empty.warning{padding:30px 14px;background:#fff8ef;border:1px solid #ffe4c4;border-radius:12px;color:#a5672a;text-align:left}
.empty.warning strong{display:block;font-size:15px;margin-bottom:8px}
.empty.warning small{color:#a88055;font-size:11px}
.forecast-panel{margin-top:18px;padding:23px;border:1px solid #e8edf5;border-radius:16px;background:linear-gradient(160deg,#fbfcff,#f5f8ff)}
.forecast-summary{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px;margin:20px 0 18px}
.forecast-number,.forecast-delta{padding:18px 20px;border-radius:14px;background:white;border:1px solid #e6ecf8;display:grid;gap:6px;min-width:0}
.forecast-number>span,.forecast-delta>span{font-size:12px;color:#7c89a2}
.forecast-number strong{font-size:34px;font-weight:800;letter-spacing:-1.5px;color:#24345d}
.forecast-number strong small{font-size:12px;color:#93a0b6;font-weight:500;letter-spacing:0;margin-left:4px}
.forecast-number em,.forecast-delta em{font-style:normal;font-size:11px;color:#9aa6ba}
.forecast-delta strong{font-size:28px;font-weight:800;color:#4a5a80;letter-spacing:-1px}
.forecast-delta.delta-up strong{color:#237a5c}
.forecast-delta.delta-down strong{color:#b4485f}
.week-grid-four{grid-template-columns:repeat(4,minmax(0,1fr))}
.forecast-panel .week-range{white-space:nowrap}
.footnote{margin:20px 0 0;font-size:11px;color:#9aa6ba;line-height:1.8}
@media(max-width:1000px){.week-grid{grid-template-columns:1fr}.week-grid-four{grid-template-columns:repeat(2,minmax(0,1fr))}.forecast-summary{grid-template-columns:1fr}}
@media(max-width:600px){.weekly{padding:18px;margin:16px auto}.weekly-header{align-items:flex-start}.weekly-header h2{font-size:23px}.week-card{padding:16px}.ratio-panel{padding:16px}}
</style>
