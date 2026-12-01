<script setup>
import { computed, onMounted, onUnmounted, ref } from 'vue'
import BrandLogo from './components/BrandLogo.vue'
import GithubIcon from './components/GithubIcon.vue'
import { useRoute, useRouter } from 'vue-router'
import { api, checkAuth, logout, state } from './api'
import { ElMessage, ElMessageBox } from 'element-plus'
import { isDark, toggleTheme } from './theme'

const route = useRoute()
const router = useRouter()
const authed = computed(() => state.loggedIn)
const ready = ref(false)
const version = computed(() => state.version || '1.0.0')

const REPO_URL = 'https://github.com/laoXuGarage/NodePool'
const checking = ref(false)

const isLogin = computed(() => route.name === 'login')
const isMobile = ref(false)
let mq = null
function syncMobile(e) {
  isMobile.value = e.matches
}

const menus = [
  { path: '/dashboard', label: '仪表盘', short: '概览', icon: 'Odometer' },
  { path: '/airports', label: '机场管理', short: '机场', icon: 'OfficeBuilding' },
  { path: '/nodes', label: '缓存池', short: '缓存', icon: 'Connection' },
  { path: '/groups', label: '节点标签', short: '标签', icon: 'Aim' },
  { path: '/subscription', label: '订阅输出', short: '订阅', icon: 'Link' },
  { path: '/settings', label: '系统设置', short: '设置', icon: 'Setting' }
]

const pageTitle = computed(() => menus.find(m => m.path === route.path)?.label || '控制台')

const COLLAPSE_KEY = 'nodepool.sidebar'
const collapsed = ref(localStorage.getItem(COLLAPSE_KEY) === 'collapsed')
function toggleCollapse() {
  collapsed.value = !collapsed.value
  localStorage.setItem(COLLAPSE_KEY, collapsed.value ? 'collapsed' : 'expanded')
}

async function refresh() {
  if (isLogin.value) { ready.value = true; return }
  await checkAuth()
  ready.value = true
  if (!state.loggedIn) router.replace('/login')
}

async function doLogout() {
  await ElMessageBox.confirm('确定退出登录吗？', '提示', { type: 'warning' })
  await logout()
  router.replace('/login')
}

async function checkUpdate() {
  if (checking.value) return
  checking.value = true
  try {
    const res = await api.get('/api/system/update-check')
    if (res.error) {
      ElMessage.warning(res.error)
      return
    }
    if (res.has_update) {
      ElMessageBox.confirm(
        `发现新版本 ${res.latest}（当前 ${res.current}）。是否前往 Release 页面查看？`,
        '发现更新',
        { confirmButtonText: '前往查看', cancelButtonText: '关闭', type: 'info' }
      ).then(() => window.open(res.release_url, '_blank')).catch(() => {})
    } else {
      ElMessage.success(`当前已是最新版本 ${res.current}`)
    }
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    checking.value = false
  }
}

onMounted(async () => {
  mq = window.matchMedia('(max-width: 900px)')
  isMobile.value = mq.matches
  mq.addEventListener('change', syncMobile)
  await refresh()
})

onUnmounted(() => { if (mq) mq.removeEventListener('change', syncMobile) })

router.afterEach((to) => {
  if (to.name !== 'login' && ready.value && !state.loggedIn) router.replace('/login')
})

function onMenu(path) {
  router.push(path)
}
</script>

