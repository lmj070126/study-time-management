<script setup>
import { computed, onMounted, ref } from 'vue'
import axios from 'axios'

const props = defineProps({
  token: { type: String, required: true },
})
const emit = defineEmits(['unauthorized'])

const report = ref(null)
const ratio = ref(null)
const loading = ref(false)
const error = ref('')
const cloudError = ref('')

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

onMounted(loadReport)
</script>

<template>
  <section class="weekly">
    <header class="weekly-header">
      <div>
        <span class="eyebrow">WEEKLY REPORT</span>
        <h2>我的学习周报</h2>
        <p>本周与上周的本人学习时长对比，数据范围仅限当前登录账号。</p>
      </div>
      <button class="refresh" type="button" :disabled="loading" @click="loadReport">
        {{ loading ? '加载中...' : '刷新周报' }}
      </button>
    </header>

    <p v-if="error" class="error" role="alert">{{ error }}</p>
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

      <p class="footnote">
        周窗口按 Asia/Shanghai 周一 00:00 起算；本周为进行中的周，数字会随新记录变化。
        导出与下载功能属于第 4 周任务，本页只做查询与展示。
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
.footnote{margin:20px 0 0;font-size:11px;color:#9aa6ba;line-height:1.8}
@media(max-width:1000px){.week-grid{grid-template-columns:1fr}}
@media(max-width:600px){.weekly{padding:18px;margin:16px auto}.weekly-header{align-items:flex-start}.weekly-header h2{font-size:23px}.week-card{padding:16px}.ratio-panel{padding:16px}}
</style>
