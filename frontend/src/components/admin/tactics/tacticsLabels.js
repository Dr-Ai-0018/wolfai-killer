/** 策略司 · phase / role 展示与排序 */

export const PHASE_LABELS = {
  first_night: '首夜',
  night: '夜晚',
  day: '白天',
  review: '复盘',
  unknown: '未归类',
}

export const PHASE_ORDER = ['first_night', 'night', 'day', 'review', 'unknown']

export const ROLE_LABELS = {
  WOLF: '狼人',
  WOLF_KING: '狼王',
  WHITE_WOLF: '白狼王',
  BEAUTY: '狼美人',
  SEER: '预言家',
  WITCH: '女巫',
  GUARD: '守卫',
  HUNTER: '猎人',
  CUPID: '丘比特',
  ELDER: '长老',
  SCAPEGOAT: '替罪羊',
  ANGEL: '天使',
  FOX: '狐狸',
  IDIOT: '白痴',
  SUPER_SAINT: '圣徒',
  WILD_CHILD: '野孩子',
  VILLAGER: '村民',
  '*': '通用',
  '': '通用',
}

export function phaseLabel(phase) {
  if (!phase) return PHASE_LABELS.unknown
  return PHASE_LABELS[phase] || phase
}

export function roleLabel(code) {
  if (code == null || code === '') return ROLE_LABELS['*']
  return ROLE_LABELS[code] || code
}

export function sortPhases(phases) {
  return [...phases].sort((a, b) => {
    const ia = PHASE_ORDER.indexOf(a)
    const ib = PHASE_ORDER.indexOf(b)
    const sa = ia === -1 ? 999 : ia
    const sb = ib === -1 ? 999 : ib
    if (sa !== sb) return sa - sb
    return String(a).localeCompare(String(b))
  })
}

export function formatUpdatedAt(iso) {
  if (!iso) return '—'
  try {
    const d = new Date(iso)
    if (Number.isNaN(d.getTime())) return iso
    const y = d.getFullYear()
    const M = String(d.getMonth() + 1).padStart(2, '0')
    const D = String(d.getDate()).padStart(2, '0')
    const h = String(d.getHours()).padStart(2, '0')
    const m = String(d.getMinutes()).padStart(2, '0')
    return `${y}-${M}-${D} ${h}:${m}`
  } catch {
    return iso
  }
}
