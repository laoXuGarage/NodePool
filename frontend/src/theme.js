// 全站主题状态：浅色 / 深色 / 跟随系统。
// 只写 document 根节点属性与 localStorage，不涉及任何接口与业务状态。
import { ref } from 'vue'

const KEY = 'nodepool.theme'
const mq = window.matchMedia('(prefers-color-scheme: dark)')

const saved = localStorage.getItem(KEY)
export const themeMode = ref(saved === 'dark' || saved === 'light' ? saved : 'system')
export const isDark = ref(saved === 'dark' || (saved !== 'light' && mq.matches))

function apply() {
  const root = document.documentElement
  root.setAttribute('data-theme', isDark.value ? 'dark' : 'light')
  root.style.colorScheme = isDark.value ? 'dark' : 'light'
  window.dispatchEvent(new CustomEvent('np-theme-change', { detail: { dark: isDark.value } }))
}

export function setTheme(mode) {
  themeMode.value = mode
  if (mode === 'system') localStorage.removeItem(KEY)
  else localStorage.setItem(KEY, mode)
  isDark.value = mode === 'dark' || (mode === 'system' && mq.matches)
  apply()
}

export function toggleTheme() {
  setTheme(isDark.value ? 'light' : 'dark')
}

if (mq.addEventListener) {
  mq.addEventListener('change', (e) => {
    if (themeMode.value === 'system') { isDark.value = e.matches; apply() }
  })
}

// 模块被 import 时立即生效，避免首屏闪白。
apply()
