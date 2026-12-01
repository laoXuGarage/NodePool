<script setup>
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { api, formatTs, logLevelLabel, logSourceLabel } from '../api'
import NpChart from '../components/charts/NpChart.vue'
import NpCountUp from '../components/charts/NpCountUp.vue'
import { isDark } from '../theme'
import {
  buildScoreTrendOption,
  buildRingOption,
  buildGroupBarOption,
  buildHistoryOption
} from '../components/charts/options'

/* ---------------------------------------------------------------- 数据状态与请求
   请求路径 / 参数 / 频率与改版前完全一致：/api/dashboard、/api/logs?limit=100、8s 轮询。 */
const data = ref(null)
const loading = ref(false)
const error = ref('')
const isMobile = ref(false)
const reduceMotion = ref(false)
const replayKey = ref(0)
let mq = null
let timer = null
function syncMobile(e) { isMobile.value = e.matches }

const logList = ref([])
const logLevelFilter = ref('')
const LOG_LEVEL_OPTIONS = [
  { value: '', label: '全部' },
  { value: 'INFO', label: '信息' },
  { value: 'WARN', label: '警告' },
  { value: 'ERROR', label: '错误' }
]
const filteredLogs = computed(() => {
  if (!logLevelFilter.value) return logList.value
  return logList.value.filter(r => String(r.level).toUpperCase() === logLevelFilter.value)
})

const runtime = computed(() => (data.value?.runtime) || {})
const progress = computed(() => runtime.value.progress || 0)
const running = computed(() => !!runtime.value.running)

const SUGGESTION_META = {
  renew: { label: '建议续订', type: 'success' },
  watch: { label: '观察', type: 'warning' },
  drop: { label: '不建议', type: 'danger' }
}
function suggestionMeta(key) { return SUGGESTION_META[key] || { label: key || '—', type: 'info' } }
function statusTip(score) {
  if (!score) return ''
  if (score.data_status !== 'sufficient') return '历史数据不足，分数仅供参考，不给出可靠续订结论'
  if (!score.core_reliable) return '核心指标（业务/下发）数据缺失，结论仅供参考'
  return ''
}
function downloadTip(score) {
  const d = score?.download_detail
  if (!d) return ''
  return `测速质量 ${d.quality} · 速度表现 ${d.speed}`
}
function stabilityTip(score) {
  const s = score?.stability_detail
  if (!s) return ''
  const parts = []
  const name = { qualified: '下发', availability: '业务', download: '下载' }
  for (const k of ['qualified', 'availability', 'download']) {
    if (s[k]) parts.push(`${name[k]} 均值${s[k].mean} 波动${s[k].std}（${s[k].n}天）`)
  }
  return parts.join(' · ')
}
const SPEED_STATUS_META = {
  normal: '正常测速', excluded: '人工排除', pending: '待测速',
  source_failed: '源异常', error: '测速异常', stale: '已过期'
}
function totalColor(total) {
  if (total == null) return '#8a9a9a'
  if (total >= 80) return '#2f9c6a'
  if (total >= 60) return '#b9830c'
  return '#c96a4a'
}
function dimText(v) { return v == null ? '—' : v }

/* ---------------------------------------------------------------- 图表 option（纯前端派生） */
const trend = computed(() => data.value?.score_trend || { airports: [], points: [] })
// 主题切换时 ECharts option 按深色配色重算；请求与轮询不受影响。
const chartFlags = computed(() => ({ dark: isDark.value, animate: !reduceMotion.value }))
const themeKey = computed(() => (isDark.value ? 1 : 0))

const scoreTrendOption = computed(() => buildScoreTrendOption({
  trend: trend.value, ...chartFlags.value
}))
const ringOption = computed(() => buildRingOption({
  nodes: {
    total: data.value?.nodes_total || 0,
    available: data.value?.nodes_available || 0,
    qualified: data.value?.nodes_qualified || 0,
    unavailable: data.value?.nodes_unavailable || 0
  },
  ...chartFlags.value
}))
const groupBarOption = computed(() => buildGroupBarOption({
  groups: data.value?.groups || [], ...chartFlags.value
}))
const historyOption = computed(() => buildHistoryOption({
  history: data.value?.share_history || [], ...chartFlags.value
}))

