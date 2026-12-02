// 设备布局兜底判定。
// 说明：iOS Safari 勾选“请求桌面网站”时只替换 UA，布局视口宽度仍是手机窄屏，
// 纯宽度断点会误判为移动布局；此时按桌面标识 UA 兜底走 PC 骨架。

const MOBILE_RE = /iPhone|iPad|iPod|Android|webOS|BlackBerry|IEMobile|Opera Mini|Mobile/i

export function isDesktopUA() {
  if (typeof navigator === 'undefined') return true
  return !MOBILE_RE.test(navigator.userAgent || '')
}

// 窄屏（移动）判定：宽度命中断点，且 UA 不是桌面标识，才算移动布局。
export function isNarrow(mediaMatches) {
  return mediaMatches && !isDesktopUA()
}

// 在 <html> 上标记设备类型，供 CSS 在桌面兜底时恢复桌面骨架。
export function applyDeviceMarker() {
  if (typeof document === 'undefined') return
  document.documentElement.setAttribute('data-device', isDesktopUA() ? 'desktop' : 'mobile')
}
