<script setup>
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { api, prettyBytes, formatTs, logLevelLabel, logSourceLabel } from '../api'

const form = ref({})
const system = ref({})
const loading = ref(false)
const saving = ref(false)
const password = ref({ old_password: '', new_password: '' })
const file = ref(null)
const uploading = ref(false)
const backupBusy = ref(false)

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
let logTimer = null

async function loadLogs() {
  try {
    logList.value = await api.get('/api/logs?limit=100')
  } catch { /* 日志面板独立容错，不影响设置页 */ }
}

async function load() {
  loading.value = true
  try {
    const res = await api.get('/api/settings')
    form.value = res.settings
    system.value = res.system
  } catch (e) { ElMessage.error(e.message) }
  finally { loading.value = false }
}

async function save() {
  saving.value = true
  try {
    await api.patch('/api/settings', {
      global_concurrency: Number(form.value.global_concurrency),
      group_concurrency: Number(form.value.group_concurrency),
      ip_concurrency: Number(form.value.ip_concurrency),
      subnet_concurrency: Number(form.value.subnet_concurrency),
      request_interval_min_ms: Number(form.value.request_interval_min_ms),
      request_interval_max_ms: Number(form.value.request_interval_max_ms),
      test_timeout: Number(form.value.test_timeout),
      test_interval_minutes: Number(form.value.test_interval_minutes),
      test_on_start: !!Number(form.value.test_on_start),
      history_days: Number(form.value.history_days),
      dispersion_mask: Number(form.value.dispersion_mask),
      detect_attempts: Number(form.value.detect_attempts),
      detect_pass_min: Number(form.value.detect_pass_min),
    })
    ElMessage.success('设置已保存')
    await load()
  } catch (e) { ElMessage.error(e.message) }
  finally { saving.value = false }
}

async function changePassword() {
  if (!password.value.new_password || password.value.new_password.length < 6) {
    return ElMessage.warning('新密码至少 6 位')
  }
  try {
    await api.post('/api/auth/password', password.value)
    ElMessage.success('密码已修改')
    password.value = { old_password: '', new_password: '' }
  } catch (e) { ElMessage.error(e.message) }
}

async function backup() {
  backupBusy.value = true
  try {
    const res = await api.post('/api/system/backup', {})
    ElMessage.success(`备份完成：${res.file}（${prettyBytes(res.size)}）`)
  } catch (e) { ElMessage.error(e.message) }
  finally { backupBusy.value = false }
}

async function restore() {
  if (!file.value) return ElMessage.warning('请选择备份文件')
  uploading.value = true
  try {
    const res = await api.upload('/api/system/restore', file.value)
    ElMessage.success(`恢复完成，旧库已保存为 ${res.safety_copy}`)
    await load()
  } catch (e) { ElMessage.error(e.message) }
  finally { uploading.value = false }
}

function onFile(e) { file.value = e.target.files[0] || null }

function downloadBackup() { window.open('/api/system/backup/download', '_blank') }

onMounted(() => {
  load()
  loadLogs()
  logTimer = setInterval(loadLogs, 8000)
})
onUnmounted(() => { if (logTimer) clearInterval(logTimer) })
</script>