/* ---------------------------------------------------------------- 请求与业务动作（原样保留） */
async function load(silent = false) {
  if (!silent) loading.value = true
  try {
    data.value = await api.get('/api/dashboard')
    error.value = ''
  } catch (e) {
    if (!silent) { ElMessage.error(e.message); error.value = e.message }
  } finally { loading.value = false }
}

async function loadLogs() {
  try {
    logList.value = await api.get('/api/logs?limit=100')
  } catch { /* 日志面板独立容错，不影响主面板 */ }
}

async function startDetect() {
  try {
    await api.post('/api/run', {})
    ElMessage.success('已开始节点检测')
    await load(true)
  } catch (e) { ElMessage.error(e.message) }
}
async function pause() {
  try { await api.post('/api/run/pause', {}); await load(true) } catch (e) { ElMessage.error(e.message) }
}
async function resume() {
  try { await api.post('/api/run/resume', {}); await load(true) } catch (e) { ElMessage.error(e.message) }
}
async function stop() {
  try { await ElMessageBox.confirm('确定停止当前检测吗？已完成的结果会保留。', '停止检测', { type: 'warning' }) }
  catch { return }
  try { await api.post('/api/run/stop', {}); await load(true) } catch (e) { ElMessage.error(e.message) }
}
async function rebuild() {
  try {
    const meta = await api.post('/api/subscription/rebuild', {})
    ElMessage.success(`已重新生成：${meta.nodes} 个节点`)
    await load(true)
  } catch (e) { ElMessage.error(e.message) }
}

/* ---------------------------------------------------------------- 纯视觉动效 */
function replay() {
  replayKey.value += 1
  document.querySelectorAll('.np2-rise').forEach((el) => {
    el.classList.add('is-off')
    void el.offsetWidth
    el.classList.remove('is-off')
  })
}
function onParallax(e) {
  if (reduceMotion.value) return
  const dx = e.clientX / window.innerWidth - 0.5
  const dy = e.clientY / window.innerHeight - 0.5
  document.querySelectorAll('.np2-blob').forEach((b, i) => {
    const k = [26, -20, 14][i] || 12
    b.style.setProperty('--px', `${dx * k}px`)
    b.style.setProperty('--py', `${dy * k}px`)
  })
}

onMounted(() => {
  mq = window.matchMedia('(max-width: 768px)')
  isMobile.value = mq.matches
  mq.addEventListener('change', syncMobile)
  reduceMotion.value = !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches)
  load()
  loadLogs()
  timer = setInterval(() => { load(true); loadLogs() }, 8000)
  window.addEventListener('mousemove', onParallax, { passive: true })
})
onUnmounted(() => {
  if (mq) mq.removeEventListener('change', syncMobile)
  if (timer) clearInterval(timer)
  window.removeEventListener('mousemove', onParallax)
})
</script>

