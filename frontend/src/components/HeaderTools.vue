<script setup>
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import { logout, state } from '../api'
import { ElMessageBox } from 'element-plus'

defineProps({ compact: { type: Boolean, default: false } })

const router = useRouter()
const version = computed(() => state.version || '1.0.0')

async function doLogout() {
  try {
    await ElMessageBox.confirm('确定退出登录吗？', '提示', { type: 'warning' })
    await logout()
    router.replace('/login')
  } catch { /* 取消 */ }
}
</script>

<template>
  <div class="np-header-tools" :class="{ 'is-compact': compact }">
    <span class="np-ver">
      <span class="np-ver-text">v{{ version }}</span>
    </span>
    <button class="np-quit" @click="doLogout">退出</button>
  </div>
</template>
