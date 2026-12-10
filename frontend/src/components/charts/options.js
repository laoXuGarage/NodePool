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

function trendLabel(ts) {
  // 走势是近7天历史快照，轴标签必须带日期，避免被误读成当日实时曲线。
  const s = String(ts ?? '')
  const [date, time] = s.split(' ')
  const md = (date || '').slice(5).replace('-', '/')
  if (time) return `${md} ${time.slice(0, 5)}`.trim()
  return md || '—'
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
      type: 'category', data: points.map(p => trendLabel(p.ts)), boundaryGap: false,
      ...axisBase(c), axisLabel: { ...axisBase(c).axisLabel, margin: 12, hideOverlap: true }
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
/* ---------------------------------------------------------------- 构成占比（性能 / 下载共用骨架）
   每机场一条 100% 横向堆叠条：直接展示得高分/低分的构成原因。 */
function mixOption({ rows, segments, dimKey, title, dark, animate, detailOf }) {
  const c = theme(dark)
  const scoreOf = (row) => row?.score?.dimensions?.[dimKey]
  const ranked = [...rows].sort((a, b) => {
    const av = scoreOf(a); const bv = scoreOf(b)
    if (av == null && bv == null) return 0
    if (av == null) return 1
    if (bv == null) return -1
    return bv - av
  })
  // 每行的分段百分比与原始次数
  const table = ranked.map(row => {
    const parts = segments.map(seg => seg.of(row))
    const total = parts.reduce((s, p) => s + p.count, 0)
    return { row, parts, total }
  })
  return {
    backgroundColor: 'transparent',
    ...animation(animate, 1100),
    grid: { left: 118, right: 20, top: 34, bottom: 26 },
    tooltip: {
      ...baseTooltip(c), trigger: 'axis',
      axisPointer: { type: 'shadow', shadowStyle: { color: c.track } },
      formatter: (params) => {
        const list = Array.isArray(params) ? params : [params]
        const entry = table.find(t => t.row.name === list[0]?.name)
        if (!entry) return ''
        const v = scoreOf(entry.row)
        let html = `<div style="font-size:11px;opacity:.7;margin-bottom:6px">${escapeHtml(entry.row.name)}`
          + ` · ${escapeHtml(title)}得分 <b>${v == null ? '无数据' : escapeHtml(v)}</b></div>`
        if (!entry.total) {
          return html + `<span style="opacity:.8">${escapeHtml(detailOf(entry.row) || '暂无数据')}</span>`
        }
        entry.parts.forEach((p, i) => {
          if (!p.count) return
          const pct = Math.round(p.count / entry.total * 1000) / 10
          html += '<div style="display:flex;align-items:center;gap:8px;margin:3px 0;font-size:12px">'
            + `<i style="width:8px;height:8px;border-radius:2px;background:${segments[i].color};display:inline-block"></i>`
            + `<span style="flex:1">${escapeHtml(segments[i].name)}</span>`
            + `<b>${pct}%</b><span style="opacity:.65">${p.count} 次</span></div>`
        })
        const extra = detailOf(entry.row)
        if (extra) html += `<div style="margin-top:5px;font-size:11px;opacity:.7">${escapeHtml(extra)}</div>`
        return html
      }
    },
    legend: {
      top: 2, right: 2, left: 60, type: 'scroll', itemWidth: 9, itemHeight: 9, itemGap: 10, icon: 'circle',
      textStyle: { color: c.legend, fontSize: 10.5 },
      pageIconColor: '#e3a51b', pageIconInactiveColor: c.axis,
      pageTextStyle: { color: c.axis, fontSize: 10 }
    },
    xAxis: {
      type: 'value', min: 0, max: 100, interval: 25,
      ...axisBase(c), axisLine: { show: false },
      axisLabel: { ...axisBase(c).axisLabel, formatter: '{value}%' },
      splitLine: { lineStyle: { color: c.split, type: 'dashed' } }
    },
    yAxis: {
      type: 'category', data: ranked.map(a => a.name), inverse: true,
      ...axisBase(c),
      axisLabel: {
        ...axisBase(c).axisLabel, width: 108, overflow: 'truncate',
        formatter: (name) => {
          const v = scoreOf(ranked.find(a => a.name === name))
          return v == null ? `${name} · —` : `${name} · ${v}分`
        }
      }
    },
    series: segments.map((seg, si) => ({
      name: seg.name, type: 'bar', stack: 'mix', barWidth: 13,
      data: table.map(t => (t.total
        ? Math.round(t.parts[si].count / t.total * 1000) / 10 : 0)),
      itemStyle: { color: seg.color, borderColor: c.border, borderWidth: 1 },
      emphasis: { focus: 'series' },
      animationDelay: (i) => si * 60 + i * 60
    }))
  }
}

/* ---------------------------------------------------------------- 性能对比：延迟分档 + 异常构成 */
export function buildPerformanceMixOption({ airports = [], dark = false, animate = true } = {}) {
  const rows = (Array.isArray(airports) ? airports : []).filter(a => a?.score)
  if (!rows.length) return null
  const tiersOf = (row) => row?.score?.performance_detail || {}
  const segments = [
    { name: '≤100ms', color: '#2f9c6a', of: r => ({ count: tiersOf(r).tiers?.le100 || 0 }) },
    { name: '100–250ms', color: '#6f9c94', of: r => ({ count: tiersOf(r).tiers?.le250 || 0 }) },
    { name: '250–500ms', color: '#e3a51b', of: r => ({ count: tiersOf(r).tiers?.le500 || 0 }) },
    { name: '500–1000ms', color: '#d9822b', of: r => ({ count: tiersOf(r).tiers?.le1000 || 0 }) },
    { name: '>1000ms', color: '#c96a4a', of: r => ({ count: tiersOf(r).tiers?.gt1000 || 0 }) },
    { name: '超时/失败', color: dark ? '#4a5f5b' : '#8a9a9a', of: r => ({ count: tiersOf(r).fails || 0 }) }
  ]
  return mixOption({
    rows, segments, dimKey: 'performance', title: '节点性能', dark, animate,
    detailOf: (r) => {
      const p = r?.score?.performance_detail
      if (!p) return '暂无检测数据'
      return `异常率 ${p.anomaly}% · 共 ${p.records} 次检测 · ${p.nodes} 节点 · 近7天`
    }
  })
}

/* ---------------------------------------------------------------- 下载对比：速度等级 + 失败构成 */
export function buildDownloadMixOption({ airports = [], dark = false, animate = true } = {}) {
  const rows = (Array.isArray(airports) ? airports : []).filter(a => a?.score)
  if (!rows.length) return null
  const dlOf = (row) => row?.score?.download_detail || {}
  const segments = [
    { name: '优', color: '#2f9c6a', of: r => ({ count: dlOf(r).grades?.excellent || 0 }) },
    { name: '良', color: '#6f9c94', of: r => ({ count: dlOf(r).grades?.good || 0 }) },
    { name: '差', color: '#e3a51b', of: r => ({ count: dlOf(r).grades?.poor || 0 }) },
    { name: '劣', color: '#c96a4a', of: r => ({ count: dlOf(r).grades?.danger || 0 }) },
    { name: '测速失败', color: dark ? '#4a5f5b' : '#8a9a9a', of: r => ({ count: dlOf(r).failed || 0 }) }
  ]
  return mixOption({
    rows, segments, dimKey: 'download', title: '下载能力', dark, animate,
    detailOf: (r) => {
      const d = r?.score?.download_detail
      if (!d) return '无测速数据（机场排除测速或暂无结果）'
      return `异常率 ${d.anomaly}% · ${d.nodes} 节点各取近7天最近一次测速`
    }
  })
}

/* ---------------------------------------------------------------- 稳定性对比：分时段异常率 */
export function buildStabilityBucketsOption({ airports = [], dark = false, animate = true } = {}) {
  const rows = (Array.isArray(airports) ? airports : [])
    .filter(a => a?.score?.stability_detail)
    .sort((a, b) => (a.score.stability_detail.anomaly ?? 0) - (b.score.stability_detail.anomaly ?? 0))
  if (!rows.length) return null
  const c = theme(dark)
  const buckets = [
    { name: '晚高峰 60%', key: 'peak', color: '#c96a4a' },
    { name: '白天 30%', key: 'day', color: '#e3a51b' },
    { name: '凌晨至早上 10%', key: 'night', color: '#7fa8c9' },
    { name: '整体', key: null, color: dark ? '#6f9c94' : '#2f4a47' }
  ]
  const valueOf = (row, key) => {
    const s = row.score.stability_detail
    const anomaly = key == null ? s.anomaly : s.buckets?.[key]?.anomaly
    // 展示稳定率（100 - 异常率）：越稳柱越高，与得分方向一致。
    return anomaly == null ? null : Math.round((100 - anomaly) * 10) / 10
  }
  return {
    backgroundColor: 'transparent',
    ...animation(animate, 1100),
    grid: { left: 36, right: 14, top: 34, bottom: 30 },
    tooltip: {
      ...baseTooltip(c), trigger: 'axis',
      axisPointer: { type: 'shadow', shadowStyle: { color: c.track } },
      formatter: (params) => {
        const list = Array.isArray(params) ? params : [params]
        const row = rows.find(a => a.name === list[0]?.name)
        if (!row) return ''
        const s = row.score.stability_detail
        let html = `<div style="font-size:11px;opacity:.7;margin-bottom:6px">${escapeHtml(row.name)}`
          + ` · 稳定得分 <b>${escapeHtml(row.score?.dimensions?.stability ?? '—')}</b></div>`
        buckets.forEach((b) => {
          const v = valueOf(row, b.key)
          const cell = b.key == null ? s : s.buckets?.[b.key]
          html += '<div style="display:flex;align-items:center;gap:8px;margin:3px 0;font-size:12px">'
            + `<i style="width:8px;height:8px;border-radius:2px;background:${b.color};display:inline-block"></i>`
            + `<span style="flex:1">${escapeHtml(b.name)}</span>`
            + (v == null
              ? '<span style="opacity:.65">数据不足</span>'
              : `<b>${v}%</b><span style="opacity:.65">${cell.fails}/${cell.records} 次</span>`)
            + '</div>'
        })
        const miss = row.score.missing_buckets?.length
          ? ` · 缺时段 ${row.score.missing_buckets.join('/')}` : ''
        html += `<div style="margin-top:5px;font-size:11px;opacity:.7">${s.nodes} 节点 · ${s.days} 天${escapeHtml(miss)} · 稳定率越高越稳</div>`
        return html
      }
    },
    legend: {
      top: 2, right: 2, left: 60, type: 'scroll', itemWidth: 9, itemHeight: 9, itemGap: 10, icon: 'circle',
      textStyle: { color: c.legend, fontSize: 10.5 },
      pageIconColor: '#e3a51b', pageIconInactiveColor: c.axis,
      pageTextStyle: { color: c.axis, fontSize: 10 }
    },
    xAxis: {
      type: 'category', data: rows.map(a => a.name),
      ...axisBase(c), axisLabel: { ...axisBase(c).axisLabel, margin: 11, interval: 0, hideOverlap: true }
    },
    yAxis: {
      type: 'value', min: 0, max: 100, interval: 25,
      ...axisBase(c), axisLine: { show: false },
      axisLabel: { ...axisBase(c).axisLabel, formatter: '{value}%' },
      splitLine: { lineStyle: { color: c.split, type: 'dashed' } }
    },
    series: buckets.map((b, si) => ({
      name: b.name, type: 'bar', barMaxWidth: 12, barGap: '25%',
      data: rows.map(a => valueOf(a, b.key)),
      itemStyle: { color: b.color, borderRadius: [4, 4, 0, 0] },
      animationDelay: (i) => si * 70 + i * 50
    }))
  }
}

/* ---------------------------------------------------------------- 节点检测环形进度
   复用 v1.032 环形图视觉：双段圆环 + 中心读数，替代线性进度条。 */
export function buildDetectRingOption({ runtime = {}, dark = false, animate = true } = {}) {
  const total = Number(runtime.total) || 0
  const done = Math.min(Number(runtime.done) || 0, total)
  const pct = total ? Math.round((done / total) * 1000) / 10 : 0
  const c = theme(dark)
  const trackColor = dark ? '#3c5652' : '#d9e2e2'
  const data = total
    ? [
        { name: '已完成', value: done, itemStyle: { color: '#e3a51b' } },
        { name: '剩余', value: Math.max(total - done, 0), itemStyle: { color: trackColor } }
      ].filter(p => p.value > 0)
    : [{ name: '尚未检测', value: 1, itemStyle: { color: trackColor } }]
  const stateText = runtime.running
    ? (runtime.paused ? '已暂停' : '检测中')
    : (total ? '上轮完成' : '待检测')
  const font = '700 26px -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif'
  const subFont = '500 11px -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif'
  return {
    backgroundColor: 'transparent',
    ...animation(animate, 900),
    tooltip: {
      ...baseTooltip(c), trigger: 'item',
      formatter: (p) => `<b>${escapeHtml(p.name)}</b><br/>${escapeHtml(p.value)} 个节点`
    },
    graphic: [
      { type: 'text', left: 'center', top: '40%', silent: true,
        style: { text: total ? `${pct}%` : '—', textAlign: 'center', fill: c.center, font } },
      { type: 'text', left: 'center', top: '55%', silent: true,
        style: { text: stateText, textAlign: 'center', fill: c.sub, font: subFont } }
    ],
    series: [{
      type: 'pie', radius: ['62%', '82%'], center: ['50%', '50%'],
      startAngle: 90, minAngle: 4, avoidLabelOverlap: true,
      label: { show: false }, labelLine: { show: false },
      itemStyle: { borderColor: c.border, borderWidth: 4, borderRadius: 7 },
      emphasis: { scale: true, scaleSize: 5, itemStyle: { shadowBlur: 14, shadowColor: 'rgba(227,165,27,.35)' } },
      data,
      animationDelay: (i) => 200 + i * 150
    }]
  }
}