<template>
  <div class="np2-page">
    <!-- 有机背景装饰（纯装饰，不拦截交互） -->
    <div class="np2-bg" aria-hidden="true">
      <div class="np2-blob b1" /><div class="np2-blob b2" /><div class="np2-blob b3" />
    </div>

    <!-- 三个状态标签移到壳层右上角，页面头部保持干净 -->
    <Teleport to="#np-topbar-tools">
      <div class="np2-tools np2-tools-in-topbar">
        <span class="np2-chip"><i class="np2-live" />实时</span>
        <span class="np2-chip"><b>ECharts</b> 渲染</span>
        <button type="button" class="np2-chip solid" @click="replay">重播动效</button>
      </div>
    </Teleport>

    <header class="np2-head np2-rise" style="animation-delay:.02s">
      <div>
        <div class="np2-eyebrow">Dashboard / 总览</div>
        <h1>节点池概览</h1>
        <p class="np2-sub">最近完成 {{ formatTs(runtime.last_cycle_at) }} · 每 8 秒自动刷新</p>
      </div>
    </header>

    <!-- 加载态：骨架屏 -->
    <div v-if="loading && !data" class="np2-skeleton" role="status" aria-label="正在载入仪表盘数据">
      <div class="np2-sk-row"><div v-for="i in 4" :key="i" class="np2-sk kpi" /></div>
      <div class="np2-sk-grid">
        <div class="np2-sk-col"><div class="np2-sk tall" /><div class="np2-sk" /><div class="np2-sk" /></div>
        <div class="np2-sk-col"><div class="np2-sk" /><div class="np2-sk" /><div class="np2-sk tall" /></div>
      </div>
    </div>

    <!-- 错误态：重试仍走同一个接口 -->
    <div v-else-if="error && !data" class="np2-card np2-error np2-rise" role="alert">
      <div class="np2-err-ico">!</div>
      <h2>数据加载失败</h2>
      <p>{{ error }}</p>
      <el-button type="primary" size="small" @click="load()">重新加载</el-button>
    </div>

    <template v-else>
      <!-- 指标卡：全部来自现有字段 -->
      <section class="np2-kpis" aria-label="关键指标">
        <article class="np2-card np2-kpi gold np2-rise" style="animation-delay:.06s">
          <div class="np2-kpi-label">节点总数</div>
          <div class="np2-kpi-value"><NpCountUp :value="data?.nodes_total ?? 0" /></div>
          <div class="np2-kpi-hint">nodes_total · 启用机场下的全部节点</div>
          <span class="np2-kpi-trend">全部在册</span>
          <div class="np2-kpi-ico" aria-hidden="true">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round">
              <circle cx="12" cy="12" r="2.6" /><circle cx="4.5" cy="6" r="1.7" /><circle cx="19.5" cy="6" r="1.7" />
              <circle cx="4.5" cy="18" r="1.7" /><circle cx="19.5" cy="18" r="1.7" />
              <path d="M6 7.2 9.9 10.7M18 7.2 14.1 10.7M6 16.8 9.9 13.3M18 16.8 14.1 13.3" />
            </svg>
          </div>
        </article>
        <article class="np2-card np2-kpi ink np2-rise" style="animation-delay:.14s">
          <div class="np2-kpi-label">已入选订阅</div>
          <div class="np2-kpi-value"><NpCountUp :value="data?.nodes_qualified ?? 0" /></div>
          <div class="np2-kpi-hint">nodes_qualified · 可对外下发</div>
          <span class="np2-kpi-trend">当前缓存池</span>
          <div class="np2-kpi-ico" aria-hidden="true">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M20 6 9 17l-5-5" /></svg>
          </div>
        </article>
        <article class="np2-card np2-kpi plain np2-rise" style="animation-delay:.22s">
          <div class="np2-kpi-label">有业务标签</div>
          <div class="np2-kpi-value"><NpCountUp :value="data?.nodes_available ?? 0" /></div>
          <div class="np2-kpi-hint">nodes_available · 至少一个业务通过</div>
          <span class="np2-kpi-trend muted">检测通过</span>
          <div class="np2-kpi-ico" aria-hidden="true">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M4 7h16M4 12h16M4 17h10" /></svg>
          </div>
        </article>
        <article class="np2-card np2-kpi plain np2-rise" style="animation-delay:.3s">
          <div class="np2-kpi-label">未通过</div>
          <div class="np2-kpi-value"><NpCountUp :value="data?.nodes_unavailable ?? 0" /></div>
          <div class="np2-kpi-hint">nodes_unavailable · 未进入缓存池</div>
          <span class="np2-kpi-trend muted">待下轮检测</span>
          <div class="np2-kpi-ico" aria-hidden="true">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="12" r="9" /><path d="M12 8v5M12 16.5v.5" /></svg>
          </div>
        </article>
      </section>

      <div class="np2-grid">
        <!-- 左列 -->
        <div class="np2-col">
          <section class="np2-card np2-rise" style="animation-delay:.34s">
            <div class="np2-card-head">
              <div><h2>评分走势</h2><p>score_trend · 平滑曲线 / 渐变面积 / 十字准星</p></div>
              <span class="np2-badge gold">ECharts · line</span>
            </div>
            <NpChart v-if="scoreTrendOption" :option="scoreTrendOption" :replay-key="replayKey" :theme-key="themeKey"
                     height="262px" aria-label="机场评分走势折线图" />
            <div v-else class="np2-empty">暂无评分历史，完成一轮检测后生成走势</div>
            <p class="np2-note"><i />图例可点击筛选 · 悬停读数 · 按住 Shift 滚轮缩放</p>
          </section>

          <section class="np2-card np2-rise" style="animation-delay:.42s">
            <div class="np2-card-head">
              <div>
                <h2>机场评分</h2>
                <p>业务可用 20% · 下发合格 50% · 下载能力 10% · 长期稳定 20%</p>
              </div>
              <el-button size="small" plain @click="rebuild">按当前结果重新生成订阅</el-button>
            </div>
            <el-table v-if="data?.airports?.length" :data="data.airports" size="small" class="np2-table">
              <el-table-column label="机场" min-width="132" show-overflow-tooltip>
                <template #default="{ row }">
                  <div class="np2-row-main" :style="{ color: totalColor(row.score?.total) }">{{ row.name }}</div>
                  <div class="np2-row-sub">
                    <span>{{ SPEED_STATUS_META[row.speed_status] || row.speed_status || '—' }}</span>
                    <span v-if="row.score?.active_days"> · {{ row.score.active_days }}天</span>
                  </div>
                </template>
              </el-table-column>
              <el-table-column label="总分" width="64" align="center">
                <template #default="{ row }">
                  <span class="np2-score-total" :style="{ color: totalColor(row.score?.total) }">
                    {{ row.score?.total == null ? '—' : row.score.total }}
                  </span>
                </template>
              </el-table-column>
              <el-table-column label="业务" width="60" align="center">
                <template #default="{ row }">{{ dimText(row.score?.dimensions?.availability) }}</template>
              </el-table-column>
              <el-table-column label="下发" width="60" align="center">
                <template #default="{ row }">{{ dimText(row.score?.dimensions?.qualified) }}</template>
              </el-table-column>
              <el-table-column label="下载" width="60" align="center">
                <template #default="{ row }">
                  <span :title="downloadTip(row.score)">{{ dimText(row.score?.dimensions?.download) }}</span>
                </template>
              </el-table-column>
              <el-table-column label="稳定" width="60" align="center">
                <template #default="{ row }">
                  <span :title="stabilityTip(row.score)">{{ dimText(row.score?.dimensions?.stability) }}</span>
                </template>
              </el-table-column>
              <el-table-column label="建议" width="76">
                <template #default="{ row }">
                  <el-tag v-if="row.score?.suggestion" size="small"
                          :type="suggestionMeta(row.score.suggestion).type" :title="statusTip(row.score)">
                    {{ suggestionMeta(row.score.suggestion).label }}
                  </el-tag>
                  <span v-else class="np2-muted">—</span>
                </template>
              </el-table-column>
            </el-table>
            <div v-else class="np2-empty">暂无机场评分数据</div>
          </section>

          <section class="np2-card np2-rise" style="animation-delay:.5s">
            <div class="np2-card-head">
              <div><h2>近期趋势</h2><p>share_history · 节点 / 有标签 / 入选</p></div>
              <span class="np2-badge">ECharts · bar</span>
            </div>
            <NpChart v-if="historyOption" :option="historyOption" :replay-key="replayKey" :theme-key="themeKey"
                     height="224px" aria-label="近期节点趋势柱状图" />
            <div v-else class="np2-empty">暂无历史快照</div>
          </section>
        </div>

        <!-- 右列 -->
        <div class="np2-col">
          <section class="np2-card np2-rise" style="animation-delay:.38s">
            <div class="np2-card-head">
              <div><h2>节点检测</h2><p>只判断当前节点池，不触发拉取或发布</p></div>
              <div class="np2-actions">
                <template v-if="!running">
                  <el-button type="primary" size="small" @click="startDetect">开始检测</el-button>
                </template>
                <template v-else>
                  <el-button v-if="runtime.paused" size="small" @click="resume">继续</el-button>
                  <el-button v-else size="small" @click="pause">暂停</el-button>
                  <el-button size="small" type="danger" plain @click="stop">停止</el-button>
                </template>
              </div>
            </div>
            <div class="np2-detect">
              <div class="np2-progress-head">
                <span>阶段：{{ runtime.phase || '空闲' }}</span>
                <span class="np2-muted">进度 {{ runtime.done || 0 }}/{{ runtime.total || 0 }}</span>
              </div>
              <el-progress :percentage="progress" :stroke-width="10" :color="running ? '#e3a51b' : '#c3d3d2'" />
              <div class="np2-detect-meta">
                <span v-if="runtime.deferred" class="np2-warn">等待 {{ runtime.deferred_reason || '下载测速完成' }}</span>
                <span class="np2-muted">最近完成：{{ formatTs(runtime.last_cycle_at) }}</span>
              </div>
              <div v-if="data?.groups?.length" class="np2-chips">
                <el-tag v-for="g in data.groups" :key="g.id" effect="plain">{{ g.ident }} · 通过 {{ g.passed }}</el-tag>
              </div>
            </div>
          </section>

          <section class="np2-card np2-rise" style="animation-delay:.46s">
            <div class="np2-card-head">
              <div><h2>节点构成</h2><p>nodes_* · 互斥三段，合计 = 节点总数</p></div>
              <span class="np2-badge">pie</span>
            </div>
            <NpChart v-if="ringOption" :option="ringOption" :replay-key="replayKey" :theme-key="themeKey"
                     height="224px" aria-label="节点构成环形图" />
            <div v-else class="np2-empty">暂无节点数据</div>
          </section>

          <section class="np2-card np2-rise" style="animation-delay:.54s">
            <div class="np2-card-head">
              <div><h2>各分组通过数</h2><p>groups[].passed · 细柱 / 背景轨道</p></div>
              <span class="np2-badge gold">bar</span>
            </div>
            <NpChart v-if="groupBarOption" :option="groupBarOption" :replay-key="replayKey" :theme-key="themeKey"
                     height="200px" aria-label="各检测分组通过节点数柱状图" />
            <div v-else class="np2-empty">暂无分组数据</div>
          </section>

          <section class="np2-card np2-rise" style="animation-delay:.62s">
            <div class="np2-card-head">
              <div><h2>系统日志</h2><p>logs · 最近 100 条</p></div>
              <el-radio-group v-model="logLevelFilter" size="small">
                <el-radio-button v-for="o in LOG_LEVEL_OPTIONS" :key="o.value" :value="o.value">{{ o.label }}</el-radio-button>
              </el-radio-group>
            </div>
            <el-table v-if="filteredLogs.length" :data="filteredLogs" size="small" max-height="420" class="np2-table">
              <el-table-column label="时间" width="120">
                <template #default="{ row }">{{ formatTs(row.ts) }}</template>
              </el-table-column>
              <el-table-column label="级别" width="58">
                <template #default="{ row }">
                  <el-tag :type="row.level === 'ERROR' ? 'danger' : (row.level === 'WARN' ? 'warning' : 'info')" size="small">
                    {{ logLevelLabel(row.level) }}
                  </el-tag>
                </template>
              </el-table-column>
              <el-table-column label="来源" width="76">
                <template #default="{ row }">{{ logSourceLabel(row.source) }}</template>
              </el-table-column>
              <el-table-column prop="message" label="信息" show-overflow-tooltip />
            </el-table>
            <div v-else class="np2-empty">暂无匹配的日志</div>
          </section>
        </div>
      </div>

      <footer class="np2-foot np2-rise" style="animation-delay:.7s">
        <b>数据来源</b>
        <span class="np2-tag">/api/dashboard</span>
        <span class="np2-tag">score_trend</span>
        <span class="np2-tag">groups</span>
        <span class="np2-tag">share_history</span>
        <span class="np2-tag">logs</span>
        <span class="np2-foot-end">全部为现有字段 · 零新增接口 ✓</span>
      </footer>
    </template>
  </div>
