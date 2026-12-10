<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import axios from 'axios'

const props = defineProps({
  user: { type: Object, required: true },
  token: { type: String, required: true },
})
const emit = defineEmits(['logout', 'unauthorized'])

const weekKind = ref('current')
const classes = ref([])
const classId = ref(null)
const summary = ref(null)
const board = ref(null)
const roster = ref(null)
const loading = ref(false)
const error = ref('')
const threshold = ref(5)

const authHeader = computed(() => ({ Authorization: `Bearer ${props.token}` }))
const currentClass = computed(
  () => classes.value.find(item => item.class_id === classId.value) || null
)
const suppressed = computed(() => summary.value?.suppressed ?? false)
const totals = computed(() => summary.value?.totals ?? null)
const subjects = computed(() => summary.value?.subjects ?? [])
const entries = computed(() => board.value?.entries ?? [])
const weekLabel = computed(() => (weekKind.value === 'current' ? '本周' : '上周'))
const weekRange = computed(() => {
  if (!summary.value) return ''
  const { start_date: start, end_date: end } = summary.value.week
  return `${start.slice(5).replace('-', '/')} ~ ${end.slice(5).replace('-', '/')}`
})
const topSubject = computed(() => subjects.value[0] ?? null)
const cards = computed(() => {
  const t = totals.value
  return [
    { title: `${weekLabel.value}总时长`, value: t ? t.minutes : '—', unit: '分钟', tone: 'blue' },
    { title: '专注次数', value: t ? t.sessions : '—', unit: '次', tone: 'purple' },
    { title: '人均时长', value: t ? t.avg_minutes_per_student : '—', unit: '分钟', tone: 'mint' },
    { title: '有记录人数', value: t ? t.active_students : '—', unit: '人', tone: 'amber' },
  ]
})

async function loadClasses() {
  const response = await axios.get('/api/classes', { headers: authHeader.value })
  classes.value = response.data.classes ?? []
  threshold.value = response.data.threshold ?? 5
  if (classes.value.length && !classes.value.some(item => item.class_id === classId.value)) {
    classId.value = classes.value[0].class_id
  }
}

async function loadClassData() {
  if (!classId.value) return
  loading.value = true
  error.value = ''
  try {
    const [summaryResponse, boardResponse, rosterResponse] = await Promise.all([
      axios.get(`/api/classes/${classId.value}/summary`, {
        headers: authHeader.value,
        params: { week: weekKind.value },
      }),
      axios.get(`/api/classes/${classId.value}/leaderboard`, {
        headers: authHeader.value,
        params: { week: weekKind.value },
      }),
      axios.get(`/api/classes/${classId.value}/students`, {
        headers: authHeader.value,
      }),
    ])
    summary.value = summaryResponse.data
    board.value = boardResponse.data
    roster.value = rosterResponse.data
  } catch (err) {
    if (err.response?.status === 401) {
      emit('unauthorized')
      return
    }
    summary.value = null
    board.value = null
    roster.value = null
    if (err.response?.status === 403) {
      error.value = '这个班级不在你的名下，无法查看。'
    } else if (err.response?.status === 503) {
      error.value = '班级统计暂不可用，请稍后重试。'
    } else {
      error.value = '暂时无法加载班级数据，请稍后重试。'
    }
  } finally {
    loading.value = false
  }
}

async function refresh() {
  if (loading.value) return
  try {
    if (!classes.value.length) await loadClasses()
    await loadClassData()
  } catch (err) {
    if (err.response?.status === 401) {
      emit('unauthorized')
      return
    }
    error.value = err.response?.status === 403
      ? '仅班主任与管理员可以查看班级统计。'
      : '暂时无法获取班级列表。'
    loading.value = false
  }
}

watch(weekKind, loadClassData)
watch(classId, loadClassData)

onMounted(refresh)
</script>

