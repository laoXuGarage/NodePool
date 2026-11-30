<script setup>
import { computed, onMounted, onUnmounted, ref } from 'vue'
import BrandLogo from './components/BrandLogo.vue'
import { useRoute, useRouter } from 'vue-router'
import { checkAuth, logout, state } from './api'
import { ElMessageBox } from 'element-plus'

const route = useRoute()
const router = useRouter()
const authed = computed(() => state.loggedIn)
const ready = ref(false)
const version = computed(() => state.version || '1.0.0')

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
  <div v-if="!ready" class="np-boot">正在载入…</div>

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
        <button v-for="m in menus" :key="m.path" type="button"
                class="nav-item" :class="{ active: route.path === m.path }"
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
            <span>{{ version }}</span>
          </span>
        </div>
        <button type="button" class="np-quit" @click="doLogout">退出登录</button>
      </div>
    </aside>

    <!-- 移动：顶部条 -->
    <header v-if="isMobile" class="mobile-topbar">
      <div class="mobile-brand">
        <BrandLogo :size="30" />
      </div>
      <div class="mobile-actions">
        <span class="np-ver"><span class="np-ver-text">{{ version }}</span></span>
      </div>
    </header>

    <main class="np-main">
      <router-view />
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