</template>

<style scoped>
/* ---------------------------------------------------------------- 设计 token（局部，不改全局壳层） */
.np2-page {
  --ink: #2f4a47;
  --gold: #e3a51b;
  --card: #ffffff;
  --text: #223a38;
  --muted: #8a9a9a;
  --line: rgba(47, 74, 71, .10);
  --soft: rgba(47, 74, 71, .045);
  --shadow: 0 18px 40px -18px rgba(31, 58, 55, .28);
  --shadow-h: 0 26px 54px -18px rgba(31, 58, 55, .38);
  position: relative;
  min-height: 100%;
  padding: 8px 4px 12px;
  color: var(--text);
}

/* 背景有机形状 */
.np2-bg { position: fixed; inset: 0; overflow: hidden; pointer-events: none; z-index: 0; }
.np2-blob {
  position: absolute; border-radius: 50%; pointer-events: none; will-change: transform;
  transform: translate(var(--px, 0px), var(--py, 0px));
}
.np2-blob.b1 {
  width: 520px; height: 520px; left: -190px; top: -210px;
  background: radial-gradient(circle at 35% 35%, rgba(227, 165, 27, .20), rgba(227, 165, 27, 0) 68%);
  animation: np2FloatA 15s ease-in-out infinite;
}
.np2-blob.b2 {
  width: 640px; height: 640px; right: -230px; bottom: -290px;
  background: radial-gradient(circle at 50% 50%, rgba(47, 74, 71, .16), rgba(47, 74, 71, 0) 68%);
  animation: np2FloatB 19s ease-in-out infinite;
}
.np2-blob.b3 {
  width: 230px; height: 230px; right: 16%; top: -110px;
  border: 1px solid rgba(47, 74, 71, .10);
  animation: np2FloatA 22s ease-in-out infinite reverse;
}
@keyframes np2FloatA {
  0%, 100% { transform: translate(var(--px, 0px), var(--py, 0px)); }
  50% { transform: translate(calc(var(--px, 0px) + 14px), calc(var(--py, 0px) + 18px)); }
}
@keyframes np2FloatB {
  0%, 100% { transform: translate(var(--px, 0px), var(--py, 0px)); }
  50% { transform: translate(calc(var(--px, 0px) - 18px), calc(var(--py, 0px) - 14px)); }
}

