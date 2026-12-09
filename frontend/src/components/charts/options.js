// 纯函数：把 /api/dashboard 现有字段翻译成 ECharts option。
// 不发起请求、不新增字段、不修改数据；所有图表消费的都是页面已经拿到的值。
// 渐变一律用对象配置，避免依赖 echarts/core 的 graphic 命名空间导出。

export const CHART_PALETTE = ['#e3a51b', '#2f4a47', '#6f9c94', '#c96a4a', '#7fa8c9']
const EXT_COLORS = ['#9aa8a5', '#b08a55', '#7d8fa8', '#a57b7b', '#8a9a78', '#6f7f8c', '#b0a06a', '#8e7f9c']

function escapeHtml(v) {
  return String(v ?? '')
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;').replace(/'/g, '&#39;')
}

function hexA(hex, a) {
  const h = hex.replace('#', '')
  const n = parseInt(h, 16)
  return `rgba(${(n >> 16) & 255},${(n >> 8) & 255},${n & 255},${a})`
}

function verticalGradient(hex, top, bottom) {
  return {
    type: 'linear', x: 0, y: 0, x2: 0, y2: 1,
    colorStops: [
      { offset: 0, color: hexA(hex, top) },
      { offset: 1, color: hexA(hex, bottom) }
    ]
  }
}

function theme(dark) {
  return dark
    ? {
        axis: '#8fa5a1', split: 'rgba(255,255,255,.08)', tip: '#2a4440', tipText: '#eaf2f0',
        legend: '#c3d2ce', border: '#1f3330', center: '#eaf2f0', sub: '#8fa5a1',
        track: 'rgba(255,255,255,.05)', pointer: 'rgba(227,165,27,.55)'
      }
    : {
        axis: '#8a9a9a', split: 'rgba(47,74,71,.09)', tip: '#2f4a47', tipText: '#ffffff',
        legend: '#5b6f6c', border: '#ffffff', center: '#223a38', sub: '#8a9a9a',
        track: 'rgba(47,74,71,.055)', pointer: 'rgba(227,165,27,.55)'
      }
}

function baseTooltip(c) {
  return {
    backgroundColor: c.tip,
    borderWidth: 0,
    padding: [10, 13],
    confine: true,
    extraCssText: 'border-radius:12px;box-shadow:0 14px 30px -12px rgba(0,0,0,.45);',
    textStyle: { color: c.tipText, fontSize: 12 }
  }
}

function animation(animate, duration = 1200) {
  return { animation: animate, animationDuration: animate ? duration : 0, animationEasing: 'cubicOut' }
}

function axisBase(c) {
  return {
    axisLine: { lineStyle: { color: c.split } },
    axisTick: { show: false },
    axisLabel: { color: c.axis, fontSize: 10.5 }
  }
}

function shortLabel(ts) {
  const s = String(ts ?? '')
  const [date, time] = s.split(' ')
  if (time) return time.slice(0, 5)
  return s.slice(5, 10) || date || '—'
}

function latestScore(id, points) {
  for (let i = points.length - 1; i >= 0; i -= 1) {
    const v = points[i]?.scores?.[id]
    if (v !== null && v !== undefined && !Number.isNaN(Number(v))) return Number(v)
  }
  return null
}

