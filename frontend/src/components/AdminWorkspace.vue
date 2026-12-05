<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import axios from 'axios'

const props = defineProps({
  user: { type: Object, required: true },
  token: { type: String, required: true },
})
const emit = defineEmits(['logout', 'unauthorized'])

const subjects = ref([])
const rules = ref([])
const loading = ref(false)
const error = ref('')
const notice = ref('')
const draftSubject = reactive({ subject_name: '' })
const subjectEdits = reactive({})
const ruleEdits = reactive({})

const authHeader = computed(() => ({ Authorization: `Bearer ${props.token}` }))
const enabledSubjects = computed(() => subjects.value.filter(item => item.enabled).length)

function handleError(err, fallback) {
  if (err.response?.status === 401) {
    emit('unauthorized')
    return
  }
  if (err.response?.status === 403) {
    error.value = '仅管理员可以进入管理端。'
  } else {
    error.value = err.response?.data?.detail || fallback
  }
}

async function loadAll() {
  loading.value = true
  error.value = ''
  try {
    const [subjectResponse, ruleResponse] = await Promise.all([
      axios.get('/api/admin/subjects', { headers: authHeader.value }),
      axios.get('/api/admin/badge-rules', { headers: authHeader.value }),
    ])
    subjects.value = subjectResponse.data.subjects ?? []
    rules.value = ruleResponse.data.rules ?? []
    for (const item of subjects.value) subjectEdits[item.subject_id] = item.subject_name
    for (const item of rules.value) {
      ruleEdits[item.rule_id] = {
        badge_name: item.badge_name,
        required_days: item.required_days,
      }
    }
  } catch (err) {
    handleError(err, '暂时无法获取管理数据。')
  } finally {
    loading.value = false
  }
}

function flash(message) {
  notice.value = message
  error.value = ''
  window.setTimeout(() => { if (notice.value === message) notice.value = '' }, 2600)
}

async function createSubject() {
  const name = draftSubject.subject_name.trim()
  if (!name) return
  try {
    await axios.post('/api/admin/subjects', { subject_name: name }, { headers: authHeader.value })
    draftSubject.subject_name = ''
    await loadAll()
    flash(`已新增科目「${name}」`)
  } catch (err) {
    handleError(err, '新增科目失败。')
  }
}

async function saveSubject(item) {
  const name = String(subjectEdits[item.subject_id] || '').trim()
  if (!name || name === item.subject_name) return
  try {
    await axios.patch(`/api/admin/subjects/${item.subject_id}`,
      { subject_name: name }, { headers: authHeader.value })
    await loadAll()
    flash(`科目已改名为「${name}」`)
  } catch (err) {
    handleError(err, '改名失败。')
  }
}

async function toggleSubject(item) {
  try {
    await axios.patch(`/api/admin/subjects/${item.subject_id}`,
      { enabled: !item.enabled }, { headers: authHeader.value })
    await loadAll()
    flash(`科目「${item.subject_name}」已${item.enabled ? '停用' : '启用'}`)
  } catch (err) {
    handleError(err, '切换科目状态失败。')
  }
}

async function saveRule(item) {
  const draft = ruleEdits[item.rule_id]
  const days = Number(draft.required_days)
  if (!Number.isInteger(days) || days < 1) {
    error.value = '连续天数必须是 ≥1 的整数。'
    return
  }
  try {
    await axios.patch(`/api/admin/badge-rules/${item.rule_id}`,
      { badge_name: draft.badge_name, required_days: days }, { headers: authHeader.value })
    await loadAll()
    flash(`勋章规则已更新为连续 ${days} 天`)
  } catch (err) {
    handleError(err, '保存勋章规则失败。')
  }
}

async function toggleRule(item) {
  try {
    await axios.patch(`/api/admin/badge-rules/${item.rule_id}`,
      { enabled: !item.enabled }, { headers: authHeader.value })
    await loadAll()
    flash(`勋章规则已${item.enabled ? '停用' : '启用'}`)
  } catch (err) {
    handleError(err, '切换规则状态失败。')
  }
}

onMounted(loadAll)
</script>