/* 入场动效 */
.np2-rise { animation: np2Rise .72s cubic-bezier(.22, .61, .36, 1) backwards; }
.np2-rise.is-off { animation: none; }
@keyframes np2Rise { from { opacity: 0; transform: translateY(22px) scale(.985); } to { opacity: 1; transform: translateY(0) scale(1); } }

/* 顶部 */
.np2-head { position: relative; z-index: 1; display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; flex-wrap: wrap; margin-bottom: 22px; }
.np2-eyebrow { font-size: 10.5px; letter-spacing: 2px; text-transform: uppercase; color: var(--muted); font-weight: 700; }
.np2-head h1 { font-size: 25px; letter-spacing: -.6px; margin: 6px 0 4px; font-weight: 700; color: var(--text); }
.np2-sub { font-size: 12.5px; color: var(--muted); margin: 0; }
.np2-tools { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
.np2-chip {
  display: inline-flex; align-items: center; gap: 7px; background: var(--card);
  border: 1px solid var(--line); border-radius: 12px; padding: 8px 13px;
  font-size: 12px; color: var(--text); box-shadow: var(--shadow);
  transition: transform .25s, box-shadow .25s;
}
button.np2-chip { cursor: pointer; font-family: inherit; }
.np2-chip:hover { transform: translateY(-2px); box-shadow: var(--shadow-h); }
.np2-chip b { color: var(--gold); }
.np2-chip.solid { background: var(--ink); color: #fff; border-color: transparent; }
.np2-chip.solid:hover { background: #3c5b57; }
.np2-live { width: 7px; height: 7px; border-radius: 50%; background: #5dbb8a; animation: np2Pulse 2.2s ease-in-out infinite; }
@keyframes np2Pulse { 0%, 100% { box-shadow: 0 0 0 0 rgba(93, 187, 138, .55); } 50% { box-shadow: 0 0 0 6px rgba(93, 187, 138, 0); } }

/* 卡片 */
.np2-card {
  position: relative; z-index: 1; background: var(--card); border: 1px solid var(--line);
  border-radius: 22px; box-shadow: var(--shadow); padding: 20px 22px; min-width: 0;
  transition: transform .32s cubic-bezier(.22, .61, .36, 1), box-shadow .32s;
}
.np2-card:hover { transform: translateY(-4px); box-shadow: var(--shadow-h); }
.np2-card-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; margin-bottom: 8px; }
.np2-card-head h2 { font-size: 15px; margin: 0; font-weight: 700; letter-spacing: -.2px; color: var(--text); }
.np2-card-head p { font-size: 11px; color: var(--muted); margin: 4px 0 0; }
.np2-badge { font-size: 10px; font-weight: 700; letter-spacing: .5px; padding: 5px 9px; border-radius: 8px; background: var(--soft); color: var(--muted); white-space: nowrap; }
.np2-badge.gold { background: rgba(227, 165, 27, .15); color: #b9830c; }
.np2-note { font-size: 10.5px; color: var(--muted); margin: 4px 0 0; display: flex; align-items: center; gap: 6px; }
.np2-note i { width: 5px; height: 5px; border-radius: 50%; background: var(--gold); display: inline-block; }
.np2-empty { display: grid; place-items: center; min-height: 160px; color: var(--muted); font-size: 12px; background: var(--soft); border-radius: 14px; }
.np2-muted { color: var(--muted); }

/* 指标卡 */
.np2-kpis { position: relative; z-index: 1; display: grid; grid-template-columns: repeat(4, 1fr); gap: 18px; margin-bottom: 18px; }
.np2-kpi { min-height: 132px; overflow: hidden; }
.np2-kpi::before { content: ""; position: absolute; right: -52px; top: -58px; width: 150px; height: 150px; border-radius: 50%; border: 1px solid rgba(255, 255, 255, .18); }
.np2-kpi.gold { background: linear-gradient(150deg, #e9b52c, #dfa012); color: #2a2410; border-color: transparent; }
.np2-kpi.ink { background: linear-gradient(150deg, var(--ink), #35534f); color: #f0f6f4; border-color: transparent; }
.np2-kpi-label { font-size: 12px; opacity: .78; font-weight: 600; letter-spacing: .3px; }
.np2-kpi-value { font-size: 34px; font-weight: 750; letter-spacing: -1.2px; margin: 10px 0 4px; line-height: 1.05; }
.np2-kpi-hint { font-size: 11px; opacity: .72; }
.np2-kpi-trend { display: inline-flex; align-items: center; gap: 4px; font-size: 11px; font-weight: 700; margin-top: 8px; padding: 3px 8px; border-radius: 20px; background: rgba(255, 255, 255, .16); }
.np2-kpi-trend.muted { background: var(--soft); color: var(--muted); }
.np2-kpi-ico { position: absolute; right: 20px; bottom: 18px; width: 38px; height: 38px; border-radius: 12px; display: grid; place-items: center; background: rgba(255, 255, 255, .18); }
.np2-kpi-ico svg { width: 19px; height: 19px; }
.np2-num { font-variant-numeric: tabular-nums; font-feature-settings: "tnum"; }

/* 布局 */
.np2-grid { position: relative; z-index: 1; display: grid; grid-template-columns: minmax(0, 1.85fr) minmax(0, 1fr); gap: 18px; align-items: start; }
.np2-col { display: flex; flex-direction: column; gap: 18px; min-width: 0; }

/* 检测卡 */
.np2-actions { display: flex; gap: 6px; flex-wrap: wrap; justify-content: flex-end; }
.np2-detect { margin-top: 10px; }
.np2-progress-head { display: flex; align-items: center; justify-content: space-between; margin-bottom: 8px; font-size: 13px; }
.np2-detect-meta { display: flex; gap: 16px; flex-wrap: wrap; margin-top: 8px; font-size: 12px; }
.np2-warn { color: #b9830c; }
.np2-chips { margin-top: 12px; display: flex; flex-wrap: wrap; gap: 6px; }
.np2-chips :deep(.el-tag) { margin: 0; }

/* 表格皮肤 */
.np2-card :deep(.el-table) { font-size: 12.5px; }
.np2-card :deep(.el-table th.el-table__cell) { letter-spacing: .02em; }
.np2-card :deep(.el-table td.el-table__cell) { padding: 9px 0; }
.np2-score-total { font-weight: 700; font-size: 15px; font-variant-numeric: tabular-nums; }
.np2-row-main { font-weight: 600; line-height: 1.3; }
.np2-row-sub { font-size: 11px; color: var(--muted); margin-top: 1px; }

/* 骨架 / 错误 */
.np2-skeleton { position: relative; z-index: 1; }
.np2-sk-row { display: grid; grid-template-columns: repeat(4, 1fr); gap: 18px; margin-bottom: 18px; }
.np2-sk-grid { display: grid; grid-template-columns: minmax(0, 1.85fr) minmax(0, 1fr); gap: 18px; }
.np2-sk-col { display: flex; flex-direction: column; gap: 18px; }
.np2-sk { height: 200px; border-radius: 22px; background: linear-gradient(100deg, rgba(255,255,255,.6) 30%, rgba(255,255,255,.95) 50%, rgba(255,255,255,.6) 70%); background-size: 220% 100%; animation: np2Shimmer 1.5s ease-in-out infinite; border: 1px solid var(--line); }
.np2-sk.kpi { height: 132px; }
.np2-sk.tall { height: 280px; }
@keyframes np2Shimmer { from { background-position: 180% 0; } to { background-position: -40% 0; } }
.np2-error { text-align: center; padding: 40px 20px; }
.np2-error h2 { margin: 10px 0 6px; font-size: 17px; }
.np2-error p { color: var(--muted); font-size: 12.5px; margin: 0 0 16px; }
.np2-err-ico { width: 44px; height: 44px; margin: 0 auto; border-radius: 50%; display: grid; place-items: center; background: rgba(201, 106, 74, .13); color: #c96a4a; font-size: 22px; font-weight: 700; }

.np2-foot { position: relative; z-index: 1; margin-top: 18px; background: var(--card); border: 1px solid var(--line); border-radius: 18px; padding: 14px 20px; box-shadow: var(--shadow); display: flex; gap: 10px; align-items: center; flex-wrap: wrap; font-size: 11.5px; color: var(--muted); }
.np2-foot b { color: var(--text); }
.np2-tag { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 10.5px; background: var(--soft); border: 1px solid var(--line); border-radius: 7px; padding: 3px 7px; color: var(--text); }
.np2-foot-end { margin-left: auto; }

@media (max-width: 1240px) { .np2-kpis { grid-template-columns: repeat(2, 1fr); } }
@media (max-width: 1080px) { .np2-grid, .np2-sk-grid { grid-template-columns: 1fr; } .np2-foot-end { margin-left: 0; } }
@media (max-width: 768px) {
  .np2-page { padding: 4px 0; }
  .np2-kpis, .np2-sk-row { grid-template-columns: repeat(2, 1fr); gap: 12px; }
  .np2-card { padding: 16px; border-radius: 18px; }
  .np2-head h1 { font-size: 21px; }
  .np2-card-head { flex-direction: column; }
}
@media (prefers-reduced-motion: reduce) {
  .np2-rise, .np2-blob, .np2-live, .np2-sk { animation: none !important; }
  .np2-card, .np2-chip { transition: none !important; }
}
</style>
