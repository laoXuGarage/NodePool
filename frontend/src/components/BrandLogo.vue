<script setup>
defineProps({
  size: { type: Number, default: 34 },
  compact: { type: Boolean, default: false },
  markOnly: { type: Boolean, default: false }
})
</script>

<template>
  <div class="np-brand" :class="{ 'is-compact': compact, 'is-mark-only': markOnly }">
    <svg class="np-mark" :width="size" :height="size" viewBox="0 0 40 40" role="img" aria-label="NodePool">
      <defs>
        <linearGradient id="npInk" x1="0" y1="0" x2="0.85" y2="1">
          <stop offset="0%" stop-color="#3E615B" />
          <stop offset="46%" stop-color="#2F4A47" />
          <stop offset="100%" stop-color="#223936" />
        </linearGradient>
        <linearGradient id="npGloss" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="#ffffff" stop-opacity=".20" />
          <stop offset="46%" stop-color="#ffffff" stop-opacity=".05" />
          <stop offset="100%" stop-color="#ffffff" stop-opacity="0" />
        </linearGradient>
        <radialGradient id="npInner" cx="0.32" cy="0.26" r="0.72">
          <stop offset="0%" stop-color="#ffffff" stop-opacity=".16" />
          <stop offset="100%" stop-color="#ffffff" stop-opacity="0" />
        </radialGradient>
      </defs>

      <!-- 底板：墨绿渐变 -->
      <rect x="1" y="1" width="38" height="38" rx="11.5" fill="url(#npInk)" />
      <rect x="1" y="1" width="38" height="38" rx="11.5" fill="url(#npInner)" />
      <rect x="1" y="1" width="38" height="38" rx="11.5" fill="url(#npGloss)" />
      <rect x="1.6" y="1.6" width="36.8" height="36.8" rx="11" fill="none"
            stroke="#ffffff" stroke-opacity=".18" stroke-width="1.2" />

      <!-- 汇聚结构：多机场节点 → 中心节点池 -->
      <g stroke="#ffffff" stroke-linecap="round" fill="none">
        <path d="M13.0 12.6 L17.2 16.3" stroke-width="2.1" stroke-opacity=".88" />
        <path d="M27.0 12.6 L22.8 16.3" stroke-width="2.1" stroke-opacity=".88" />
        <path d="M20 25.7 L20 22.8" stroke-width="2.1" stroke-opacity=".88" />
      </g>
      <g fill="#ffffff">
        <circle cx="11.6" cy="11.2" r="3.0" />
        <circle cx="28.4" cy="11.2" r="3.0" />
        <circle cx="20" cy="28" r="3.0" />
      </g>
      <circle cx="20" cy="19.2" r="6.1" fill="none" stroke="#ffffff" stroke-width="1.1" stroke-opacity=".30" />
      <circle cx="20" cy="19.2" r="4.1" fill="#E3A51B" />
      <circle cx="20" cy="19.2" r="1.55" fill="#263F3C" />
    </svg>

    <span v-if="!markOnly" class="np-word">
      <span class="np-word-main">NodePool</span>
    </span>
  </div>
</template>

<style scoped>
.np-brand { display: inline-flex; align-items: center; gap: 12px; flex: none; }
.np-brand.is-mark-only { gap: 0; }
.np-mark {
  display: block;
  flex: none;
  filter: drop-shadow(0 2px 6px rgba(31, 58, 55, .28));
}
.np-word {
  display: inline-flex;
  align-items: baseline;
  font-weight: 750;
  letter-spacing: -.033em;
  white-space: nowrap;
}
.np-word-main { font-size: 19px; color: #223a38; letter-spacing: -.035em; }
.np-word-accent {
  font-size: 19.5px;
  font-weight: 800;
  color: #c98d0d;
  letter-spacing: -.01em;
}
.np-brand.is-compact .np-word-main,
.np-brand.is-compact .np-word-accent { font-size: 13.5px; }
</style>
