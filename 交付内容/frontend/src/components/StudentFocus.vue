<script setup>
import { computed, onMounted, onUnmounted, ref } from 'vue'
import axios from 'axios'

const props = defineProps({
  token: { type: String, required: true },
})
const emit = defineEmits(['unauthorized'])

const tasks = ref([])
const records = ref([])
const taskId = ref(null)
const plannedMinutes = ref(25)
const focusMode = ref('recommended')
const testMode = ref(false)
const demoModeEnabled = import.meta.env.VITE_FOCUS_DEMO_MODE === 'true'
const resting = ref(false)
const restRemaining = ref(0)
let restEndsAt = 0
const session = ref(null)
const remainingSeconds = ref(25 * 60)
const rating = ref(5)
const loading = ref(false)
const busy = ref(false)
const error = ref('')
const notice = ref('')
const breakNotice = ref('')
let ticker = null

const auth = () => ({
  headers: { Authorization: `Bearer ${props.token}` },
})

const allowedTasks = computed(() =>
  tasks.value.filter((task) => ['todo', 'in_progress'].includes(task.status)),
)
const hasActiveSession = computed(() =>
  session.value != null && ['pending', 'running', 'paused'].includes(session.value.status),
)
const isRunning = computed(() => session.value?.status === 'running')
const isTestSession = computed(() =>
  session.value ? Boolean(session.value.is_test) : testMode.value,
)
const totalSeconds = computed(() =>
  isTestSession.value
    ? 10
    : (session.value?.planned_minutes ?? plannedMinutes.value) * 60,
)
const elapsedRatio = computed(() => {
  if (!hasActiveSession.value || totalSeconds.value <= 0) return 0
  return Math.min(100, Math.max(0, (1 - remainingSeconds.value / totalSeconds.value) * 100))
})
const remainingText = computed(() => {
  const min = Math.floor(remainingSeconds.value / 60)
  const sec = remainingSeconds.value % 60
  return `${String(min).padStart(2, '0')}:${String(sec).padStart(2, '0')}`
})
const restText = computed(() => {
  const min = Math.floor(restRemaining.value / 60)
  const sec = restRemaining.value % 60
  return `${String(min).padStart(2, '0')}:${String(sec).padStart(2, '0')}`
})
const canComplete = computed(() => isRunning.value && remainingSeconds.value === 0 && !busy.value)

// 后端 MySQL 的 started_at 是不含时区标记的 UTC DATETIME。
function utcMillis(value) {
  if (!value) return NaN
  const normalized = String(value).replace(' ', 'T')
  const hasZone = /(?:Z|[+-]\d\d:?\d\d)$/i.test(normalized)
  return Date.parse(hasZone ? normalized : `${normalized}Z`)
}

function formatTime(value) {
  const timestamp = utcMillis(value)
  return Number.isFinite(timestamp)
    ? new Date(timestamp).toLocaleString('zh-CN', { hour12: false })
    : '—'
}

function updateCountdown() {
  if (!session.value) {
    remainingSeconds.value = totalSeconds.value
    return
  }
  const started = utcMillis(session.value.started_at)
  if (!Number.isFinite(started)) {
    remainingSeconds.value = totalSeconds.value
    return
  }
  const elapsed = Math.max(0, Math.floor((Date.now() - started) / 1000))
  remainingSeconds.value = Math.max(0, totalSeconds.value - elapsed)
}

function updateRest() {
  if (!resting.value) return
  const left = Math.max(0, Math.ceil((restEndsAt - Date.now()) / 1000))
  restRemaining.value = left
  if (left === 0) {
    resting.value = false
    notice.value = '休息结束，可以开始下一次专注。'
  }
}

function startRest(seconds) {
  if (!seconds || seconds <= 0) {
    resting.value = false
    restRemaining.value = 0
    return
  }
  resting.value = true
  restEndsAt = Date.now() + seconds * 1000
  updateRest()
}

function endRest() {
  resting.value = false
  restRemaining.value = 0
  notice.value = '已跳过休息，可以继续专注。'
}

