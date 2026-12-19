# AI 辅助使用记录（3 条）

课程需求六.1：可使用 AI 编程助手辅助开发，须提交 3 条使用记录，说明**提问摘要、采纳内容、
人工修改与测试方法**，并与**代码或视频片段对应**。

本项目使用 DeepSeek 编程助手辅助开发。每条记录都对应到一个真实提交与自动化测试，
可按提交号回溯改动。

---

## 记录 1：并发扫描的幂等写入

**提问摘要**
定时触发器和手工触发可能同时执行，请实现「同一轮连续学习只颁一次勋章」的落库逻辑，
并发下不能产生第二条记录，且接口返回的插入计数要与数据库一致。

**采纳内容**
AI 给出 `INSERT INTO user_badges ... ON DUPLICATE KEY UPDATE id = id` 的写法，
用 `(student_id, badge_rule_id, streak_start_date)` 唯一键兜底，并据此统计 `summary.inserted`。
这部分思路正确，直接采用作为第一版。

**人工修改**
并发测试发现两个请求都返回 `inserted=1`，但数据库只有一条记录——计数不真实。
人工判断问题来自 MySQL 对「冲突后更新为相同值」的 affected-rows 语义不稳定，
改为 `INSERT IGNORE`（rowcount 语义明确：1=真正插入，0=唯一键冲突被忽略），
并补充注释说明为什么不用原来的写法。

**测试方法**
新增 `tests/test_week4_concurrency.py::test_01`：两个线程同时调用扫描接口，
断言「两个响应 inserted 之和 = 1」且「user_badges 只有 1 条」。
修复前重复 8 轮全部复现 `[1,1]`，修复后 8 轮稳定 `[1,0]`；
全量 133 条测试通过；`docs/week4-test-cases.md` 第二节记录了失败现象、根因与修复前后对比。

**修改前后关键代码**

```diff
# backend/app/scheduled.py::_persist
-                INSERT INTO user_badges
+                INSERT IGNORE INTO user_badges
-                ON DUPLICATE KEY UPDATE id = id
+        # INSERT IGNORE 的 rowcount 语义明确：1=真正插入，0=唯一键已存在被忽略。
+        # 早期版本用 ON DUPLICATE KEY UPDATE id = id，并发下 MySQL 对「更新为相同值」
+        # 会让 summary.inserted 虚报，故改为 INSERT IGNORE。
```

**对应代码 / 视频**
- 提交 `58caf92`，文件 `backend/app/scheduled.py`（`_persist`）、`tests/test_week4_concurrency.py`
- 录屏对应：管理员端修改勋章规则触发扫描（1:41 起）→ 华为云函数监控显示该次调用（2:34，01:00 定时触发与改规则触发的调用）

---

## 记录 2：匿名时长榜的编号化名

**提问摘要**
需求要求班主任只能看「匿名时长榜」，但页面上的化名是可识别到个人的字符串
（`demo6_alias01` 这类），请改成 `学生#四位数字` 格式（如 `学生#1064`），且不能反查到学生。

**采纳内容**
AI 提出服务端按学生 id 做 SHA-256 哈希取模生成编号、盐值不返回、班内撞号时重算的方案，
并建议接口字段名保持 `alias` 不变以兼容前端。方案采用。

**人工修改**
人工补充两条约束：编号必须**同一学生稳定**（否则本周/上周对比会错位）；
编号不得等于数据库里的任何 `users.alias`，并据此调整了断言。
同时把查询从 `SELECT u.alias` 改为只取 `u.id` 聚合，连原始化名都不从库里查。

**测试方法**
`tests/test_teacher_console.py::test_02` 增加：格式 `^学生#\d{4}$`、两次请求编号相同、
班内唯一、编号不等于 `users.alias`；`e2e/teacher-pages.mjs` 断言页面出现
「学生#四位数字」且不出现 `demo6_alias`。
实测 6 人班榜单：`学生#1928 50 分钟`、`学生#0415 20 分钟`，9 条接口用例与 9 项页面检查全过。

**修改前后关键代码**

```diff
# backend/app/class_analytics.py::class_leaderboard
-                SELECT u.alias, COALESCE(SUM(r.minutes), 0) AS minutes
+                SELECT u.id AS student_id, COALESCE(SUM(r.minutes), 0) AS minutes
-                GROUP BY u.id, u.alias
+                GROUP BY u.id
-                ORDER BY minutes DESC, u.alias ASC
+                ORDER BY minutes DESC, u.id ASC
+    names = anonymized_names([int(row["student_id"]) for row in rows])
-                "alias": row["alias"] or "未设化名",
+                "alias": names[int(row["student_id"])],

# 新增编号生成（同一函数内）
+ANONYMIZED_NAME_TEMPLATE = "学生#{number:04d}"
+def anonymized_names(student_ids: list[int]) -> dict[int, str]:
+    """把学生 id 映射成稳定、不可反查的「学生#四位数字」"""
+    ...  # SHA-256(ANONYMIZE_SALT + id) 取模 10000，撞号时换 attempt 重算
```