<template>
  <div v-if="!ready" class="np-boot">
    <span class="np-boot-mark" aria-hidden="true" />
    正在载入…
  </div>

  <router-view v-else-if="isLogin" />

  <div v-else-if="authed" class="np-shell">
    <!-- 桌面：可折叠左侧导航 -->
    <aside v-if="!isMobile" class="np-sidebar" :class="{ 'is-collapsed': collapsed }" aria-label="主导航">
      <div class="sidebar-head">
        <div class="brand">
          <BrandLogo :size="34" />
          <div class="brand-copy">
            <span>NODE POOL</span>
          </div>
        </div>
        <button type="button" class="collapse-button" aria-label="折叠侧边栏"
                :title="collapsed ? '展开侧边栏' : '收起侧边栏'" @click="toggleCollapse">
          <el-icon><component :is="collapsed ? 'ArrowRight' : 'ArrowLeft'" /></el-icon>
        </button>
      </div>

      <nav class="sidebar-nav" aria-label="主导航">
        <div v-if="!collapsed" class="np-nav-caption">WORKSPACE</div>
        <button v-for="(m, i) in menus" :key="m.path" type="button"
                class="nav-item" :class="{ active: route.path === m.path }"
                :style="{ '--np-nav-i': i }"
                :title="collapsed ? m.label : undefined" @click="onMenu(m.path)">
          <el-icon><component :is="m.icon" /></el-icon>
          <span>{{ m.label }}</span>
        </button>
      </nav>

      <div class="sidebar-foot">
        <div class="account-row">
          <span class="avatar" aria-hidden="true">N</span>
          <span class="account-copy">
            <strong>管理员</strong>
            <span class="np-version-line">
              <span>{{ version }}</span>
              <a class="np-github" :href="REPO_URL" target="_blank" rel="noopener"
                 title="GitHub 仓库" aria-label="GitHub 仓库">
                <GithubIcon :size="15" />
              </a>
            </span>
          </span>
        </div>
        <div class="foot-actions">
          <button type="button" class="np-check-update" :disabled="checking" @click="checkUpdate">
            <el-icon><RefreshRight /></el-icon><span>检查更新</span>
          </button>
          <button type="button" class="np-quit" @click="doLogout">退出登录</button>
        </div>
      </div>
    </aside>

    <!-- 移动：顶部条 -->
    <header v-if="isMobile" class="mobile-topbar">
      <div class="mobile-brand">
        <BrandLogo :size="30" />
        <span>NODE POOL</span>
      </div>
      <div class="mobile-actions">
        <span class="np-ver"><span class="np-ver-text">{{ version }}</span></span>
        <a class="np-github" :href="REPO_URL" target="_blank" rel="noopener"
           title="GitHub 仓库" aria-label="GitHub 仓库">
          <GithubIcon :size="16" />
        </a>
        <button type="button" class="np-icon-btn" :title="isDark ? '切换浅色' : '切换深色'"
                :aria-label="isDark ? '切换浅色主题' : '切换深色主题'" @click="toggleTheme">
          <el-icon><component :is="isDark ? 'Sunny' : 'Moon'" /></el-icon>
        </button>
        <button type="button" class="np-check-update icon-only" :disabled="checking"
                title="检查更新" aria-label="检查更新" @click="checkUpdate">
          <el-icon><RefreshRight /></el-icon>
        </button>
        <button type="button" class="np-icon-btn" title="退出登录" aria-label="退出登录" @click="doLogout">
          <el-icon><SwitchButton /></el-icon>
        </button>
      </div>
    </header>

    <main class="np-main">
      <!-- 桌面：顶部玻璃栏 -->
      <div v-if="!isMobile" class="np-topbar">
        <div class="np-crumb">
          <span class="np-crumb-root">NODE POOL</span>
          <span class="np-crumb-sep">/</span>
          <span class="np-crumb-current">{{ pageTitle }}</span>
        </div>
        <div class="np-topbar-spacer" />
        <div class="np-top-actions">
          <span class="np-status-pill"><i class="np-status-dot" />服务运行中</span>
          <button type="button" class="np-icon-btn is-wide"
                  :title="isDark ? '切换浅色主题' : '切换深色主题'"
                  :aria-label="isDark ? '切换浅色主题' : '切换深色主题'"
                  @click="toggleTheme">
            <el-icon><component :is="isDark ? 'Sunny' : 'Moon'" /></el-icon>
            <span>{{ isDark ? '浅色' : '深色' }}</span>
          </button>
          <a class="np-icon-btn" :href="REPO_URL" target="_blank" rel="noopener"
             title="GitHub 仓库" aria-label="GitHub 仓库">
            <GithubIcon :size="16" />
          </a>
          <span class="np-ver"><span class="np-ver-text">v{{ version }}</span></span>
        </div>
      </div>

      <router-view v-slot="{ Component }">
        <transition name="np-fade" mode="out-in">
          <component :is="Component" :key="route.path" />
        </transition>
      </router-view>
    </main>

    <!-- 移动：底部胶囊导航 -->
    <nav v-if="isMobile" class="mobile-nav" aria-label="主导航">
      <button v-for="m in menus" :key="m.path" type="button"
              class="mobile-nav-item" :class="{ active: route.path === m.path }"
              @click="onMenu(m.path)">
        <el-icon><component :is="m.icon" /></el-icon>
        <span>{{ m.short }}</span>
      </button>
    </nav>
  </div>

  <div v-else class="np-boot">
    需要登录 · <el-button link type="primary" @click="router.replace('/login')">前往登录</el-button>
  </div>
</template>