function reportError(err, fallback) {
  if (err.response?.status === 401) {
    emit('unauthorized')
    return
  }
  const detail = err.response?.data?.detail
  error.value = typeof detail === 'string' ? detail : fallback
}

async function refresh() {
  loading.value = true
  error.value = ''
  try {
    const [taskResult, sessionResult, recordResult] = await Promise.all([
      axios.get('/api/tasks', auth()),
      axios.get('/api/focus', auth()),
      axios.get('/api/focus/records', auth()),
    ])
    tasks.value = taskResult.data
    records.value = recordResult.data
    session.value = sessionResult.data.find((row) =>
      ['pending', 'running', 'paused'].includes(row.status),
    ) ?? null
    if (session.value) {
      taskId.value = session.value.task_id
      // 恢复会话时同步测试模式开关状态
      testMode.value = Boolean(session.value.is_test)
    } else if (!allowedTasks.value.some((task) => task.id === taskId.value)) {
      taskId.value = allowedTasks.value[0]?.id ?? null
    }
    updateCountdown()
  } catch (err) {
    reportError(err, '暂时无法加载专注数据，请稍后重试。')
  } finally {
    loading.value = false
  }
}

async function startFocus() {
  if (busy.value || hasActiveSession.value || !taskId.value) return
  const minutes = focusMode.value === 'recommended'
    ? 25
    : Math.min(120, Math.max(1, Math.round(Number(plannedMinutes.value)) || 25))
  plannedMinutes.value = minutes
  const restMinutes = focusMode.value === 'recommended' ? 5 : 0
  busy.value = true
  error.value = ''
  notice.value = ''
  try {
    const response = await axios.post('/api/focus/start', {
      task_id: taskId.value,
      planned_minutes: plannedMinutes.value,
      rest_minutes: restMinutes,
      test_mode: testMode.value,
    }, auth())

    // 即使随后刷新失败，也保留已启动会话的ID，避免再次误点启动。
    session.value = {
      id: response.data.session_id,
      task_id: response.data.task_id,
      planned_minutes: response.data.planned_minutes,
      status: response.data.status,
      rest_minutes: response.data.rest_minutes,
      is_test: response.data.is_test,
      started_at: new Date().toISOString(),
    }
    updateCountdown()
    notice.value = response.data.is_test
      ? '10秒演示已开始；不会产生学习记录或增加学习时长。'
      : '专注已开始'
    await refresh() // 获取 MySQL 的权威 started_at，支持页面刷新后恢复
  } catch (err) {
    reportError(err, '启动番茄钟失败')
  } finally {
    busy.value = false
  }
}

async function checkBreakReminder() {
  // 服务端在跨过 180 分钟的那一次才返回 should_remind=true，前端只负责展示。
  try {
    const response = await axios.post('/api/reminders/break-check', {}, auth())
    breakNotice.value = response.data.should_remind
      ? `今天累计学习 ${response.data.minutes_today} 分钟，已超过 180 分钟，建议休息 5 到 10 分钟。`
      : ''
  } catch (err) {
    breakNotice.value = ''
  }
}

async function completeFocus() {
  if (!session.value || !canComplete.value) return
  busy.value = true
  error.value = ''
  notice.value = ''
  try {
    const response = await axios.post(
      `/api/focus/${session.value.id}/complete`,
      { rating: rating.value },
      auth(),
    )
    const plannedRest = session.value?.rest_minutes ?? 0
    const wasTest = Boolean(response.data.is_test)
    session.value = null
    notice.value = wasTest
      ? '演示结束：没有生成学习记录，也没有增加正式学习时长。'
      : response.data.already_completed
        ? '本次专注已保存过，未重复计时。'
        : `完成 ${response.data.minutes} 分钟专注，记录已保存。`
    if (!wasTest) await checkBreakReminder()
    await refresh()
    if (plannedRest > 0) startRest(wasTest ? 10 : plannedRest * 60)
  } catch (err) {
    reportError(err, '暂时无法保存自评，请稍后重试。')
  } finally {
    busy.value = false
  }
}

