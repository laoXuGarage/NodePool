<script setup>
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { api, formatTs, logLevelLabel, logSourceLabel } from '../api'

const data = ref(null)
const loading = ref(false)
const isMobile = ref(false)
let mq = null
let timer = null
function syncMobile(e) { isMobile.value = e.matches }

const runtime = computed(() => (data.value?.runtime) || {})
const progress = computed(() => runtime.value.progress || 0)
const running = computed(() => !!runtime.value.running)

const SUGGESTION_META = {
  renew: { label: '建议续订', type: 'success' },
  watch: { label: '观察', type: 'warning' },
  drop: { label: '不建议', type: 'danger' }
}
const SPEED_STATUS_META = {
  normal: '正常测速', excluded: '人工排除', pending: '待测速',
  source_failed: '源异常', error: '测速异常', stale: '已过期'
}
function totalColor(total) {
  if (total == null) return '#64748b'
  if (total >= 80) return '#10B981'
  if (total >= 60) return '#E9C46A'
  return '#EF4444'
}
function dimText(v) { return v == null ? '—' : v }

async function load(silent = false) {
  if (!silent) loading.value = true
  try {
    data.value = await api.get('/api/dashboard')
  } catch (e) { if (!silent) ElMessage.error(e.message) }
  finally { loading.value = false }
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

function trendPoints() {
  return (data.value?.share_history || []).slice(-12)
}

onMounted(() => {
  mq = window.matchMedia('(max-width: 768px)')
  isMobile.value = mq.matches
  mq.addEventListener('change', syncMobile)
  load()
  timer = setInterval(() => load(true), 8000)
})
onUnmounted(() => {
  if (mq) mq.removeEventListener('change', syncMobile)
  if (timer) clearInterval(timer)
})
</script>

<template>
  <div class="np-page" v-loading="loading">
    <h2 class="np-page-title">仪表盘</h2>

    <div class="np-stat-row">
      <div class="np-card np-stat">
        <div class="np-stat-label">节点总数</div>
        <div class="np-stat-value">{{ data?.nodes_total ?? 0 }}</div>
      </div>
      <div class="np-card np-stat">
        <div class="np-stat-label">有业务标签</div>
        <div class="np-stat-value">{{ data?.nodes_available ?? 0 }}</div>
      </div>
      <div class="np-card np-stat">
        <div class="np-stat-label">已入选订阅</div>
        <div class="np-stat-value" style="color:#10B981">{{ data?.nodes_qualified ?? 0 }}</div>
      </div>
      <div class="np-card np-stat">
        <div class="np-stat-label">未通过</div>
        <div class="np-stat-value" style="color:#EF4444">{{ data?.nodes_unavailable ?? 0 }}</div>
      </div>
    </div>

    <el-row :gutter="16">
      <el-col :md="14" :xs="24">
        <div class="np-card" style="padding:20px">
          <div class="np-section-title">
            节点检测
            <span class="np-muted" style="font-weight:400">只判断当前节点池，不触发拉取或发布</span>
            <div class="np-flex" />
            <template v-if="!running">
              <el-button type="primary" size="small" @click="startDetect">开始检测</el-button>
            </template>
            <template v-else>
              <el-button v-if="runtime.paused" size="small" @click="resume">继续</el-button>
              <el-button v-else size="small" @click="pause">暂停</el-button>
              <el-button size="small" type="danger" plain @click="stop">停止</el-button>
            </template>
          </div>

          <div class="np-detect-row">
            <el-progress :percentage="progress" :stroke-width="14" />
            <div class="np-muted" style="margin-top:6px">
              阶段：{{ runtime.phase || '空闲' }} · 进度 {{ runtime.done || 0 }}/{{ runtime.total || 0 }}
              <span v-if="runtime.deferred"> · 等待 {{ runtime.deferred_reason || '下载测速完成' }}</span>
            </div>
            <div class="np-muted">最近完成：{{ formatTs(runtime.last_cycle_at) }}</div>
          </div>

          <div v-if="data?.groups?.length" class="np-group-chips">
            <el-tag v-for="g in data.groups" :key="g.id" effect="plain" style="margin:2px 6px 2px 0">
              {{ g.ident }} · 通过 {{ g.passed }}
            </el-tag>
          </div>
        </div>

        <div class="np-card" style="padding:20px;margin-top:16px">
          <div class="np-section-title">
            机场评分
            <span class="np-muted" style="font-weight:400">业务可用 30% · 下发合格 40% · 下载能力 10% · 长期稳定 20%</span>
            <div class="np-flex" />
            <el-button size="small" plain @click="rebuild">按当前结果重新生成订阅</el-button>
          </div>
          <el-table :data="data?.airports || []" size="small">
            <el-table-column prop="name" label="机场" min-width="140" show-overflow-tooltip />
            <el-table-column label="总分" width="92" align="center">
              <template #default="{ row }">
                <span class="np-score-total" :style="{ color: totalColor(row.score?.total) }">
                  {{ row.score?.total == null ? '—' : row.score.total }}
                </span>
              </template>
            </el-table-column>
            <el-table-column label="业务可用" width="84" align="center">
              <template #default="{ row }">{{ dimText(row.score?.dimensions?.availability) }}</template>
            </el-table-column>
            <el-table-column label="下发合格" width="84" align="center">
              <template #default="{ row }">{{ dimText(row.score?.dimensions?.qualified) }}</template>
            </el-table-column>
            <el-table-column label="下载能力" width="84" align="center">
              <template #default="{ row }">{{ dimText(row.score?.dimensions?.download) }}</template>
            </el-table-column>
            <el-table-column label="长期稳定" width="84" align="center">
              <template #default="{ row }">{{ dimText(row.score?.dimensions?.stability) }}</template>
            </el-table-column>
            <el-table-column label="测速状态" width="96">
              <template #default="{ row }">
                <el-tag size="small" :type="row.speed_status === 'normal' ? 'success' : 'info'">
                  {{ SPEED_STATUS_META[row.speed_status] || row.speed_status || '—' }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column label="评价" width="80" align="center">
              <template #default="{ row }">
                <span class="np-muted">{{ row.score?.complete ? '完整' : '部分' }}</span>
              </template>
            </el-table-column>
            <el-table-column label="续订建议" width="100">
              <template #default="{ row }">
                <el-tag v-if="row.score?.suggestion" size="small"
                         :type="SUGGESTION_META[row.score.suggestion].type">
                  {{ SUGGESTION_META[row.score.suggestion].label }}
                </el-tag>
                <span v-else class="np-muted">—</span>
              </template>
            </el-table-column>
          </el-table>
        </div>

        <div class="np-card" style="padding:20px;margin-top:16px">
          <div class="np-section-title">近期趋势</div>
          <div v-if="trendPoints().length" class="np-trend">
            <div v-for="p in trendPoints()" :key="p.ts" class="np-trend-item" :title="`${p.ts} 节点 ${p.total_nodes} · 入选 ${p.total_published} · 有标签 ${p.total_available}`">
              <div class="np-trend-bar">
                <span class="np-trend-pub" :style="{ height: Math.min(100, (p.total_published / Math.max(1, p.total_nodes)) * 100) + '%' }" />
              </div>
              <div class="np-trend-label">{{ p.total_published }}</div>
            </div>
          </div>
          <div v-else class="np-empty">暂无历史快照</div>
        </div>
      </el-col>

      <el-col :md="10" :xs="24">
        <div class="np-card" style="padding:20px">
          <div class="np-section-title">最近日志</div>
          <el-table :data="data?.logs || []" size="small" max-height="420">
            <el-table-column label="时间" width="132">
              <template #default="{ row }">{{ formatTs(row.ts) }}</template>
            </el-table-column>
            <el-table-column label="级别" width="64">
              <template #default="{ row }">
                <el-tag :type="row.level === 'ERROR' ? 'danger' : (row.level === 'WARN' ? 'warning' : 'info')" size="small">
                  {{ logLevelLabel(row.level) }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column label="来源" width="86">
              <template #default="{ row }">{{ logSourceLabel(row.source) }}</template>
            </el-table-column>
            <el-table-column prop="message" label="信息" show-overflow-tooltip />
          </el-table>
        </div>
      </el-col>
    </el-row>
  </div>
</template>

<style scoped>
.np-score-total { font-weight: 700; font-size: 15px; font-variant-numeric: tabular-nums; }
.np-stat-row {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 16px;
  margin-bottom: 16px;
}
.np-stat { padding: 18px; }
.np-stat-label { font-size: 12px; color: #64748b; }
.np-stat-value { font-size: 26px; font-weight: 700; margin-top: 4px; }
.np-detect-row { margin: 10px 0; }
.np-group-chips { margin-top: 8px; }
.np-trend {
  display: flex;
  align-items: flex-end;
  gap: 10px;
  height: 120px;
  padding-top: 10px;
}
.np-trend-item { flex: 1; display: flex; flex-direction: column; align-items: center; gap: 4px; }
.np-trend-bar {
  width: 100%;
  max-width: 34px;
  height: 80px;
  display: flex;
  align-items: flex-end;
  background: #f1f5f9;
  border-radius: 6px;
  overflow: hidden;
}
.np-trend-pub { width: 100%; background: #10B981; }
.np-trend-label { font-size: 11px; color: #64748b; }
@media (max-width: 1100px) { .np-stat-row { grid-template-columns: repeat(2, 1fr); } }
</style>