<template>
  <div class="teacher-shell">
    <aside class="side">
      <div class="brand">
        <div class="brand-icon">时</div>
        <span>智学时光</span>
      </div>
      <div class="role-card">
        <span class="role-tag">班主任</span>
        <strong>{{ user.alias || user.username }}</strong>
        <p>只做班级汇总与匿名榜，不提供任何学生明细。</p>
      </div>
      <nav>
        <button class="nav-item active" type="button">
          <span class="glyph">▦</span>
          <span>
            <strong>班级看板</strong>
            <small>汇总 / 科目构成 / 匿名榜</small>
          </span>
        </button>
      </nav>
      <button class="logout" type="button" @click="emit('logout')">退出登录</button>
    </aside>

    <main class="main">
      <header class="head">
        <div>
          <span class="eyebrow">CLASS INSIGHT</span>
          <h1>{{ currentClass?.class_name || '班级看板' }}</h1>
          <p class="sub">
            共 {{ summary?.privacy?.student_count ?? currentClass?.student_count ?? '—' }} 名学生
            · {{ weekRange || '按周汇总' }} · 人均按班级学生总数计算
          </p>
        </div>
        <div class="head-actions">
          <div class="seg">
            <button type="button" :class="{ on: weekKind === 'current' }" @click="weekKind = 'current'">本周</button>
            <button type="button" :class="{ on: weekKind === 'previous' }" @click="weekKind = 'previous'">上周</button>
          </div>
          <button class="refresh" type="button" :disabled="loading" @click="refresh">
            {{ loading ? '刷新中…' : '刷新' }}
          </button>
        </div>
      </header>

      <p v-if="error" class="error" role="alert">{{ error }}</p>

      <section v-if="suppressed" class="suppressed">
        <div class="suppressed-icon">🔒</div>
        <div>
          <h2>{{ summary?.message || '人数不足，暂不展示' }}</h2>
          <p>
            该班学生 {{ summary?.privacy?.student_count }} 人，不足 {{ threshold }} 人。
            为保护学生隐私，无法展示分钟数与个人明细。
          </p>
          <p class="privacy-note">班级学生名单仍可查看（仅姓名与账号，不含任何学习数据）。</p>
        </div>
      </section>

      <template v-else>
        <section class="cards">
          <article v-for="card in cards" :key="card.title" class="card" :class="card.tone">
            <span class="card-title">{{ card.title }}</span>
            <p class="card-value">
              {{ card.value }}<small>{{ card.unit }}</small>
            </p>
          </article>
        </section>

        <section class="panels">
          <div class="panel">
            <h3>科目构成</h3>
            <p v-if="!subjects.length" class="empty">本周还没有已完成的专注记录。</p>
            <ul v-else class="subjects">
              <li v-for="item in subjects" :key="item.subject_id">
                <div class="subject-line">
                  <span>{{ item.subject_name }}</span>
                  <span class="muted">{{ item.minutes }} 分钟 · {{ item.ratio }}%</span>
                </div>
                <div class="bar"><i :style="{ width: `${Math.max(item.ratio, 2)}%` }" /></div>
              </li>
            </ul>
            <p v-if="topSubject" class="hint">
              占比最高：{{ topSubject.subject_name }}（{{ topSubject.ratio }}%）
            </p>
          </div>

          <div class="panel">
            <h3>匿名时长榜 <span class="tag">仅匿名编号 + {{ weekLabel }}分钟</span></h3>
            <p v-if="!entries.length" class="empty">本周暂无可上榜的记录。</p>
            <ol v-else class="board">
              <li v-for="item in entries" :key="item.rank">
                <span class="rank">{{ item.rank }}</span>
                <span class="alias">{{ item.alias }}</span>
                <span class="minutes">{{ item.minutes }} 分钟</span>
              </li>
            </ol>
            <p class="hint">
              榜单不可点击展开。
            </p>
          </div>
        </section>
      </template>

      <section class="panel roster-panel">
        <h3>
          班级学生
          <span class="tag">共 {{ roster?.count ?? 0 }} 人 · 不含学习数据</span>
        </h3>
        <p v-if="!roster" class="empty">正在加载名单...</p>
        <ul v-else class="roster">
          <li v-for="(item, index) in roster.students" :key="item.username">
            <span class="roster-index">{{ index + 1 }}</span>
            <span class="roster-name">{{ item.alias }}</span>
            <span class="roster-account">{{ item.username }}</span>
            <span class="roster-state" :class="{ off: !item.active }">
              {{ item.active ? '在读' : '已停用' }}
            </span>
          </li>
        </ul>
        <p class="hint">
          名单仅用于班级管理，不含分钟数或个人记录；名单与匿名榜互不关联。
        </p>
      </section>
    </main>
  </div>