async function abandonFocus() {
  if (!session.value || busy.value) return
  if (!window.confirm('确定放弃本次专注？放弃后不会记录学习时长。')) return
  busy.value = true
  error.value = ''
  notice.value = ''
  try {
    await axios.post(`/api/focus/${session.value.id}/abandon`, {}, auth())
    session.value = null
    notice.value = '已放弃本次专注，未增加学习时长'
    await refresh()
  } catch (err) {
    reportError(err, '放弃专注失败')
  } finally {
    busy.value = false
  }
}

onMounted(() => {
  refresh()
  ticker = setInterval(() => {
    updateCountdown()
    updateRest()
  }, 1000)
})
onUnmounted(() => {
  if (ticker) clearInterval(ticker)
})
</script>

<template>
  <section class="focus-panel">
    <header class="focus-heading">
      <div>
        <span class="eyebrow">FOCUS MODE</span>
        <h2>专注番茄钟</h2>
        <p>选择任务，专注当下，让每分钟都有记录。</p>
      </div>
      <button type="button" class="outline" :disabled="loading || busy" @click="refresh">刷新数据</button>
    </header>

    <div class="focus-grid">
      <div class="timer-card">
        <div
          class="timer-ring"
          :style="{ background: `conic-gradient(#5267d9 ${elapsedRatio}%, #e8edfc ${elapsedRatio}% 100%)` }"
          role="timer"
          :aria-label="`番茄钟剩余时间 ${remainingText}`"
        >
          <div class="timer-center">
            <span class="timer-subtitle">{{ hasActiveSession ? '专注剩余时间' : '准备好开始专注' }}</span>
            <strong>{{ remainingText }}</strong>
            <small>{{ hasActiveSession ? '专注中' : 'FOCUS TIMER' }}</small>
          </div>
        </div>

        <p class="timer-note" v-if="hasActiveSession">
          {{ remainingSeconds === 0 ? '时间到，请提交自评' : '专注进行中' }}
        </p>
        <p class="timer-note" v-else>
          <template v-if="testMode && demoModeEnabled">演示模式：10 秒完成，不记录正式学习时长。</template>
          <template v-else>推荐模式：25 分钟专注 + 5 分钟休息。</template>
        </p>
      </div>

      <div class="controls-card">
        <h3>{{ hasActiveSession ? '本次专注' : '开始新的专注' }}</h3>

        <label for="focus-task">学习任务</label>
        <select
          id="focus-task"
          v-model.number="taskId"
          :disabled="hasActiveSession || loading || busy"
        >
          <option :value="null" disabled>请选择任务</option>
          <option v-for="task in allowedTasks" :key="task.id" :value="task.id">
            {{ task.subject_name }} · {{ task.title }}
          </option>
        </select>
        <p v-if="!hasActiveSession && !allowedTasks.length" class="help-text">
          暂无可专注的任务，请先到「学习任务」创建。
        </p>

        <label>专注模式</label>
        <div class="mode-switch" role="group" aria-label="专注模式">
          <button
            type="button"
            :class="{ on: focusMode === 'recommended' }"
            :disabled="hasActiveSession || loading || busy"
            @click="focusMode = 'recommended'"
          >推荐模式</button>
          <button
            type="button"
            :class="{ on: focusMode === 'custom' }"
            :disabled="hasActiveSession || loading || busy"
            @click="focusMode = 'custom'"
          >自定义时长</button>
        </div>
        <p v-if="focusMode === 'recommended'" class="help-text">
          25 分钟专注 + 5 分钟休息，按经典番茄钟节奏。
        </p>
        <template v-else>
          <label for="focus-minutes">计划专注时长（分钟）</label>
          <input
            id="focus-minutes"
            v-model.number="plannedMinutes"
            type="number"
            min="1"
            max="120"
            step="1"
            :disabled="hasActiveSession || loading || busy"
          />
          <p class="help-text">可自定义 1–120 分钟；自定义模式不设休息。</p>
        </template>

        <label v-if="demoModeEnabled || session?.is_test" class="test-toggle">
          <input
            v-model="testMode"
            type="checkbox"
            :disabled="hasActiveSession || loading || busy || !demoModeEnabled"
          />
          <span>10秒演示模式（不产生学习记录、不计入统计和勋章）</span>
        </label>

        <template v-if="hasActiveSession">
          <template v-if="isRunning">
            <label class="rating-label">本次学习效率自评（1～5分）</label>
            <div class="rating-row" aria-label="选择效率评分">
              <button
                v-for="score in 5"
                :key="score"
                type="button"
                :aria-pressed="rating === score"
                :class="['rating-button', { chosen: rating === score }]"
                :disabled="busy"
                @click="rating = score"
              >{{ score }}</button>
            </div>
            <button type="button" class="primary" :disabled="!canComplete" @click="completeFocus">
              {{ busy ? '正在提交...' : isTestSession ? '完成演示（不记时长）' : '完成专注并保存记录' }}
            </button>
          </template>
          <p v-else class="help-text">检测到未结束的专注，可提交自评完成，或放弃本次专注。</p>
          <button type="button" class="outline danger" :disabled="busy" @click="abandonFocus">
            放弃本次专注
          </button>
        </template>
        <button v-else type="button" class="primary" :disabled="!taskId || busy || loading" @click="startFocus">
          {{ busy ? '正在启动...' : '开始专注' }}
        </button>
        <p class="help-text">刷新页面或重新登录后，未结束的专注会自动恢复。</p>
      </div>
    </div>

    <div v-if="resting" class="rest-banner" role="status">
      <div>
        <strong>休息中</strong>
        <p>离开屏幕活动一下，稍后继续。</p>
      </div>
      <span class="rest-time">{{ restText }}</span>
      <button type="button" class="outline" @click="endRest">跳过休息</button>
    </div>

    <p v-if="error" class="feedback error" role="alert">{{ error }}</p>
    <p v-if="notice" class="feedback notice" role="status">{{ notice }}</p>
    <div v-if="breakNotice" class="break-banner" role="status">
      <span aria-hidden="true">◷</span>
      <p>{{ breakNotice }}</p>
      <button type="button" class="break-dismiss" @click="breakNotice = ''">知道了</button>
    </div>

    <div class="history-heading">
      <h3>最近学习记录</h3>
      <span>展示最近 {{ Math.min(records.length, 5) }} 条</span>
    </div>
    <p v-if="loading">正在加载学习记录...</p>
    <div v-else-if="records.length === 0" class="empty">完成一次专注后，这里就会显示学习记录。</div>
    <div v-else class="record-list">
      <div v-for="record in records.slice(0, 5)" :key="record.id" class="record-row">
        <div>
          <strong>{{ record.subject_name }}</strong>
          <span>{{ formatTime(record.started_at) }}</span>
        </div>
        <div class="record-stats">
          <strong>{{ record.minutes }} 分钟</strong>
          <span>效率 {{ record.rating }}/5</span>
        </div>
      </div>
    </div>
  </section>
