/**
 * 角色立绘展示层统一入口 · v3
 *
 * 数据源:后端 `GET /api/config/role-portraits/manifest`(公开无鉴权)。
 * 后端同时把同样内容写到 `frontend/public/roles/manifest.json`(admin pick 时刷新),
 * 前端首选静态文件(强 CDN 缓存)· 失败再走 API 兜底。
 *
 * 用法:
 *   import { ensureManifest, rolePortraitUrl, refreshManifest } from '@/utils/rolePortraits'
 *
 *   await ensureManifest()                              // App 起动或路由 gate 里预热
 *   rolePortraitUrl('WOLF', 'card')                     // '/roles/WOLF-card-a1b2c3d4.webp'
 *   rolePortraitUrl('WOLF', 'seat', { fallbackEmoji: '🐺' })  // 命中链尾用 emoji 兜底
 *
 * fallback 顺序(spec § 5):
 *   card → hero → seat
 *   hero → card
 *   seat → card → hero
 * 都缺 → fallbackEmoji(如果给了)· 否则 null
 */

import { configApi } from '@/api'

let manifestCache = null
let inflightPromise = null   // 并发预热去重

const FALLBACK_ORDER = {
  card: ['card', 'hero', 'seat'],
  hero: ['hero', 'card'],
  seat: ['seat', 'card', 'hero'],
}

const STATIC_MANIFEST_PATH = '/roles/manifest.json'

/** 直接返回缓存的 manifest 对象(可能 null · 未预热) */
export function getManifest() {
  return manifestCache
}

/**
 * 确保 manifest 已到位。多次调用只发一次请求 · 结果长驻缓存。
 * 优先静态文件(带 hash cache-bust) · 静态失败走 API。
 * 返回 manifest 对象(至少有 {roles: {}} 结构 · 让调用点安全)。
 */
export async function ensureManifest() {
  if (manifestCache) return manifestCache
  if (inflightPromise) return inflightPromise
  inflightPromise = (async () => {
    try {
      const r = await fetch(STATIC_MANIFEST_PATH, { cache: 'no-cache' })
      if (r.ok) {
        manifestCache = await r.json()
        return manifestCache
      }
    } catch (_) { /* 静默 · 走 API */ }
    try {
      const res = await configApi.getRolePortraitsManifest()
      manifestCache = res?.data || { roles: {} }
    } catch (_) {
      manifestCache = { roles: {} }
    }
    return manifestCache
  })()
  try {
    return await inflightPromise
  } finally {
    inflightPromise = null
  }
}

/**
 * 强制刷新 manifest(admin pick 完 · 或明确知道后端换图后调用)。
 */
export async function refreshManifest() {
  manifestCache = null
  inflightPromise = null
  return ensureManifest()
}

/**
 * 给一个角色 code + 用途 · 返回图片 URL · 走 fallback 链。
 *
 * @param {string} code   角色 code(如 'WOLF')
 * @param {string} use    'card' | 'hero' | 'seat'(默认 'card')
 * @param {object} [opts]
 * @param {string} [opts.fallbackEmoji]   全缺时返回此 emoji(默认返回 null)
 * @returns {string | null}   图片路径(如 '/roles/WOLF-card-....webp') 或 fallbackEmoji 或 null
 */
export function rolePortraitUrl(code, use = 'card', opts = {}) {
  if (!code) return opts.fallbackEmoji ?? null
  const entry = manifestCache?.roles?.[code]
  if (!entry) return opts.fallbackEmoji ?? null

  const order = FALLBACK_ORDER[use] || FALLBACK_ORDER.card
  for (const alt of order) {
    if (entry[alt]) return `/roles/${entry[alt]}`
  }
  return opts.fallbackEmoji ?? null
}

/**
 * 便捷:拿 URL 或 emoji 兜底 · 语义等价于 rolePortraitUrl 但更贴调用点的表达。
 */
export function rolePortraitOrEmoji(code, use, emoji) {
  return rolePortraitUrl(code, use, { fallbackEmoji: emoji })
}