<template>
  <div class="admin-shell">
    <aside class="side">
      <div class="brand">
        <div class="brand-icon">时</div>
        <span>智学时光</span>
      </div>
      <div class="role-card">
        <span class="role-tag">管理员</span>
        <strong>{{ user.username }}</strong>
        <p>负责科目字典与勋章规则，不接触任何学生的学习时长。</p>
      </div>
      <nav>
        <button class="nav-item active" type="button">
          <span class="glyph">⚙</span>
          <span>
            <strong>基础配置</strong>
            <small>科目 / 勋章规则</small>
          </span>
        </button>
      </nav>
      <button class="logout" type="button" @click="emit('logout')">退出登录</button>
    </aside>

    <main class="main">
      <header class="head">
        <div>
          <span class="eyebrow">ADMIN CONSOLE</span>
          <h1>基础配置</h1>
          <p class="sub">
            共 {{ subjects.length }} 个科目（启用 {{ enabledSubjects }} 个）· {{ rules.length }} 条勋章规则
          </p>
        </div>
        <button class="refresh" type="button" :disabled="loading" @click="loadAll">
          {{ loading ? '加载中…' : '刷新' }}
        </button>
      </header>

      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <p v-if="notice" class="notice" role="status">{{ notice }}</p>

      <section class="guard">
        <strong>系统不提供「代学生补记时长」</strong>
        <p>
          管理端只有科目与勋章规则两类配置，没有任何写入学习记录的接口与入口；
          学生时长只能由学生本人完成专注产生，管理员无法代为补录。
        </p>
      </section>

      <section class="panels">
        <div class="panel">
          <h3>科目维护</h3>
          <form class="inline-form" @submit.prevent="createSubject">
            <input
              v-model="draftSubject.subject_name"
              type="text"
              maxlength="80"
              placeholder="新增科目名称，例如：物理"
              aria-label="新增科目名称"
            />
            <button type="submit">新增</button>
          </form>
          <ul class="rows">
            <li v-for="item in subjects" :key="item.subject_id" :class="{ disabled: !item.enabled }">
              <span class="id">#{{ item.subject_id }}</span>
              <input
                v-model="subjectEdits[item.subject_id]"
                type="text"
                maxlength="80"
                :aria-label="`科目 ${item.subject_id} 名称`"
              />
              <button class="ghost" type="button" @click="saveSubject(item)">保存</button>
              <button class="ghost" type="button" @click="toggleSubject(item)">
                {{ item.enabled ? '停用' : '启用' }}
              </button>
              <span class="state" :class="item.enabled ? 'on' : 'off'">
                {{ item.enabled ? '启用中' : '已停用' }}
              </span>
            </li>
          </ul>
          <p class="hint">科目被任务与学习记录引用，因此只支持停用，不提供删除。</p>
        </div>

        <div class="panel">
          <h3>勋章规则</h3>
          <ul class="rows rules">
            <li v-for="item in rules" :key="item.rule_id" :class="{ disabled: !item.enabled }">
              <span class="id">{{ item.badge_code }}</span>
              <input
                v-model="ruleEdits[item.rule_id].badge_name"
                type="text"
                maxlength="100"
                :aria-label="`规则 ${item.rule_id} 名称`"
              />
              <input
                v-model.number="ruleEdits[item.rule_id].required_days"
                type="number"
                min="1"
                max="365"
                class="days"
                :aria-label="`规则 ${item.rule_id} 连续天数`"
              />
              <span class="unit">天</span>
              <button class="ghost" type="button" @click="saveRule(item)">保存</button>
              <button class="ghost" type="button" @click="toggleRule(item)">
                {{ item.enabled ? '停用' : '启用' }}
              </button>
              <span class="state" :class="item.enabled ? 'on' : 'off'">
                {{ item.enabled ? '启用中' : '已停用' }}
              </span>
            </li>
          </ul>
          <p class="hint">
            规则的「连续天数」决定颁勋门槛；停用后学生端判定会返回「勋章规则未启用」，
            已颁发的历史勋章不受影响。
          </p>
        </div>
      </section>
    </main>
  </div>
</template>

<style scoped>
.admin-shell {
  display: grid;
  grid-template-columns: 268px 1fr;
  min-height: 100vh;
  background: #f4f6fb;
}