</template>

<style scoped>
.teacher-shell {
  display: grid;
  grid-template-columns: 268px 1fr;
  min-height: 100vh;
  background: #f4f6fb;
}

.side {
  background: linear-gradient(180deg, #17265f, #24386f 60%, #1b2a5c);
  color: #e8ecf9;
  padding: 28px 22px;
  display: flex;
  flex-direction: column;
  gap: 22px;
}

.brand {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 19px;
  font-weight: 750;
}

.brand-icon {
  width: 38px;
  height: 38px;
  border-radius: 12px;
  display: grid;
  place-items: center;
  background: #ffffff22;
}

.role-card {
  background: #ffffff12;
  border-radius: 14px;
  padding: 14px;
}

.role-tag {
  display: inline-block;
  font-size: 11px;
  letter-spacing: 1px;
  background: #ffffff26;
  border-radius: 999px;
  padding: 3px 9px;
  margin-bottom: 8px;
}

.role-card strong { display: block; font-size: 15px; }
.role-card p { margin: 8px 0 0; font-size: 12px; line-height: 1.7; color: #c3cdf0; }

.nav-item {
  width: 100%;
  display: flex;
  gap: 12px;
  align-items: center;
  background: #ffffff1a;
  border: 1px solid #ffffff1f;
  color: #fff;
  border-radius: 12px;
  padding: 12px;
  cursor: pointer;
  text-align: left;
}

.nav-item .glyph { font-size: 17px; }
.nav-item strong { display: block; font-size: 14px; }
.nav-item small { color: #bcc7ec; font-size: 11px; }

.side-note {
  font-size: 12px;
  line-height: 1.8;
  color: #b7c3ea;
  margin: 0;
}

.logout {
  margin-top: auto;
  background: #ffffff1a;
  border: 1px solid #ffffff26;
  color: #fff;
  border-radius: 10px;
  padding: 10px;
  cursor: pointer;
}

.main { padding: 34px 40px 56px; }

.head {
  display: flex;
  justify-content: space-between;
  gap: 24px;
  align-items: flex-start;
  flex-wrap: wrap;
}

.eyebrow { font-size: 11px; letter-spacing: 2px; color: #526ad2; font-weight: 700; }
h1 { margin: 10px 0 6px; font-size: 30px; color: #1d2b50; }
.sub { margin: 0; color: #6d7a93; font-size: 13px; }

.head-actions { display: flex; gap: 10px; align-items: center; }

.seg {
  display: inline-flex;
  background: #fff;
  border: 1px solid #dde3f0;
  border-radius: 10px;
  overflow: hidden;
}

.seg button {
  border: 0;
  background: transparent;
  padding: 9px 16px;
  cursor: pointer;
  color: #56617c;
  font-size: 13px;
}

.seg button.on { background: #405cc7; color: #fff; }

.refresh {
  background: #fff;
  border: 1px solid #dde3f0;
  border-radius: 10px;
  padding: 9px 16px;
  cursor: pointer;
  color: #3c4a66;
  font-size: 13px;
}

.refresh:disabled { opacity: .6; cursor: progress; }

.error {
  margin: 18px 0 0;
  background: #fff1f1;
  color: #b32d3d;
  border-radius: 10px;
  padding: 12px 14px;
  font-size: 13px;
}

.suppressed {
  margin-top: 22px;
  display: flex;
  gap: 18px;
  align-items: flex-start;
  background: #fff;
  border: 1px dashed #cdd6ea;
  border-radius: 18px;
  padding: 28px;
}

.suppressed-icon { font-size: 30px; }
.suppressed h2 { margin: 0 0 8px; font-size: 20px; color: #1d2b50; }
.suppressed p { margin: 0; color: #6d7a93; font-size: 13px; line-height: 1.8; }

.cards {
  margin-top: 22px;
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
  gap: 16px;
}

.card {
  background: #fff;
  border-radius: 16px;
  padding: 18px 20px;
  border-top: 3px solid #405cc7;
  box-shadow: 0 6px 20px #1d37600a;
}

.card.purple { border-top-color: #7a5ad6; }
.card.mint { border-top-color: #21a179; }
.card.amber { border-top-color: #d99123; }

.card-title { font-size: 12px; color: #7b87a0; }
.card-value { margin: 10px 0 0; font-size: 30px; font-weight: 750; color: #1d2b50; }
.card-value small { font-size: 13px; font-weight: 500; color: #7b87a0; margin-left: 6px; }

.panels {
  margin-top: 22px;
  display: grid;
  grid-template-columns: 1.2fr 1fr;
  gap: 18px;
}

.panel {
  background: #fff;
  border-radius: 16px;
  padding: 22px;
  box-shadow: 0 6px 20px #1d37600a;
}

.panel h3 { margin: 0 0 14px; font-size: 15px; color: #22315a; }

.roster-panel { margin-top: 18px; }
.roster {
  list-style: none;
  margin: 0;
  padding: 0;
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
}
.roster li {
  display: grid;
  grid-template-columns: 24px 1fr auto auto;
  gap: 10px;
  align-items: center;
  background: #f7f9fe;
  border-radius: 10px;
  padding: 9px 12px;
  font-size: 13px;
}
.roster-index { color: #8a95ad; font-size: 12px; }
.roster-name { font-weight: 600; color: #26365f; }
.roster-account { color: #7b87a0; font-size: 12px; }
.roster-state {
  font-size: 11px;
  color: #2f7a5c;
  background: #e8f6ef;
  border-radius: 999px;
  padding: 2px 8px;
}
.roster-state.off { color: #9a5a5a; background: #f8eeee; }

.tag {
  font-size: 11px;
  font-weight: 500;
  color: #526ad2;
  background: #eef2ff;
  border-radius: 999px;
  padding: 3px 9px;
  margin-left: 6px;
}

.subjects { list-style: none; margin: 0; padding: 0; display: grid; gap: 14px; }
.subject-line { display: flex; justify-content: space-between; font-size: 13px; color: #354063; }
.muted { color: #7b87a0; font-size: 12px; }

.bar { margin-top: 6px; height: 8px; background: #eef1f8; border-radius: 999px; overflow: hidden; }
.bar i { display: block; height: 100%; background: linear-gradient(90deg, #405cc7, #7a5ad6); }

.board { list-style: none; margin: 0; padding: 0; display: grid; gap: 10px; }
.board li {
  display: grid;
  grid-template-columns: 28px 1fr auto;
  gap: 10px;
  align-items: center;
  background: #f7f9fe;
  border-radius: 10px;
  padding: 10px 12px;
  font-size: 13px;
  color: #2b3757;
}

.rank {
  width: 24px; height: 24px;
  display: grid; place-items: center;
  border-radius: 8px;
  background: #e8edfb;
  color: #3d54ad;
  font-weight: 700;
  font-size: 12px;
}

.alias { font-weight: 600; }
.minutes { color: #405cc7; font-weight: 700; }
.empty { color: #8a94a8; font-size: 13px; margin: 0; }
.hint { margin: 14px 0 0; color: #8a94a8; font-size: 12px; line-height: 1.7; }
.privacy-note { margin: 8px 0 0; color: #8a94a8; font-size: 12px; line-height: 1.7; }

@media (max-width: 980px) {
  .teacher-shell { grid-template-columns: 1fr; }
  .side { flex-direction: row; flex-wrap: wrap; align-items: center; }
  .side-note { display: none; }
  .logout { margin: 0; }
  .main { padding: 24px 20px 40px; }
  .panels { grid-template-columns: 1fr; }
  .roster { grid-template-columns: 1fr; }
}
</style>
