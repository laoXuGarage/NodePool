<script setup>
// 纯视觉组件：数字滚动，不改变任何数据或接口。
import { onUnmounted, ref, watch } from 'vue'

const props = defineProps({
  value: { type: [Number, String], default: 0 },
  duration: { type: Number, default: 1100 }
})

const shown = ref('0')
let raf = 0

function run() {
  if (raf) cancelAnimationFrame(raf)
  const target = Number(props.value) || 0
  const reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches
  if (reduce) { shown.value = target.toLocaleString(); return }
  const t0 = performance.now()
  const step = (t) => {
    const k = Math.min(1, (t - t0) / props.duration)
    const eased = 1 - Math.pow(1 - k, 3)
    shown.value = Math.round(target * eased).toLocaleString()
    if (k < 1) raf = requestAnimationFrame(step)
  }
  raf = requestAnimationFrame(step)
}

watch(() => props.value, run, { immediate: true })
onUnmounted(() => { if (raf) cancelAnimationFrame(raf) })
</script>

<template>
  <span class="np2-num">{{ shown }}</span>
</template>