</template>

<style scoped>
.focus-panel {
  margin-top: 28px;
  padding: 30px;
  border-radius: 18px;
  background: #fff;
  box-shadow: 0 8px 30px #1d37600b;
  color: #263453;
}
.focus-heading, .history-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 18px;
}
.eyebrow { font-size: 12px; letter-spacing: 2px; font-weight: 750; color: #596dc7; }
h2 { margin: 10px 0 8px; font-size: 27px; }
h3 { margin-top: 0; }
.focus-heading p, .help-text, .timer-note, .history-heading span { color: #7b879f; font-size: 13px; }
.focus-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 22px; margin-top: 26px; }
.timer-card, .controls-card { border: 1px solid #e9edf7; border-radius: 16px; padding: 26px; }
.timer-card { display: grid; justify-items: center; align-content: center; gap: 20px; background: #f8faff; }
.timer-ring {
  width: min(100%, 290px);
  aspect-ratio: 1;
  border-radius: 50%;
  padding: 14px;
  display: grid;
  place-items: center;
}
.timer-center {
  background: white;
  width: 100%;
  height: 100%;
  border-radius: 50%;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 9px;
  text-align: center;
}
.timer-subtitle, .timer-center small { font-size: 12px; color: #8692ad; }
.timer-center strong { font-size: clamp(36px, 4vw, 54px); font-variant-numeric: tabular-nums; letter-spacing: 1px; }
.controls-card { display: flex; flex-direction: column; gap: 12px; }
.controls-card label { font-size: 14px; font-weight: 650; }
.controls-card select, .controls-card input[type="number"] { width: 100%; min-height: 44px; border: 1px solid #dbe2f0; background: #fff; border-radius: 9px; color: #263453; padding: 9px; }

.mode-switch {
  display: grid;
  grid-template-columns: 1fr 1fr;
  margin-bottom: 10px;
  border: 1px solid #dbe2f0;
  border-radius: 9px;
  overflow: hidden;
  background: #fff;
}
.mode-switch button {
  min-height: 44px;
  padding: 10px 8px;
  border: none;
  border-radius: 0;
  background: #fff;
  color: #5a6785;
  cursor: pointer;
  font-size: 13px;
}
.mode-switch button + button { border-left: 1px solid #dbe2f0; }
.mode-switch button.on {
  background: #eef2ff;
  color: #2d3f8f;
  font-weight: 600;
}
.mode-switch button:disabled { cursor: not-allowed; opacity: .58; }

.test-toggle {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 14px 0 2px;
  font-size: 13px;
  color: #5a6785;
  cursor: pointer;
}
.test-toggle input {
  width: 16px;
  height: 16px;
  accent-color: #5269cb;
  cursor: pointer;
}
.rest-banner {
  margin-top: 18px;
  display: flex;
  align-items: center;
  gap: 16px;
  padding: 16px 20px;
  border-radius: 14px;
  background: #eefaf4;
  border: 1px solid #c9eddd;
}
.rest-banner strong { color: #237a5c; font-size: 15px; }
.rest-banner p { margin: 4px 0 0; font-size: 12px; color: #5f8a78; }
.rest-time { margin-left: auto; font-size: 28px; font-weight: 800; color: #237a5c; letter-spacing: -1px; }
.rest-banner button { flex-shrink: 0; }
.primary, .outline { border-radius: 10px; padding: 12px 18px; cursor: pointer; font: inherit; }
.primary { border: 0; background: #4d63cd; color: #fff; font-weight: 700; margin-top: 5px; }
.outline { border: 1px solid #dbe2f0; color: #43547c; background: #fff; }
button:disabled, select:disabled, input:disabled { opacity: .58; cursor: not-allowed; }
.rating-row { display: flex; gap: 8px; }
.rating-button { flex: 1; padding: 10px; border-radius: 10px; border: 1px solid #dbe2f0; color: #475677; background: white; cursor: pointer; }
.rating-button.chosen { background: #e9edff; color: #3d55bd; border-color: #91a1ea; font-weight: 750; }
.danger { color: #c34d61; }
.feedback { padding: 12px 14px; border-radius: 9px; margin-top: 16px; }
.error { background: #fff0f1; color: #b4384b; }
.notice { background: #edf9f2; color: #176d4d; }
.break-banner { display: flex; align-items: center; gap: 12px; margin-top: 16px; padding: 14px 16px; border-radius: 12px; background: #fff6e9; border: 1px solid #ffe0b8; color: #8a5a20; }
.break-banner > span { font-size: 20px; color: #d39433; }
.break-banner p { margin: 0; flex: 1; font-size: 13px; line-height: 1.7; }
.break-dismiss { border: 1px solid #e8c48f; background: white; color: #96622a; border-radius: 8px; padding: 7px 12px; font-size: 12px; }
.history-heading { margin-top: 30px; }
.empty { padding: 25px; background: #f8faff; border-radius: 12px; color: #8a96af; }
.record-list { display: grid; gap: 9px; }
.record-row { padding: 14px 16px; border: 1px solid #edf0f6; border-radius: 10px; display: flex; justify-content: space-between; align-items: center; gap: 16px; }
.record-row > div { display: grid; gap: 5px; }
.record-row span { color: #8290a9; font-size: 12px; }
.record-stats { text-align: right; }
@media (max-width: 850px) { .focus-grid { grid-template-columns: 1fr; } .focus-panel { padding: 18px; } }
@media (max-width: 500px) { .focus-heading { align-items: flex-start; flex-direction: column; } }
</style>
