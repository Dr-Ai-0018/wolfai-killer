/**
 * GamePlay 视觉层工具 —— 月夜审判版。
 * 坐标一律用百分比(容器 0-100),圆环随容器缩放,窄屏不崩。
 */

const PHASE_TEXT = {
  waiting: '待 开 局',
  night: '月 夜',
  day: '白 昼 发 言',
  vote: '放 逐 投 票',
  ended: '终 局',
}

export function getPhaseText(phase) {
  return PHASE_TEXT[phase] || phase || '— —'
}

export function formatCountdown(seconds) {
  const s = Math.max(0, Number(seconds) || 0)
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`
}

/* 座位角度:12 点方向起,顺时针。按座位号(0-based)均分。 */
function seatAngle(index, total) {
  const n = Math.max(total, 1)
  return (index / n) * Math.PI * 2 - Math.PI / 2
}

/* 座位中心点(百分比),半径 42% 给外圈标签留白 */
export function getPlayerPositionStyle(index, total, radius = 42) {
  const a = seatAngle(index, total)
  const x = 50 + radius * Math.cos(a)
  const y = 50 + radius * Math.sin(a)
  return { left: `${x}%`, top: `${y}%` }
}

/* 投票连线(viewBox 0 0 100 100 内的坐标),线头线尾都缩进到章内侧 */
export function getVoteLineCoords(voter, target, total, radius = 34) {
  const a1 = seatAngle(voter - 1, total)
  const a2 = seatAngle(target - 1, total)
  return {
    x1: 50 + radius * Math.cos(a1),
    y1: 50 + radius * Math.sin(a1),
    x2: 50 + radius * Math.cos(a2),
    y2: 50 + radius * Math.sin(a2),
  }
}

/* 发言气泡快照(gameSession 依赖) */
export function buildSpeechBubble(seat, content) {
  return { show: true, seat, content }
}

/* 替罪羊指定投票权:在候选内切换选中(gameSession 依赖) */
export function toggleAllowedSeat(selected, candidates, seat) {
  if (Array.isArray(candidates) && candidates.length > 0 && !candidates.includes(seat)) {
    return selected
  }
  return selected.includes(seat)
    ? selected.filter(s => s !== seat)
    : [...selected, seat]
}

/* 是否可点选该座位为行动目标
 * needsTarget = true 时走 needsTargetSelection 白名单(通用 UI 分支);
 * hunter / wolf_king 走独立"开枪 UI"分支(不进白名单否则通用 UI 抢占),但仍需允许点座位 · 特判放行。 */
const TARGET_SELECT_INDEPENDENT_UI = new Set(['hunter', 'wolf_king'])

export function canSelectTarget(player, mySeat, pendingAction, needsTarget) {
  if (!pendingAction) return false
  const type = pendingAction.action_type
  if (!needsTarget && !TARGET_SELECT_INDEPENDENT_UI.has(type)) return false
  if (!player?.alive) return false
  const candidates = pendingAction.options?.candidates
  if (Array.isArray(candidates) && candidates.length > 0 && !candidates.includes(player.seat)) {
    return false
  }
  return true
}

/* 角色中文名 → 立绘 code · 座位圆盘走 seat · manifest 缺则 fallback card / hero(见 rolePortraits.js) */
import { rolePortraitUrl } from '@/utils/rolePortraits'

export const ROLE_NAME_TO_CODE = {
  '狼人': 'WOLF', '狼王': 'WOLF_KING', '白狼王': 'WHITE_WOLF', '狼美人': 'BEAUTY',
  '村民': 'VILLAGER', '预言家': 'SEER', '女巫': 'WITCH', '猎人': 'HUNTER',
  '守卫': 'GUARD', '狐狸': 'FOX', '天使': 'ANGEL', '替罪羊': 'SCAPEGOAT',
  '共济会': 'MASON', '圣徒': 'SUPER_SAINT', '丘比特': 'CUPID', '白痴': 'IDIOT',
  '长老': 'ELDER', '被诅咒者': 'CURSED', '受祝福者': 'BLESSED',
}

export function rolePortrait(roleName) {
  const code = ROLE_NAME_TO_CODE[roleName]
  return code ? rolePortraitUrl(code, 'seat') : null
}

export const ROLE_NAME_TO_GLYPH = {
  '狼人': '狼', '狼王': '王', '白狼王': '白', '狼美人': '美',
  '村民': '民', '预言家': '预', '女巫': '巫', '猎人': '猎',
  '守卫': '守', '狐狸': '狐', '天使': '天', '替罪羊': '替',
  '共济会': '共', '圣徒': '圣', '丘比特': '丘', '白痴': '痴',
  '长老': '老', '被诅咒者': '诅', '受祝福者': '祝',
}

export function roleGlyph(roleName) {
  return ROLE_NAME_TO_GLYPH[roleName] || roleName?.[0] || '·'
}

export function campKind(camp) {
  if (!camp) return 'good'
  if (camp.includes('狼')) return 'wolf'
  if (camp.includes('第三方')) return 'mid'
  return 'good'
}