/* ---------------------------------------------------------------- 评分走势 */
export function buildScoreTrendOption({ trend, dark = false, animate = true } = {}) {
  const airports = Array.isArray(trend?.airports) ? trend.airports : []
  const points = Array.isArray(trend?.points) ? trend.points : []
  if (!airports.length || !points.length) return null
  const c = theme(dark)

  // 沿用原有「按最新评分排名分配颜色」的语义，但换成协调色阶；
  // 前 5 名默认显示，其余默认收起，可点图例展开（ECharts legend 原生能力）。
  const ranked = [...airports].sort((a, b) => {
    const av = latestScore(a.id, points)
    const bv = latestScore(b.id, points)
    if (av === null && bv === null) return a.id - b.id
    if (av === null) return 1
    if (bv === null) return -1
    return bv - av || a.id - b.id
  })
  const colorMap = new Map(ranked.map((a, i) => [
    a.id, i < CHART_PALETTE.length ? CHART_PALETTE[i] : EXT_COLORS[(i - CHART_PALETTE.length) % EXT_COLORS.length]
  ]))
  const topNames = new Set(ranked.slice(0, 5).map(a => a.name))
  const legendSelected = {}
  airports.forEach(a => { legendSelected[a.name] = topNames.has(a.name) })

  return {
    backgroundColor: 'transparent',
    ...animation(animate, 1300),
    grid: { left: 38, right: 14, top: 42, bottom: 28 },
    tooltip: {
      ...baseTooltip(c),
      trigger: 'axis',
      axisPointer: {
        type: 'cross',
        lineStyle: { color: c.pointer, width: 1, type: 'dashed' },
        crossStyle: { color: c.pointer, width: 1, type: 'dashed' },
        label: { backgroundColor: '#e3a51b', color: '#2a2410', fontSize: 10, fontWeight: 700 }
      },
      formatter: (params) => {
        const list = Array.isArray(params) ? params : [params]
        if (!list.length) return ''
        let html = `<div style="font-size:11px;opacity:.7;margin-bottom:7px;letter-spacing:.5px">${escapeHtml(list[0].axisValueLabel)}</div>`
        list.forEach((p) => {
          html += '<div style="display:flex;align-items:center;gap:8px;margin:4px 0;font-size:12px;white-space:nowrap">'
            + `<i style="width:8px;height:8px;border-radius:50%;background:${p.color};display:inline-block"></i>`
            + `<span style="flex:1">${escapeHtml(p.seriesName)}</span>`
            + `<b style="font-variant-numeric:tabular-nums;font-size:13px">${p.value == null ? '—' : escapeHtml(p.value)}</b></div>`
        })
        return html
      }
    },
    legend: {
      type: 'scroll', data: airports.map(a => a.name), selected: legendSelected,
      top: 2, right: 2, left: 60, itemWidth: 9, itemHeight: 9, itemGap: 12, icon: 'circle',
      textStyle: { color: c.legend, fontSize: 11 },
      pageIconColor: '#e3a51b', pageIconInactiveColor: c.axis,
      pageTextStyle: { color: c.axis, fontSize: 10 }
    },
    dataZoom: [{ type: 'inside', zoomOnMouseWheel: 'shift', moveOnMouseMove: true, moveOnMouseWheel: false }],
    xAxis: {
      type: 'category', data: points.map(p => shortLabel(p.ts)), boundaryGap: false,
      ...axisBase(c), axisLabel: { ...axisBase(c).axisLabel, margin: 12 }
    },
    yAxis: {
      type: 'value', min: 0, max: 100, interval: 20,
      ...axisBase(c), axisLine: { show: false },
      splitLine: { lineStyle: { color: c.split, type: 'dashed' } }
    },
    series: airports.map((a, i) => ({
      name: a.name,
      type: 'line',
      smooth: 0.42,
      showSymbol: false,
      symbol: 'circle',
      symbolSize: 9,
      connectNulls: false,
      lineStyle: { width: 2.6, color: colorMap.get(a.id), cap: 'round', join: 'round' },
      itemStyle: { color: colorMap.get(a.id), borderColor: c.border, borderWidth: 2 },
      emphasis: { focus: 'series', scale: 1.35 },
      areaStyle: { color: verticalGradient(colorMap.get(a.id), 0.24, 0) },
      data: points.map((p) => {
        const v = p?.scores?.[a.id]
        return v === null || v === undefined || Number.isNaN(Number(v)) ? null : Number(v)
      }),
      animationDelay: i * 130
    }))
  }
}
/* ---------------------------------------------------------------- 维度对比（性能 / 下载 / 稳定） */
const DIM_META = {
  performance: { label: '节点性能', weight: 70 },
  download: { label: '下载能力', weight: 10 },
  stability: { label: '长期稳定', weight: 20 }
}

