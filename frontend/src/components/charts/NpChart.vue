<script setup>
// ECharts 实例生命周期封装：统一 init / setOption / resize / dispose。
// 对外只暴露 option 与 replayKey，页面不需要接触 echarts 全局对象。
import { onMounted, onUnmounted, ref, watch } from 'vue'
import echarts from './echarts-setup'

const props = defineProps({
  option: { type: Object, default: null },
  height: { type: String, default: '260px' },
  ariaLabel: { type: String, default: '数据图表' },
  replayKey: { type: Number, default: 0 },
  themeKey: { type: Number, default: 0 }
})

const el = ref(null)
let chart = null
let ro = null
// 8s 轮询会带新的 legend.selected 默认值，需保留用户手动点图例做的筛选。
let legendSelected = null

function ensureChart() {
  if (chart || !el.value || !props.option) return chart
  chart = echarts.init(el.value, null, { renderer: 'canvas' })
  chart.on('legendselectchanged', (params) => { legendSelected = params.selected })
  ro = new ResizeObserver(() => { if (chart) chart.resize() })
  ro.observe(el.value)
  return chart
}

function applyOption(opt, notMerge) {
  if (!opt) return
  let next = opt
  if (legendSelected && opt.legend && opt.legend.selected) {
    next = {
      ...opt,
      legend: { ...opt.legend, selected: { ...opt.legend.selected, ...legendSelected } }
    }
  }
  chart.setOption(next, notMerge)
}

onMounted(() => {
  if (!props.option) return
  ensureChart()
  if (chart) applyOption(props.option, true)
})

// 8s 轮询会产出新 option，用 merge 模式平滑过渡，不重放入场动画。
watch(() => props.option, (opt) => {
  if (!opt) return
  ensureChart()
  if (chart) applyOption(opt, false)
})

// 点击「重播动效」时用 notMerge 重绘，重新触发描边 / 生长动画。
watch(() => props.replayKey, () => {
  if (chart && props.option) applyOption(props.option, true)
})

// 主题切换：option 里的坐标轴 / 图例 / tooltip 配色整体变化，用 notMerge 保证全部生效。
watch(() => props.themeKey, () => {
  if (chart && props.option) applyOption(props.option, true)
})

onUnmounted(() => {
  if (ro) { ro.disconnect(); ro = null }
  if (chart) { chart.dispose(); chart = null }
})
</script>

<template>
  <div ref="el" class="np-chart" :style="{ height }" role="img" :aria-label="ariaLabel" />
</template>

<style scoped>
.np-chart { width: 100%; min-width: 0; }
</style>