**对应代码 / 视频**
- 提交 `c919792`，文件 `backend/app/class_analytics.py`（`anonymized_names`）、
  `tests/test_teacher_console.py`、`docs/class-privacy.md` 第 6 节
- 录屏对应：班主任端「班级看板 → 匿名时长榜」（1:35，demo_teacher6）

---

## 记录 3：页面文案去开发化

**提问摘要**
页面上混入了大量开发期文本（如「从数据库恢复未结束的会话」「占比由华为云函数返回，
本地同规则结果仅用于比对报警」「人均分母为班级有效学生数」「无记录日期不补零分」），
请按三类问题梳理：混入实现细节、措辞不当、术语不清晰；不要改动业务数据和统计口径。

**采纳内容**
AI 先扫全部前端组件的中文文本，生成 `docs/page-copy-review.md`：
按「端 → 页面 → 区块」列出约 200 条文本，三栏「原文 / 建议 / 类型」，
对未发现问题的条目留空。这份汇总表被采用为校对底稿。

**人工修改**
人工逐条校对并删减不需要处理的条目，只保留要改的行；对不确定项给出明确取舍：
保留「云端计算」来源标识（不写全「华为云函数工作流」）、统一叫「匿名编号」、
番茄钟按第七点改为 1–120 分钟自定义输入（默认 25，原「25分钟/1分钟」下拉选项随之移除）、
管理员端内部编码 `streak_7d` 删除、登录兜底页只保留「登录成功」。
AI 只按校对版执行，未列出的文本一律不动。

**测试方法**
`npm run build`（85 modules）通过；`e2e:student` 13 项、`e2e:teacher` 9 项、
`e2e:admin` 7 项全过（同步更新了依赖旧文案的断言）；
后端全量 133 条通过（文案改动不影响接口，用于回归确认）；
另外用 Playwright 实测「登录后默认页 = 学习总览」与「番茄钟自定义时长 1–120」两个功能点。

**修改前后关键代码**

```diff
# frontend/src/App.vue（登录成功兜底页：只保留「登录成功」）
-        <h1>你好，{{ user.alias || user.username }}！</h1>
-        <p>你的账号已经通过真实后端身份验证。</p>
-        <div class="info-card">当前登录信息 / 身份角色 / 班级ID / 认证状态</div>
-        <p class="next-note">下一阶段将根据角色接入任务管理、番茄钟及学习分析功能。</p>
+        <h1>登录成功</h1>

# frontend/src/components/StudentAnalytics.vue（文案示例，共 30+ 处同类改动）
-      error.value = '无法获取学习分析，请确认 FastAPI 服务及数据库连接正常。'
+      error.value = '暂时无法加载学习分析，请稍后重试。'
-          <p class="chart-hint">按专注开始时所属的 UTC+8 自然日归档。</p>
+          <p class="chart-hint">按北京时间自然日统计。</p>
-          <p class="chart-hint">占比由华为云函数返回（总分钟 X），本地同规则结果仅用于比对报警。</p>
+          <p class="chart-hint">科目占比由云端计算，总时长 X 分钟。</p>
-          <p class="chart-hint">无记录日期不补零分，也不跨缺失日期连线。</p>
+          <p class="chart-hint">仅展示有记录的日期。</p>
-          <small>取消的任务不计入分母；任务完成不等于专注时间。</small>
+          <small>已取消的任务不计入统计。</small>

# frontend/src/components/StudentFocus.vue（番茄钟自定义时长）
-        <label for="focus-minutes">计划专注时长</label>
-        <select id="focus-minutes" v-model.number="plannedMinutes" ...>
-          <option :value="25">25分钟（正式番茄钟）</option>
-          <option :value="1">1分钟（联调测试）</option>
+        <label for="focus-minutes">计划专注时长（分钟）</label>
+        <input id="focus-minutes" v-model.number="plannedMinutes"
+               type="number" min="1" max="120" step="1" ... />
+        <p class="help-text">默认 25 分钟，可自定义 1–120 分钟。</p>
```

**对应代码 / 视频**
- 提交 `d087f30`、`059bdd2`，文件 `frontend/src/App.vue`、`frontend/src/components/*.vue`、
  `docs/page-copy-review.md`
- 录屏对应：登录页、学生端「学习总览 / 专注番茄钟 / 学习分析 / 学习周报」、
  班主任端「班级看板」、管理员端「基础配置」

---

## 附：与需求的对应

| 需求条款 | 说明 |
|---|---|
| 六.1 3 条使用记录 | 本文件 |
| 每条含提问摘要 / 采纳内容 / 人工修改 / 测试方法 | 每条四节齐全 |
| 与代码或视频片段对应 | 每条标注提交号、文件与录屏对应页面 |
| 密钥不得写入仓库 | AI 辅助过程中产生的密钥只放在本地 `backend/.env`（gitignore），仓库无实值 |