function dimDetail(row, dimension) {
  const score = row?.score || {}
  const dim = (v) => (v == null ? '—' : v)
  if (dimension === 'performance') {
    const p = score.performance_detail
    if (!p) return '暂无检测数据'
    return `异常率 ${dim(p.anomaly)}% · ${dim(p.records)} 次检测 · ${dim(p.nodes)} 节点`
  }
  if (dimension === 'download') {
    const d = score.download_detail
    if (!d) return '无测速数据（机场排除测速或暂无结果）'
    const g = d.grades || {}
    return `优${g.excellent || 0} 良${g.good || 0} 差${g.poor || 0} 劣${g.danger || 0}`
      + ` · 失败${d.failed || 0} · 异常率 ${dim(d.anomaly)}%`
  }
  const s = score.stability_detail
  if (!s) return '暂无近7天检测数据'
  const miss = score.missing_buckets?.length ? ` · 缺时段 ${score.missing_buckets.join('/')}` : ''
  return `近7天异常率 ${dim(s.anomaly)}% · ${dim(s.nodes)} 节点 · ${dim(s.days)} 天${miss}`
}

export function buildDimensionCompareOption({ airports = [], dimension = 'performance', dark = false, animate = true } = {}) {
  const meta = DIM_META[dimension]
  if (!meta) return null
  const rows = (Array.isArray(airports) ? airports : [])
    .filter(a => a?.score)
    .sort((a, b) => {
      const av = a.score?.dimensions?.[dimension]
      const bv = b.score?.dimensions?.[dimension]
      if (av == null && bv == null) return 0
      if (av == null) return 1
      if (bv == null) return -1
      return bv - av
    })
  if (!rows.length) return null
  const c = theme(dark)
  const tierColor = (v) => (v >= 80 ? '#2f9c6a' : v >= 60 ? '#e3a51b' : '#c96a4a')
  return {
    backgroundColor: 'transparent',
    ...animation(animate, 1100),
    grid: { left: 36, right: 14, top: 26, bottom: 30 },
    tooltip: {
      ...baseTooltip(c), trigger: 'axis',
      axisPointer: { type: 'shadow', shadowStyle: { color: c.track } },
      formatter: (params) => {
        const list = Array.isArray(params) ? params : [params]
        const row = rows.find(a => a.name === list[0]?.name)
        const v = row?.score?.dimensions?.[dimension]
        return `<b>${escapeHtml(list[0]?.name)}</b><br/>`
          + `${escapeHtml(meta.label)}得分 <b>${v == null ? '无数据' : escapeHtml(v)}</b>`
          + `<span style="opacity:.65"> · 权重 ${meta.weight}%</span><br/>`
          + `<span style="opacity:.8">${escapeHtml(dimDetail(row, dimension))}</span>`
      }
    },
    xAxis: {
      type: 'category', data: rows.map(a => a.name),
      ...axisBase(c), axisLabel: { ...axisBase(c).axisLabel, margin: 11, interval: 0, hideOverlap: true }
    },
    yAxis: {
      type: 'value', min: 0, max: 100, interval: 20,
      ...axisBase(c), axisLine: { show: false },
      splitLine: { lineStyle: { color: c.split, type: 'dashed' } }
    },
    series: [{
      name: meta.label, type: 'bar', barMaxWidth: 26,
      data: rows.map(a => {
        const v = a.score?.dimensions?.[dimension]
        return v == null
          ? { value: null }
          : { value: v, itemStyle: { color: verticalGradient(tierColor(v), 1, 0.72) } }
      }),
      showBackground: true, backgroundStyle: { color: c.track, borderRadius: [7, 7, 7, 7] },
      itemStyle: { borderRadius: [7, 7, 7, 7] },
      label: {
        show: true, position: 'top', fontSize: 10.5, fontWeight: 700,
        color: c.legend, formatter: (p) => (p.value == null ? '—' : String(p.value))
      },
      animationDelay: (i) => i * 90
    }]
  }
}
