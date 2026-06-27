/**
 * 全局时区设置：
 * - 后端时间戳一律 UTC（ISO 形如 "2024-01-01T12:00:00Z" 或 "...+00:00"）。
 * - 前端默认跟随浏览器时区；用户可改成任意 IANA 时区，存 localStorage。
 * - 所有 UI 端日期格式化都应走 formatInUserTimezone()，不要再直接 new Date().toLocaleString()。
 */

import { reactive, watch } from 'vue'

const STORAGE_KEY = 'userTimezone'
const BROWSER_TZ_SENTINEL = '__browser__'

function detectBrowserTimezone() {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC'
  } catch {
    return 'UTC'
  }
}

function readStored() {
  if (typeof window === 'undefined') return BROWSER_TZ_SENTINEL
  try {
    return window.localStorage.getItem(STORAGE_KEY) || BROWSER_TZ_SENTINEL
  } catch {
    return BROWSER_TZ_SENTINEL
  }
}

function writeStored(value) {
  if (typeof window === 'undefined') return
  try {
    if (value === BROWSER_TZ_SENTINEL) {
      window.localStorage.removeItem(STORAGE_KEY)
    } else {
      window.localStorage.setItem(STORAGE_KEY, value)
    }
  } catch {
    /* localStorage 不可用时静默忽略 */
  }
}

export const timezoneState = reactive({
  /** 用户选择的时区值；BROWSER_TZ_SENTINEL 表示「跟随浏览器」。 */
  selection: readStored(),
  /** 浏览器侦测到的时区，仅展示用。 */
  browser: detectBrowserTimezone(),
})

watch(() => timezoneState.selection, (value) => {
  writeStored(value)
})

/** 当前实际生效的 IANA 时区字符串。 */
export function getEffectiveTimezone() {
  return timezoneState.selection === BROWSER_TZ_SENTINEL
    ? timezoneState.browser
    : timezoneState.selection
}

export function setUserTimezone(tz) {
  timezoneState.selection = tz || BROWSER_TZ_SENTINEL
}

export function resetUserTimezone() {
  timezoneState.selection = BROWSER_TZ_SENTINEL
}

export function isFollowingBrowser() {
  return timezoneState.selection === BROWSER_TZ_SENTINEL
}

export { BROWSER_TZ_SENTINEL }

function parseToDate(input) {
  if (input == null || input === '') return null
  if (input instanceof Date) return input
  const date = new Date(input)
  return Number.isNaN(date.getTime()) ? null : date
}

/**
 * 用当前选定时区格式化日期。options 直接透传 Intl.DateTimeFormat。
 * 调用方应只关心展示风格，不要再手动算 offset。
 */
export function formatInUserTimezone(input, options = {}, locale = 'zh-CN') {
  const date = parseToDate(input)
  if (!date) return '-'
  const tz = getEffectiveTimezone()
  try {
    return new Intl.DateTimeFormat(locale, { timeZone: tz, ...options }).format(date)
  } catch {
    // 用户输入了无效时区时回退到浏览器时区，避免 UI 整块崩。
    return new Intl.DateTimeFormat(locale, options).format(date)
  }
}

/** 常用风格：YYYY-MM-DD HH:mm:ss（按当前时区）。 */
export function formatDateTime(input, locale = 'zh-CN') {
  return formatInUserTimezone(input, {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: false,
  }, locale)
}

/** 常用风格：MM-DD HH:mm（无年份、无秒，适合密集列表）。 */
export function formatShortDateTime(input, locale = 'zh-CN') {
  return formatInUserTimezone(input, {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  }, locale)
}

/**
 * 常用 IANA 时区列表，分组方便下拉。可按需扩展。
 * 用户输入"其他"时仍可调 setUserTimezone() 传入任意合法 IANA 字符串。
 */
export const COMMON_TIMEZONES = [
  { label: '跟随浏览器', value: BROWSER_TZ_SENTINEL },
  { label: 'UTC（协调世界时）', value: 'UTC' },
  { label: '北京/上海（UTC+8）', value: 'Asia/Shanghai' },
  { label: '香港（UTC+8）', value: 'Asia/Hong_Kong' },
  { label: '东京（UTC+9）', value: 'Asia/Tokyo' },
  { label: '新加坡（UTC+8）', value: 'Asia/Singapore' },
  { label: '悉尼（UTC+10/11）', value: 'Australia/Sydney' },
  { label: '伦敦（UTC+0/1）', value: 'Europe/London' },
  { label: '巴黎/柏林（UTC+1/2）', value: 'Europe/Paris' },
  { label: '莫斯科（UTC+3）', value: 'Europe/Moscow' },
  { label: '迪拜（UTC+4）', value: 'Asia/Dubai' },
  { label: '纽约（UTC-5/-4）', value: 'America/New_York' },
  { label: '芝加哥（UTC-6/-5）', value: 'America/Chicago' },
  { label: '洛杉矶（UTC-8/-7）', value: 'America/Los_Angeles' },
  { label: '圣保罗（UTC-3）', value: 'America/Sao_Paulo' },
]