<template>
  <div class="np-page np-settings-page" v-loading="loading">
    <h2 class="np-page-title">系统设置</h2>
    <div class="np-page-desc">检测只判断当前节点池中的节点；一轮检测完成后自动按延迟门槛与标签筛选生成订阅，单点补测达标后也会并入订阅。</div>

    <el-row :gutter="16">
      <el-col :md="24" :xs="24">
        <div class="np-card" style="padding:20px">
          <div class="np-section-title">
            业务检测
            <div class="np-flex" />
            <el-button type="primary" size="small" :loading="saving" @click="save">保存设置</el-button>
          </div>
          <el-form label-width="150px" size="default">
            <el-row :gutter="12">
              <el-col :md="8" :xs="24">
                <el-form-item label="每轮尝试次数">
                  <el-input-number v-model="form.detect_attempts" :min="1" :max="10" style="width:100%" />
                </el-form-item>
              </el-col>
              <el-col :md="8" :xs="24">
                <el-form-item label="通过所需成功次数">
                  <el-input-number v-model="form.detect_pass_min" :min="1" :max="10" style="width:100%" />
                </el-form-item>
              </el-col>
              <el-col :md="8" :xs="24">
                <el-form-item label="全局并发"><el-input-number v-model="form.global_concurrency" :min="1" :max="300" style="width:100%" /></el-form-item>
              </el-col>
              <el-col :md="8" :xs="24">
                <el-form-item label="单节点业务并发"><el-input-number v-model="form.group_concurrency" :min="1" :max="100" style="width:100%" /></el-form-item>
              </el-col>
              <el-col :md="8" :xs="24">
                <el-form-item label="同 IP 并发"><el-input-number v-model="form.ip_concurrency" :min="1" :max="10" style="width:100%" /></el-form-item>
              </el-col>
              <el-col :md="8" :xs="24">
                <el-form-item label="同网段并发"><el-input-number v-model="form.subnet_concurrency" :min="1" :max="20" style="width:100%" /></el-form-item>
              </el-col>
              <el-col :md="8" :xs="24">
                <el-form-item label="随机间隔最小 (ms)"><el-input-number v-model="form.request_interval_min_ms" :min="0" :max="10000" style="width:100%" /></el-form-item>
              </el-col>
              <el-col :md="8" :xs="24">
                <el-form-item label="随机间隔最大 (ms)"><el-input-number v-model="form.request_interval_max_ms" :min="0" :max="10000" style="width:100%" /></el-form-item>
              </el-col>
              <el-col :md="8" :xs="24">
                <el-form-item label="检测超时 (秒)"><el-input-number v-model="form.test_timeout" :min="1" :max="60" style="width:100%" /></el-form-item>
              </el-col>
              <el-col :md="8" :xs="24">
                <el-form-item label="检测间隔 (分钟)"><el-input-number v-model="form.test_interval_minutes" :min="1" :max="1440" style="width:100%" /></el-form-item>
              </el-col>
              <el-col :md="8" :xs="24">
                <el-form-item label="历史保留 (天)"><el-input-number v-model="form.history_days" :min="7" :max="365" style="width:100%" /></el-form-item>
              </el-col>
              <el-col :md="8" :xs="24">
                <el-form-item label="相似节点分散粒度">
                  <el-select v-model="form.dispersion_mask" style="width:100%">
                    <el-option label="相同 IP（/32）" :value="32" />
                    <el-option label="相同 /24（默认）" :value="24" />
                    <el-option label="相同 /16" :value="16" />
                    <el-option label="相同 /8" :value="8" />
                  </el-select>
                </el-form-item>
              </el-col>
              <el-col :md="24" :xs="24">
                <el-form-item label="重启后立即检测">
                  <el-switch v-model="form.test_on_start" active-value="1" inactive-value="0" />
                  <span class="np-muted" style="margin-left:10px">
                    开启：重启后约 40 秒自动跑一次完整检测；关闭：等一个检测间隔到点再自动检测，期间仍可手动运行。
                  </span>
                </el-form-item>
              </el-col>
            </el-row>
          </el-form>
        </div>
      </el-col>
    </el-row>

    <el-row :gutter="16" style="margin-top:16px">
      <el-col :md="10" :xs="24">
        <div class="np-card" style="padding:20px">
          <div class="np-section-title">运行信息</div>
          <el-descriptions :column="1" size="small" border>
            <el-descriptions-item label="版本">{{ system.version }}</el-descriptions-item>
            <el-descriptions-item label="检测引擎">{{ system.engine }}</el-descriptions-item>
            <el-descriptions-item label="调度器">{{ system.scheduler ? '运行中' : '已停止' }}</el-descriptions-item>
            <el-descriptions-item label="拉取 UA">
              <span class="np-mono">{{ system.fetch_ua }}</span>
            </el-descriptions-item>
            <el-descriptions-item label="数据目录"><span class="np-mono">{{ system.data_dir }}</span></el-descriptions-item>
            <el-descriptions-item label="数据库大小">{{ prettyBytes(system.db_size) }}</el-descriptions-item>
            <el-descriptions-item label="服务器时间">{{ system.time }}</el-descriptions-item>
          </el-descriptions>
          <div v-if="system.engine_error" class="np-muted" style="margin-top:10px">
            引擎降级原因：{{ system.engine_error }}
          </div>
        </div>
      </el-col>
      <el-col :md="7" :xs="24">
        <div class="np-card" style="padding:20px">
          <div class="np-section-title">备份与恢复</div>
          <div style="display:flex;gap:10px;flex-wrap:wrap">
            <el-button :loading="backupBusy" @click="backup">创建备份</el-button>
            <el-button @click="downloadBackup">下载数据库</el-button>
          </div>
          <el-divider />
          <div class="np-muted" style="margin-bottom:10px">
            恢复会校验 SQLite 结构，覆盖前自动保存一份旧库到 backup 目录。
          </div>
          <label class="np-file">
            <input type="file" accept=".db,.sqlite,.sqlite3" @change="onFile" />
            <span>{{ file?.name || '选择备份文件' }}</span>
          </label>
          <div style="margin-top:auto;padding-top:16px">
            <el-button type="warning" :loading="uploading" @click="restore">上传并恢复</el-button>
          </div>
        </div>
      </el-col>
      <el-col :md="7" :xs="24">
        <div class="np-card" style="padding:20px">
          <div class="np-section-title">修改管理密码</div>
          <el-form label-width="90px">
            <el-form-item label="当前密码"><el-input v-model="password.old_password" type="password" show-password /></el-form-item>
            <el-form-item label="新密码"><el-input v-model="password.new_password" type="password" show-password /></el-form-item>
          </el-form>
          <div style="margin-top:auto;padding-top:16px">
            <el-button type="primary" @click="changePassword">更新密码</el-button>
          </div>
        </div>
      </el-col>
    </el-row>

    <el-row :gutter="16" style="margin-top:16px">
      <el-col :md="24" :xs="24">
        <div class="np-card" style="padding:20px">
          <div class="np-section-title">
            系统日志
            <div class="np-flex" />
            <el-radio-group v-model="logLevelFilter" size="small">
              <el-radio-button v-for="o in LOG_LEVEL_OPTIONS" :key="o.value" :value="o.value">{{ o.label }}</el-radio-button>
            </el-radio-group>
          </div>
          <el-table v-if="filteredLogs.length" :data="filteredLogs" size="small" max-height="560">
            <el-table-column label="时间" width="170">
              <template #default="{ row }">{{ formatTs(row.ts) }}</template>
            </el-table-column>
            <el-table-column label="级别" width="90">
              <template #default="{ row }">
                <el-tag :type="row.level === 'ERROR' ? 'danger' : (row.level === 'WARN' ? 'warning' : 'info')" size="small">
                  {{ logLevelLabel(row.level) }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column label="来源" width="120">
              <template #default="{ row }">{{ logSourceLabel(row.source) }}</template>
            </el-table-column>
            <el-table-column prop="message" label="信息" show-overflow-tooltip />
          </el-table>
          <div v-else class="np-muted" style="padding:16px 0;text-align:center">暂无匹配的日志</div>
        </div>
      </el-col>
    </el-row>
  </div>
</template>

<style scoped>
:deep(.el-input-number) {
  width: 160px !important;
}
</style>