.side {
  background: linear-gradient(180deg, #1b2a5c, #2a3f7a 60%, #1c2b5e);
  color: #e8ecf9;
  padding: 28px 22px;
  display: flex;
  flex-direction: column;
  gap: 22px;
}

.brand { display: flex; align-items: center; gap: 10px; font-size: 19px; font-weight: 750; }
.brand-icon {
  width: 38px; height: 38px; border-radius: 12px;
  display: grid; place-items: center; background: #ffffff22;
}

.role-card { background: #ffffff12; border-radius: 14px; padding: 14px; }
.role-tag {
  display: inline-block; font-size: 11px; letter-spacing: 1px;
  background: #ffffff26; border-radius: 999px; padding: 3px 9px; margin-bottom: 8px;
}
.role-card strong { display: block; font-size: 15px; }
.role-card p { margin: 8px 0 0; font-size: 12px; line-height: 1.7; color: #c3cdf0; }

.nav-item {
  width: 100%; display: flex; gap: 12px; align-items: center;
  background: #ffffff1a; border: 1px solid #ffffff1f; color: #fff;
  border-radius: 12px; padding: 12px; cursor: pointer; text-align: left;
}
.nav-item .glyph { font-size: 17px; }
.nav-item strong { display: block; font-size: 14px; }
.nav-item small { color: #bcc7ec; font-size: 11px; }

.logout {
  margin-top: auto; background: #ffffff1a; border: 1px solid #ffffff26;
  color: #fff; border-radius: 10px; padding: 10px; cursor: pointer;
}

.main { padding: 34px 40px 56px; }
.head { display: flex; justify-content: space-between; align-items: flex-start; gap: 20px; flex-wrap: wrap; }
.eyebrow { font-size: 11px; letter-spacing: 2px; color: #526ad2; font-weight: 700; }
h1 { margin: 10px 0 6px; font-size: 30px; color: #1d2b50; }
.sub { margin: 0; color: #6d7a93; font-size: 13px; }

.refresh {
  background: #fff; border: 1px solid #dde3f0; border-radius: 10px;
  padding: 9px 16px; cursor: pointer; color: #3c4a66; font-size: 13px;
}
.refresh:disabled { opacity: .6; cursor: progress; }

.error { margin: 18px 0 0; background: #fff1f1; color: #b32d3d; border-radius: 10px; padding: 12px 14px; font-size: 13px; }
.notice { margin: 18px 0 0; background: #eaf7f1; color: #146c4f; border-radius: 10px; padding: 12px 14px; font-size: 13px; }

.guard {
  margin-top: 20px; background: #fff; border-left: 4px solid #405cc7;
  border-radius: 12px; padding: 18px 20px; box-shadow: 0 6px 20px #1d37600a;
}
.guard strong { color: #1d2b50; font-size: 15px; }
.guard p { margin: 8px 0 0; color: #6d7a93; font-size: 13px; line-height: 1.8; }

.panels { margin-top: 20px; display: grid; grid-template-columns: 1fr 1fr; gap: 18px; }
.panel { background: #fff; border-radius: 16px; padding: 22px; box-shadow: 0 6px 20px #1d37600a; }
.panel h3 { margin: 0 0 14px; font-size: 15px; color: #22315a; }

.inline-form { display: flex; gap: 8px; margin-bottom: 14px; }
.inline-form input {
  flex: 1; border: 1px solid #dde3f0; border-radius: 9px; padding: 9px 12px; font-size: 13px;
}
.inline-form button {
  border: 0; background: #405cc7; color: #fff; border-radius: 9px;
  padding: 9px 16px; cursor: pointer; font-size: 13px;
}

.rows { list-style: none; margin: 0; padding: 0; display: grid; gap: 10px; }
.rows li {
  display: grid;
  grid-template-columns: auto 1fr auto auto auto;
  gap: 8px; align-items: center;
  background: #f7f9fe; border-radius: 10px; padding: 9px 11px; font-size: 13px;
}
.rows.rules li { grid-template-columns: auto 1fr 76px auto auto auto auto; }
.rows li.disabled { opacity: .62; }
.rows input {
  border: 1px solid #e2e7f3; border-radius: 8px; padding: 7px 9px;
  font-size: 13px; color: #2b3757; background: #fff; min-width: 0;
}
.rows input.days { width: 76px; }
.id { color: #7b87a0; font-size: 12px; }
.unit { color: #7b87a0; font-size: 12px; margin-left: -4px; }
.ghost {
  border: 1px solid #dde3f0; background: #fff; color: #3c4a66;
  border-radius: 8px; padding: 6px 10px; cursor: pointer; font-size: 12px;
}
.state { font-size: 11px; border-radius: 999px; padding: 3px 9px; }
.state.on { background: #e7f6ee; color: #146c4f; }
.state.off { background: #f2f3f7; color: #7b87a0; }
.hint { margin: 14px 0 0; color: #8a94a8; font-size: 12px; line-height: 1.7; }

@media (max-width: 1080px) {
  .admin-shell { grid-template-columns: 1fr; }
  .side { flex-direction: row; flex-wrap: wrap; align-items: center; }
  .logout { margin: 0; }
  .main { padding: 24px 20px 40px; }
  .panels { grid-template-columns: 1fr; }
}
</style>
