<script setup>
import { ref, computed, onMounted, onUnmounted, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { gameApi, GameWebSocket } from '@/api'
import { buildDaySummary } from '@/gamePlay'
import {
  getPhaseText, formatCountdown, getPlayerPositionStyle, getVoteLineCoords,
  canSelectTarget, rolePortrait, roleGlyph, campKind,
} from '@/gamePlayUi'
import { applyLoverInfo, applyRoleResult, fetchInitialPlayerContext } from '@/gameRealtime'
import { explainPublicEvent, extractPublicRoleEvents } from '@/gameReview'
import { buildGodModeDisplayState, fetchAfterlifeActions } from '@/gameSpectator'
import {
  applyActionRequiredEvent,
  applyConnectedEvent,
  applyStateEvent,
  applyVoteSnapshot,
  closeGodModePanel,
  refreshGodModeBundle,
  scrollLogToBottom,
  toggleScapegoatSeatSelection,
} from '@/gameSession'
import IdentityNotes from '@/components/game/IdentityNotes.vue'
import DeathTakeoverModal from '@/components/game/DeathTakeoverModal.vue'
import { getDeathStayChoice, storeDeathStayChoice, storeSeatSecret } from '@/gameSeatAccess'
import { useToast } from '@/composables/useToast'
import { useConfirm } from '@/composables/useConfirm'

const route = useRoute()
const router = useRouter()
const confirm = useConfirm()
const gameId = computed(() => route.params.gameId)
const seatFromRoute = computed(() => {
  const raw = route.params.seat
  const n = Number(raw)
  return Number.isInteger(n) && n > 0 ? n : null
})
const availableHumanSeats = ref([])

/* ============ 对局状态 ============ */

const gameState = ref({
  phase: 'waiting',
  day_count: 0,
  night_count: 0,
  paused: false,
  task_failed: false,
  winner: null,
  waiting_for_human: null,
  human_action_type: null,
  human_action_phase_id: null,
  human_action_options: {},
  current_action_role: null,
  current_action_message: null,
  day_summary: { day: 0, phase: 'waiting', claims: {}, vote_map: {}, vote_counts: {}, pressure_board: [] },
})
const players = ref([])
// 开局冻结的总座位数:座位角度用它算,不用 players.length(派生值会漂移,#25)
const totalPlayers = ref(0)
const gameLogs = ref([])
const myRole = ref(null)
const mySeat = ref(null)
const myController = ref('ai')          // 'ai' | 'human' | 'takeover' | 'observer_dead'
const pendingAction = ref(null)
const timer = ref(120)
const wsConnected = ref(false)

/* ============ 死后接管 ============ */
const showDeathTakeoverModal = ref(false)
const deathTakeoverDismissed = ref(false)   // 点了"留在死者席"这局不再弹
const takeoverBusy = ref(false)

const showSeatPicker = computed(
  () => availableHumanSeats.value.length > 1 && mySeat.value == null,
)
const pickHumanSeat = (seat) => {
  router.replace(`/game/${gameId.value}/${seat}`).then(() => {
    window.location.reload()
  })
}

/* 行动选择 */
const selectedTarget = ref(null)
const selectedPair = ref([])
const selectedAllowedVoters = ref([])
const selectedExplodeTarget = ref(null)
const speechInput = ref('')

/* 上帝模式 */
const godModeEnabled = ref(false)
const godModeActive = ref(false)
const godModePassword = ref('')
const showGodModeModal = ref(false)
const godModeLogs = ref([])
const godModePlayers = ref([])

/* 冥界复盘 */
const showAfterlife = ref(false)
const phantomActions = ref([])

/* 投票可视化 */
const currentVotes = ref({})
const voteCounts = ref({})
const latestSpeaker = ref(null)
const speechBubble = ref({ show: false, seat: null, content: '' })

/* 窄屏实录抽屉 */
const logOpen = ref(false)

let gameWs = null
let timerInterval = null
const logContainer = ref(null)

/* ============ 派生 ============ */

const phaseText = computed(() => getPhaseText(gameState.value.phase))
const isNight = computed(() => gameState.value.phase === 'night')
const isMyTurnAction = computed(() => (
  Boolean(pendingAction.value) && pendingAction.value.seat === mySeat.value
))

const needsTargetSelection = computed(() => {
  if (!pendingAction.value) return false
  const type = pendingAction.value.action_type
  // wild_child 首夜选榜样 · 走这条通用 UI 就够(hunter/wolf_king 有独立开枪 UI · 不进这条)
  return ['guard', 'seer', 'fox', 'wolf', 'vote', 'witch_poison', 'beauty', 'wild_child'].includes(type)
})

const canSkip = computed(() => {
  if (!pendingAction.value) return false
  return ['witch_poison', 'beauty'].includes(pendingAction.value.action_type)
})

const displayLogs = computed(() => {
  if (godModeActive.value && godModeLogs.value.length > 0) return godModeLogs.value
  return gameLogs.value
})

const displayDaySummary = computed(() => (
  buildDaySummary(gameState.value.day_summary, gameState.value.day_count, gameState.value.phase)
))

const claimEntries = computed(() => {
  const claims = displayDaySummary.value.claims || {}
  return Object.entries(claims)
    .filter(([, seats]) => Array.isArray(seats) && seats.length > 0)
    .map(([role, seats]) => ({ role, seatsText: seats.map(s => `${s}`).join(' ') }))
})

const voteCountEntries = computed(() => {
  const counts = displayDaySummary.value.vote_counts || {}
  return Object.entries(counts)
    .map(([seat, count]) => ({ seat: Number(seat), count: Number(count) }))
    .sort((a, b) => b.count - a.count || a.seat - b.seat)
})

const liveVoteEntries = computed(() => (
  Object.entries(voteCounts.value)
    .map(([seat, count]) => ({ seat: Number(seat), count: Number(count) }))
    .sort((a, b) => b.count - a.count || a.seat - b.seat)
))

const pressureBoard = computed(() => displayDaySummary.value.pressure_board || [])
const publicRoleEvents = computed(() => extractPublicRoleEvents(displayLogs.value, { limit: 6 }))
const myPublicRoleEvents = computed(() => {
  if (!mySeat.value) return []
  const seatTag = `${mySeat.value}号`
  return publicRoleEvents.value.filter((event) => event.includes(seatTag))
})

/* 最近一条发言:圆桌中央的"发言台" */
const lastSpeech = computed(() => {
  const list = displayLogs.value
  for (let i = list.length - 1; i >= 0; i--) {
    if (['speech', 'last_words'].includes(list[i].type)) return list[i]
  }
  return null
})

const wolfWinner = computed(() => Boolean(gameState.value.winner?.includes('狼')))

/* ============ 死后接管 派生 ============ */
const myPlayer = computed(() => (
  mySeat.value == null ? null : players.value.find(p => p.seat === mySeat.value) || null
))
const isSelfDead = computed(() => myPlayer.value && myPlayer.value.alive === false)
const isTakeoverActive = computed(() => myController.value === 'takeover')
const shouldPromptDeathTakeover = computed(() => (
  isSelfDead.value
  && !gameState.value.winner
  && !deathTakeoverDismissed.value
  && !isTakeoverActive.value
  && !['last_words', 'scapegoat'].includes(pendingAction.value?.action_type)
))
const takeoverCandidatePlayers = computed(() => (
  // 后端 public 不吐 controller · 用 is_human 冻结值倒推可接管:开局是 AI + 仍存活 · 排除自己刚死那座
  players.value
    .filter(p => p.alive && p.is_human === false && p.seat !== mySeat.value)
    .map(p => ({ ...p, controller: 'ai' }))
))

/* ============ 座位显示 ============ */

const pad2 = n => String(n).padStart(2, '0')

const getPlayerPosition = (player) => {
  const total = totalPlayers.value || players.value.length || 12
  return getPlayerPositionStyle(player.seat - 1, total)
}

const voteLine = (voter, target) => {
  const total = totalPlayers.value || players.value.length || 12
  return getVoteLineCoords(Number(voter), Number(target), total)
}

function godInfoOf(seat) {
  return godModePlayers.value.find(g => g.seat === seat) || null
}

/* 身份保密:立绘仅己座 / 上帝视角可见 */
function seatPortrait(p) {
  if (godModeActive.value) {
    const g = godInfoOf(p.seat)
    if (g?.role) return rolePortrait(g.role)
  }
  if (p.seat === mySeat.value && myRole.value?.role) return rolePortrait(myRole.value.role)
  return null
}
function seatCampKind(p) {
  if (godModeActive.value) {
    const g = godInfoOf(p.seat)
    if (g?.camp) return campKind(g.camp)
  }
  if (p.seat === mySeat.value && myRole.value?.camp) return campKind(myRole.value.camp)
  return null
}
function seatClasses(p) {
  const camp = seatCampKind(p)
  return {
    'is-dead': !p.alive,
    'is-me': p.seat === mySeat.value,
    'is-selected': selectedTarget.value === p.seat,
    'is-paired': selectedPair.value.includes(p.seat),
    'is-waiting': gameState.value.waiting_for_human === p.seat,
    'is-speaking': latestSpeaker.value === p.seat,
    [`camp-${camp}`]: Boolean(camp),
  }
}

const selectTarget = (player) => {
  if (pendingAction.value?.action_type === 'cupid') {
    if (!player.alive) return
    const candidates = pendingAction.value.options?.candidates || []
    if (candidates.length > 0 && !candidates.includes(player.seat)) return
    if (selectedPair.value.includes(player.seat)) {
      selectedPair.value = selectedPair.value.filter((seat) => seat !== player.seat)
      return
    }
    selectedPair.value = [...selectedPair.value.slice(-1), player.seat]
    return
  }
  if (!canSelectTarget(player, mySeat.value, pendingAction.value, needsTargetSelection.value)) return
  selectedTarget.value = player.seat
}

/* ============ 行动提交 ============
 * 统一走 GameWebSocket.sendAction · 从 pendingAction 回传 action_type + phase_id
 * 契约见 docs/action-contract.md · 后端 validate_action() 依赖它拒绝 stale_phase
 * pendingAction 为空(比如 speech / white_wolf_explode 在非 pending 帧触发)时
 * action_type 与 phase_id 兜底为 null · 后端在兼容窗口内会推导 */

function sendPendingAction(data, actionTypeOverride = null) {
  const pending = pendingAction.value
  gameWs?.sendAction({
    actionType: actionTypeOverride || pending?.action_type || null,
    phaseId: pending?.phase_id || null,
    data,
  })
}

const submitSpeech = () => {
  if (!speechInput.value.trim()) return
  sendPendingAction({ content: speechInput.value })
  speechInput.value = ''
}
const submitTargetAction = () => {
  if (!selectedTarget.value) return
  sendPendingAction({ target: selectedTarget.value })
  selectedTarget.value = null
}
const submitCupidPair = () => {
  if (selectedPair.value.length !== 2) return
  sendPendingAction({ pair: selectedPair.value })
  selectedPair.value = []
}
const toggleAllowedVoter = (seat) => {
  toggleScapegoatSeatSelection(pendingAction, selectedAllowedVoters, seat)
}
const submitScapegoatChoice = () => {
  if (selectedAllowedVoters.value.length === 0) return
  sendPendingAction({ allowed_voters: selectedAllowedVoters.value })
  selectedAllowedVoters.value = []
}
const submitSkip = () => {
  sendPendingAction({ target: null })
  selectedTarget.value = null
}
const submitWitchHeal = (useHeal) => {
  sendPendingAction({ use_heal: useHeal })
}
const submitWhiteWolfExplode = () => {
  if (!selectedExplodeTarget.value) return
  sendPendingAction({ self_explode: true, target: selectedExplodeTarget.value })
  selectedExplodeTarget.value = null
  speechInput.value = ''
}

/* ============ 局控 ============ */

const togglePause = async () => {
  try {
    if (gameState.value.paused) {
      await gameApi.resume(gameId.value)
    } else {
      await gameApi.pause(gameId.value)
    }
    gameState.value.paused = !gameState.value.paused
  } catch (error) {
    console.error('切换暂停状态失败:', error)
  }
}
const terminateGame = async () => {
  const ok = await confirm({
    title: '终止本局？',
    body: '对局将直接进入结算，所有玩家都会受到影响。',
    confirmText: '终止对局', cancelText: '继续对局', variant: 'danger',
  })
  if (!ok) return
  try {
    await gameApi.terminate(gameId.value)
  } catch (error) {
    console.error('终止对局失败:', error)
    _toast.error('终止对局失败，请稍后重试')
  }
}
const startGame = async () => {
  try {
    await gameApi.start(gameId.value)
  } catch (error) {
    console.error('开始对局失败:', error)
  }
}

/* ============ 上帝模式 ============ */

const toggleGodMode = () => {
  if (godModeActive.value) {
    closeGodModePanel(godModeActive, godModeLogs, godModePlayers, showGodModeModal)
  } else {
    showGodModeModal.value = true
  }
}
const verifyGodModePassword = async () => {
  try {
    const res = await gameApi.verifyGodMode(gameId.value, godModePassword.value)
    if (res.data.success) {
      const nextState = buildGodModeDisplayState(true)
      godModeActive.value = nextState.active
      showGodModeModal.value = nextState.showPasswordModal
      await loadGodModeData()
    } else {
      _toast.error(res.data.message || '密钥有误')
    }
  } catch (error) {
    console.error('验证上帝模式失败:', error)
    _toast.error('验证失败，请检查密钥后重试')
  }
}
const loadGodModeData = async () => {
  try {
    await refreshGodModeBundle(gameApi, gameId.value, godModePassword.value, godModeLogs, godModePlayers, logContainer)
  } catch (error) {
    console.error('加载上帝视角数据失败:', error)
  }
}
let godModeRefreshInterval = null
watch(shouldPromptDeathTakeover, (v) => {
  if (v && !showDeathTakeoverModal.value) showDeathTakeoverModal.value = true
  if (!v && ['last_words', 'scapegoat'].includes(pendingAction.value?.action_type)) showDeathTakeoverModal.value = false
}, { immediate: true })

function onDeathStay() {
  deathTakeoverDismissed.value = true
  storeDeathStayChoice(gameId.value, mySeat.value)
  showDeathTakeoverModal.value = false
}

function reopenDeathTakeover() {
  showDeathTakeoverModal.value = true
}

async function onConfirmTakeover({ target_seat, password }) {
  if (takeoverBusy.value) return
  takeoverBusy.value = true
  try {
    const res = await gameApi.takeover(gameId.value, {
      target_seat,
      password,
      my_dead_seat: mySeat.value,
    })
    if (!res.data?.ok) {
      const msg = res.data?.detail || res.data?.code || '接管失败'
      console.warn('接管拒绝:', msg)
      _toast.error(msg)
      return
    }
    // 存 seat_secret · 硬 reload 到新 seat
    storeSeatSecret(gameId.value, target_seat, res.data.seat_secret)
    showDeathTakeoverModal.value = false
    router.replace(`/game/${gameId.value}/${target_seat}`).then(() => window.location.reload())
  } catch (error) {
    console.error('接管失败:', error)
    _toast.error('接管失败，请稍后重试')
  } finally {
    takeoverBusy.value = false
  }
}

async function releaseSeat() {
  if (takeoverBusy.value || !mySeat.value) return
  takeoverBusy.value = true
  try {
    await gameApi.release(gameId.value, mySeat.value)
    // 断 WS · 回观战 · 不硬 reload(spec § 5.5)
    if (gameWs) { gameWs.close(); gameWs = null }
    myController.value = 'ai'
    mySeat.value = null
    myRole.value = null
    refreshObserver()
    if (!observerPoll) observerPoll = setInterval(refreshObserver, 2500)
  } finally {
    takeoverBusy.value = false
  }
}

watch(godModeActive, (active) => {
  if (active) {
    godModeRefreshInterval = setInterval(() => {
      if (godModeActive.value) loadGodModeData()
    }, 3000)
  } else if (godModeRefreshInterval) {
    clearInterval(godModeRefreshInterval)
    godModeRefreshInterval = null
  }
})

/* ============ 冥界复盘 ============ */

const loadAfterlifeReview = async () => {
  try {
    phantomActions.value = await fetchAfterlifeActions(gameApi, gameId.value)
  } catch (error) {
    console.error('加载冥界复盘失败:', error)
  } finally {
    showAfterlife.value = true
  }
}

/* ============ WS ============ */

const handleWsConnected = (data) => {
  applyConnectedEvent(data, {
    wsConnected, mySeat, myRole, myController, gameState, players, gameLogs,
    godModeEnabled, pendingAction, logContainer,
  })
}
const handleWsState = (data) => {
  applyStateEvent(data, {
    mySeat, gameState, players, gameLogs, pendingAction, selectedAllowedVoters,
    timer, currentVotes, voteCounts, godModeActive, loadGodModeData,
    speechBubble, latestSpeaker, logContainer,
  })
}
const handleWsActionRequired = (data) => {
  applyActionRequiredEvent(data, mySeat, pendingAction, selectedAllowedVoters, timer)
}
const handleWsRole = (data) => { myRole.value = data }
const handleWsLoverInfo = (data) => {
  myRole.value = applyLoverInfo(myRole.value, data)
}
const handleWsPrivateRoleUpdate = (data) => {
  if (!data || typeof data !== 'object' || Array.isArray(data)) return
  if (data.seat != null && Number(data.seat) !== Number(mySeat.value)) return
  myRole.value = data
}
const handleWsSeerResult = (data) => { myRole.value = applyRoleResult(myRole.value, data, 'seer') }
const handleWsFoxResult = (data) => { myRole.value = applyRoleResult(myRole.value, data, 'fox') }
const handleWsControllerChanged = (data) => {
  if (data.seat === mySeat.value && data.controller) myController.value = data.controller
}

/* ============ action_received · 契约失败码轻量提示 ============
 * 稳定 code 由后端 action_pipeline.py 输出 · 见 docs/ws-action-transport-checklist.md T1
 * message 来自后端中文文案优先 · 字典仅作 fallback，避免 code 漏译成「行动被拒」 */
const _toast = useToast()
const ACTION_REJECT_LABELS = {
  // 待办 / 阶段
  no_pending_action: '当前没有待办行动',
  actor_not_waiting: '当前不是该座位的行动时机',
  action_type_mismatch: '行动类型与当前待办不匹配',
  stale_phase: '此阶段已推进 · 换阶段重试',
  duplicate_action: '本轮行动已提交',
  phase_mismatch: '行动类型与当前对局阶段不匹配',
  // 目标 / 载荷
  target_required: '该行动必须选择目标',
  target_not_allowed: '目标不在当前合法候选范围内',
  invalid_target: '目标座位格式无效',
  invalid_pair: '情侣座位必须是两个不同的有效座位',
  pair_required: '丘比特必须选择两个座位',
  use_heal_required: '女巫解药行动必须明确是否使用解药',
  content_required: '发言内容必须是字符串',
  allowed_voters_required: '替罪羊必须至少指定一个投票座位',
  invalid_payload: '行动 payload 必须是对象',
  // 座位 / 控制权
  actor_not_found: '行动座位不存在',
  actor_dead: '死亡玩家不能提交该行动',
  actor_not_human: '该座位当前不由真人控制',
  actor_not_ai: '真人控制的座位不能伪装成 AI 行动',
  actor_cannot_vote: '该座位当前没有投票权',
  role_not_allowed: '当前角色不能提交该行动',
  ability_unavailable: '当前技能不可用',
  // 对局状态
  game_paused: '对局暂停期间不能提交行动',
  game_ended: '对局已经结束',
  unsupported_action_source: '该行动来源尚未接入统一校验',
  unsupported_automatic_action: '该自动行动尚未接入统一校验',
  // 旧字典别名（历史 mock / 前端草稿；后端现用上方真实 code）
  wrong_actor: '当前不是该座位的行动时机',
  wrong_action_type: '行动类型与当前待办不匹配',
  missing_target: '该行动必须选择目标',
  cupid_invalid: '情侣座位必须是两个不同的有效座位',
  potion_missing: '女巫解药行动必须明确是否使用解药',
}
const handleWsActionReceived = (data) => {
  if (import.meta.env.DEV && window.__gp) window.__gp.lastActionReceived = data
  if (!data || data.success !== false) return
  const label = data.message || ACTION_REJECT_LABELS[data.code] || '行动被拒'
  const suffix = data.code ? ` · ${data.code}` : ''
  _toast.error(`${label}${suffix}`)
}
const handleWsTaskError = () => {
  gameState.value = { ...gameState.value, task_failed: true, current_action_role: null, current_action_message: null }
  pendingAction.value = null
}

/* ============ 观战轮询 ============
 * 旁观者(无席位)没有 WS 通道 —— 每 2.5s 拉一次公开状态与增量日志,
 * 让观战局也能实时看戏。有席位时不启用。 */
let observerPoll = null
let observerBusy = false // 上一轮未返回时跳过本轮,否则同 offset 拉两次日志会重复
async function refreshObserver() {
  if (observerBusy) return
  observerBusy = true
  try {
    const [stRes, lgRes] = await Promise.all([
      gameApi.getStatus(gameId.value),
      gameApi.getLog(gameId.value, gameLogs.value.length, 200),
    ])
    const st = stRes.data || {}
    gameState.value = { ...gameState.value, ...st }
    const fresh = lgRes.data?.logs || []
    if (fresh.length) {
      gameLogs.value = [...gameLogs.value, ...fresh]
      const speech = [...fresh].reverse().find(l => ['speech', 'last_words'].includes(l.type))
      if (speech) latestSpeaker.value = speech.seat
      applyVoteSnapshot(gameLogs.value, st.day_count, st.day_summary, currentVotes, voteCounts)
      scrollLogToBottom(logContainer)
    }
    if (Array.isArray(st.alive_seats)) {
      players.value = players.value.map(p => ({ ...p, alive: st.alive_seats.includes(p.seat) }))
    }
    if (st.winner && observerPoll) {
      clearInterval(observerPoll)
      observerPoll = null
    }
  } catch (_) {
    /* 后端短暂不可达时静默,下一轮再试 */
  } finally {
    observerBusy = false
  }
}

watch(
  () => pendingAction.value?.action_type,
  () => {
    selectedTarget.value = null
    selectedPair.value = []
  },
)

onMounted(async () => {
  try {
    const initialContext = await fetchInitialPlayerContext(gameApi, gameId.value, seatFromRoute.value)
    deathTakeoverDismissed.value = getDeathStayChoice(gameId.value, initialContext.mySeat)
    players.value = initialContext.players
    totalPlayers.value = initialContext.players.length
    mySeat.value = initialContext.mySeat
    myRole.value = initialContext.myRole
    availableHumanSeats.value = initialContext.humanSeats || []
    if (mySeat.value && !seatFromRoute.value) {
      router.replace(`/game/${gameId.value}/${mySeat.value}`)
    }
  } catch (error) {
    console.error('加载初始状态失败:', error)
  }

  if (mySeat.value) {
    gameWs = new GameWebSocket(gameId.value, mySeat.value, {
      onConnected: handleWsConnected,
      onState: handleWsState,
      onActionRequired: handleWsActionRequired,
      onRole: handleWsRole,
      onLoverInfo: handleWsLoverInfo,
      onPrivateRoleUpdate: handleWsPrivateRoleUpdate,
      onSeerResult: handleWsSeerResult,
      onFoxResult: handleWsFoxResult,
      onControllerChanged: handleWsControllerChanged,
      onActionReceived: handleWsActionReceived,
      onTaskError: handleWsTaskError,
      onDisconnect: () => { wsConnected.value = false },
      // 握手失败（对局不存在 / 座位凭据无效）禁重连后给一句提示 · docs/ws-reconnect-checklist.md
      onTerminalError: (data) => {
        const msg = (data && data.message) ? String(data.message) : '实时通道无法建立'
        _toast.error(msg)
      },
    })
    gameWs.connect()
    // dev-only QA hook · 见 docs/e2e-action-checklist.md · prod build 里 import.meta.env.DEV=false 自动脱掉
    if (import.meta.env.DEV) {
      window.__gp = {
        get pending() { return pendingAction.value },
        get gameState() { return gameState.value },
        get mySeat() { return mySeat.value },
        get gameId() { return gameId.value },
        get gameWs() { return gameWs },
        get rawSocket() { return gameWs?.ws },
        sendRaw: (opts) => gameWs?.sendAction(opts),
        lastActionReceived: null,
      }
    }
  } else {
    refreshObserver()
    observerPoll = setInterval(refreshObserver, 2500)
  }

  timerInterval = setInterval(() => {
    if (pendingAction.value && !gameState.value.paused && timer.value > 0) {
      timer.value--
    }
  }, 1000)
})

onUnmounted(() => {
  if (gameWs) gameWs.close()
  if (timerInterval) clearInterval(timerInterval)
  if (godModeRefreshInterval) clearInterval(godModeRefreshInterval)
  if (observerPoll) clearInterval(observerPoll)
})
</script>

<template>
  <div class="play" :class="{ 'is-night': isNight }">

    <!-- ============ 死后接管入口 · Phase C ============ -->
    <DeathTakeoverModal
      :visible="showDeathTakeoverModal"
      :game-id="gameId"
      :my-dead-seat="mySeat"
      :players="takeoverCandidatePlayers"
      :god-mode-enabled="godModeEnabled"
      @stay="onDeathStay"
      @confirm-takeover="onConfirmTakeover"
    />

    <!-- ============ 多真人选座 ============ -->
    <div v-if="showSeatPicker" class="veil veil-picker">
      <div class="modal">
        <div class="modal-head">
          <span class="mh-title">择 座 入 局</span>
          <span class="mh-latin">TAKE YOUR SEAT</span>
        </div>
        <p class="modal-note">本局有 {{ availableHumanSeats.length }} 个真人席位,各人在自己的浏览器中认领己座。</p>
        <div class="picker-grid">
          <button
            v-for="seat in availableHumanSeats"
            :key="seat"
            type="button"
            class="picker-seat"
            @click="pickHumanSeat(seat)"
          >座 {{ pad2(seat) }}</button>
        </div>
      </div>
    </div>

    <!-- ============ 角色宣告 ============ -->
    <transition name="announce">
      <div
        v-if="gameState.current_action_role && !gameState.task_failed && !isMyTurnAction && !gameState.winner"
        class="announce"
      >
        <img
          v-if="rolePortrait(gameState.current_action_role)"
          class="an-portrait"
          :src="rolePortrait(gameState.current_action_role)"
          alt=""
        />
        <div class="an-text">{{ gameState.current_action_message }}</div>
        <div class="an-rule"></div>
      </div>
    </transition>

    <!-- ============ 终局帷幕 ============ -->
    <div v-if="gameState.winner" class="veil veil-curtain">
      <div class="curtain" :class="wolfWinner ? 'is-wolf' : 'is-good'">
        <div class="ct-fleur">✦</div>
        <h2 class="ct-verdict">
          {{ gameState.winner === '手动终止' ? '本 局 终 止' : (wolfWinner ? '狼 阵 胜' : '民 阵 胜') }}
        </h2>
        <div class="ct-latin">
          {{ gameState.winner === '手动终止' ? 'CASE CLOSED' : (wolfWinner ? 'VICTORIA LUPORUM' : 'VICTORIA PAGI') }}
        </div>

        <div v-if="myPublicRoleEvents.length" class="ct-block">
          <div class="ctb-label">我 的 关 键 事 件</div>
          <div v-for="(event, index) in myPublicRoleEvents" :key="`${index}-${event}`" class="ctb-row">
            <div class="ctb-main">{{ event }}</div>
            <div v-if="explainPublicEvent(event)" class="ctb-sub">{{ explainPublicEvent(event) }}</div>
          </div>
        </div>

        <button v-if="!showAfterlife" type="button" class="btn btn-ghost" @click="loadAfterlifeReview">
          冥 界 复 盘
        </button>
        <div v-else-if="phantomActions.length" class="ct-block">
          <div class="ctb-label">冥 界 复 盘 · 若 他 们 未 死</div>
          <div v-for="(action, index) in phantomActions" :key="index" class="ctb-row">
            <div class="ctb-sub">第 {{ action.night }} 夜 · {{ action.role }} · 座 {{ pad2(action.seat) }}</div>
            <div class="ctb-main">{{ action.decision }}</div>
          </div>
        </div>
        <div v-else class="ct-empty">本局没有冥界记录 —— 无人含冤于夜。</div>

        <div class="ct-actions">
          <router-link :to="`/history/${gameId}`" class="btn btn-primary">翻阅本局卷宗</router-link>
          <router-link to="/" class="btn btn-ghost">回 首 页</router-link>
        </div>
      </div>
    </div>

    <!-- ============ 上帝密钥 ============ -->
    <div v-if="showGodModeModal" class="veil">
      <div class="modal">
        <div class="modal-head">
          <span class="mh-title">上 帝 之 眼</span>
          <span class="mh-latin">DEUS VIDET</span>
        </div>
        <p class="modal-note">持钥者可透视全部身份与夜间决策。密钥纯本地校验。</p>
        <input
          type="password"
          v-model="godModePassword"
          placeholder="输入密钥 …"
          class="input"
          @keyup.enter="verifyGodModePassword"
        />
        <div class="modal-actions">
          <button type="button" class="btn btn-ghost" @click="showGodModeModal = false; godModePassword = ''">作罢</button>
          <button type="button" class="btn btn-primary" @click="verifyGodModePassword">启 封</button>
        </div>
      </div>
    </div>

    <!-- ============ 左 · 实录 ============ -->
    <aside class="log-col" :class="{ 'is-open': logOpen }">
      <div class="log-head">
        <span class="ws-dot" :class="{ 'is-on': wsConnected }"></span>
        <span class="lh-title">实 录</span>
        <span v-if="godModeActive" class="lh-god">上帝之眼 · 已启</span>
        <button type="button" class="lh-close" @click="logOpen = false" aria-label="收起实录">×</button>
      </div>
      <div class="log-list" ref="logContainer">
        <template v-for="(log, index) in displayLogs" :key="index">
          <div v-if="log.type === 'phase'" class="ll-phase">
            <span class="llp-rule"></span>
            <span class="llp-text">{{ log.content }}</span>
            <span class="llp-rule"></span>
          </div>
          <div
            v-else
            class="ll-row"
            :class="{
              'is-blood': ['death', 'eliminate', 'wolf_king', 'hunter_shot'].includes(log.type),
              'is-gold': ['end', 'reveal'].includes(log.type),
              'is-night': log.is_public === false,
              'is-vote': log.type === 'vote',
            }"
          >
            <span class="llr-seat">{{ log.seat ? pad2(log.seat) : '—' }}</span>
            <span class="llr-content">
              <strong v-if="log.type === 'last_words'">遗言 · </strong>
              {{ log.content }}
              <span
                v-if="['speech', 'last_words'].includes(log.type) && log.meta && log.meta.degraded === true"
                class="deg-badge"
                title="模型输出不可用，本条为安全模板兜底"
              >AI 降级 · 临时模板</span>
            </span>
          </div>
        </template>
        <div v-if="!displayLogs.length" class="ll-empty">月尚未升起,卷上无字。</div>
      </div>
    </aside>

    <!-- 窄屏实录开关 -->
    <button
      v-if="!logOpen"
      type="button"
      class="log-toggle"
      @click="logOpen = true"
    >实<br>录</button>

    <!-- ============ 中 · 圆桌 ============ -->
    <main class="stage">
      <div class="night-veil" aria-hidden="true"></div>

      <!-- 相位天幕 -->
      <div class="phase-band">
        <div class="pb-left">
          <span class="pb-moon" aria-hidden="true">{{ isNight ? '●' : '◐' }}</span>
          <span class="pb-count">{{ isNight ? `第 ${gameState.night_count || gameState.day_count || 1} 夜` : `第 ${gameState.day_count || 1} 天` }}</span>
          <span class="pb-sep">·</span>
          <span class="pb-phase">{{ phaseText }}</span>
          <span v-if="gameState.paused" class="pb-paused">已 暂 停</span>
        </div>
        <div class="pb-rule"></div>
        <div class="pb-right">
          <span v-if="pendingAction" class="pb-timer">{{ formatCountdown(timer) }}</span>
          <button
            v-if="isSelfDead && deathTakeoverDismissed && !isTakeoverActive && !gameState.winner"
            type="button" class="pb-btn" @click="reopenDeathTakeover"
          >接 管 AI</button>
          <span v-if="isTakeoverActive" class="pb-takeover">
            接 管 中 · 座 {{ pad2(mySeat) }}
            <button type="button" class="pb-release" :disabled="takeoverBusy" @click="releaseSeat">松 手</button>
          </span>
          <button v-if="godModeEnabled" type="button" class="pb-btn" :class="{ 'is-god': godModeActive }" @click="toggleGodMode">
            {{ godModeActive ? '闭 眼' : '上 帝' }}
          </button>
          <button
            v-if="gameState.phase !== 'ended' && gameState.phase !== 'waiting'"
            type="button" class="pb-btn" @click="togglePause"
          >{{ gameState.paused ? '继 续' : '暂 停' }}</button>
          <button
            v-if="gameState.phase !== 'ended' && gameState.phase !== 'waiting'"
            type="button" class="pb-btn is-danger" @click="terminateGame"
          >终 止</button>
        </div>
      </div>

      <div v-if="gameState.task_failed && gameState.phase !== 'ended'" class="fault-banner" role="alert">
        <span>对局流程异常中断，本局不会自动继续。请终止本局并反馈问题。</span>
        <button type="button" class="fault-action" @click="terminateGame">终止本局</button>
      </div>

      <!-- 圆桌 -->
      <div class="arena-wrap">
        <div class="arena">
          <!-- 投票连线 -->
          <svg
            v-if="gameState.phase === 'vote' && Object.keys(currentVotes).length > 0"
            class="vote-web" viewBox="0 0 100 100" aria-hidden="true"
          >
            <defs>
              <marker id="voteArrow" markerWidth="6" markerHeight="4" refX="5" refY="2" orient="auto">
                <polygon points="0 0, 6 2, 0 4" fill="var(--color-moonlight-dim)" fill-opacity="0.5" />
              </marker>
            </defs>
            <line
              v-for="(target, voter) in currentVotes"
              :key="`vote-${voter}-${target}`"
              v-bind="voteLine(voter, target)"
              class="vote-line"
              marker-end="url(#voteArrow)"
            />
          </svg>

          <!-- 座位 -->
          <button
            v-for="player in players"
            :key="player.seat"
            type="button"
            class="seat-node"
            :class="seatClasses(player)"
            :style="getPlayerPosition(player)"
            @click="selectTarget(player)"
          >
            <span
              v-if="gameState.phase === 'vote' && voteCounts[player.seat]"
              class="sn-badge"
            >{{ voteCounts[player.seat] }}</span>
            <span class="sn-disc">
              <img v-if="seatPortrait(player)" :src="seatPortrait(player)" alt="" />
              <span v-else class="sn-num">{{ pad2(player.seat) }}</span>
            </span>
            <span class="sn-label">
              <template v-if="!player.alive">殁</template>
              <template v-else-if="player.seat === mySeat">你 · {{ pad2(player.seat) }}</template>
              <template v-else>座 {{ pad2(player.seat) }}</template>
            </span>
          </button>

          <!-- 桌心 -->
          <div class="arena-center">
            <!-- 待开局 -->
            <template v-if="gameState.phase === 'waiting'">
              <div class="ac-moon" aria-hidden="true">◐</div>
              <div class="ac-title">众 座 已 定</div>
              <button type="button" class="btn btn-primary" @click="startGame">月 出 开 局</button>
            </template>

            <!-- 夜 -->
            <template v-else-if="isNight">
              <div class="ac-moon is-blood" aria-hidden="true">●</div>
              <div class="ac-title">天 黑 请 闭 眼</div>
              <div class="ac-sub">NOX · 第 {{ gameState.night_count || gameState.day_count || 1 }} 夜</div>
            </template>

            <!-- 投票 -->
            <template v-else-if="gameState.phase === 'vote'">
              <div class="ac-label">当 前 票 数</div>
              <div class="ac-votes" v-if="liveVoteEntries.length">
                <div v-for="v in liveVoteEntries" :key="v.seat" class="acv-row">
                  <span class="acv-seat">座 {{ pad2(v.seat) }}</span>
                  <span class="acv-count">{{ v.count }} 票</span>
                </div>
              </div>
              <div v-else class="ac-sub">举 手 未 落</div>
            </template>

            <!-- 白昼发言 -->
            <template v-else-if="lastSpeech">
              <div class="ac-label">
                座 {{ pad2(lastSpeech.seat) }} 发 言
                <span
                  v-if="lastSpeech.meta && lastSpeech.meta.degraded === true"
                  class="deg-badge"
                  title="模型输出不可用，本条为安全模板兜底"
                >AI 降级 · 临时模板</span>
              </div>
              <p class="ac-speech">{{ lastSpeech.content }}</p>
            </template>
            <template v-else>
              <div class="ac-moon" aria-hidden="true">◐</div>
              <div class="ac-sub">静 待 陈 词</div>
            </template>
          </div>
        </div>
      </div>
    </main>

    <!-- ============ 右 · 案卷 ============ -->
    <aside class="case-col">
      <!-- 我的身份 -->
      <section class="cc-block" v-if="myRole">
        <div class="cc-head">
          <span class="cch-title">我 的 身 份</span>
          <span class="cch-latin">{{ campKind(myRole.camp) === 'wolf' ? 'LUPUS' : 'FIDELIS' }}</span>
        </div>
        <div class="identity">
          <img
            v-if="rolePortrait(myRole.role)"
            class="id-portrait"
            :src="rolePortrait(myRole.role)"
            :alt="myRole.role"
          />
          <div class="id-text">
            <div class="id-name">{{ myRole.role }}</div>
            <div class="id-camp" :class="`is-${campKind(myRole.camp)}`">{{ myRole.camp }}</div>
          </div>
          <div class="id-glyph" :class="`is-${campKind(myRole.camp)}`">{{ roleGlyph(myRole.role) }}</div>
        </div>
        <IdentityNotes :my-role="myRole" />
      </section>
      <section class="cc-block" v-else>
        <div class="cc-head">
          <span class="cch-title">旁 观 者</span>
          <span class="cch-latin">SPECTATOR</span>
        </div>
        <p class="cc-note">月下无席,静观审判。智者们不知道你在看。</p>
      </section>

      <!-- 公开局势 -->
      <section class="cc-block">
        <div class="cc-head">
          <span class="cch-title">公 开 局 势</span>
          <span class="cch-latin">第 {{ displayDaySummary.day || gameState.day_count }} 天</span>
        </div>

        <div class="sit-group">
          <div class="sit-label">身 份 跳 法</div>
          <div v-if="claimEntries.length" class="sit-chips">
            <span v-for="entry in claimEntries" :key="entry.role" class="sit-chip is-gold">
              跳{{ entry.role }} · 座 {{ entry.seatsText }}
            </span>
          </div>
          <div v-else class="sit-empty">暂无人跳明身份</div>
        </div>

        <div class="sit-group">
          <div class="sit-label">票 型</div>
          <div v-if="voteCountEntries.length" class="sit-chips">
            <span v-for="entry in voteCountEntries" :key="entry.seat" class="sit-chip is-blood">
              座 {{ pad2(entry.seat) }} · {{ entry.count }} 票
            </span>
          </div>
          <div v-else class="sit-empty">尚无公开投票</div>
        </div>

        <div class="sit-group">
          <div class="sit-label">压 力 榜</div>
          <div v-if="pressureBoard.length" class="pressure">
            <div v-for="item in pressureBoard" :key="item.seat" class="pr-row">
              <span class="pr-seat">座 {{ pad2(item.seat) }}</span>
              <span v-if="item.claimed_role" class="pr-claim">跳{{ item.claimed_role }}</span>
              <span class="pr-meta">点名 {{ item.mentions }} · 票 {{ item.votes }}</span>
            </div>
          </div>
          <div v-else class="sit-empty">暂无压力数据</div>
        </div>

        <div class="sit-group">
          <div class="sit-label">关 键 事 件</div>
          <div v-if="publicRoleEvents.length" class="events">
            <div v-for="(event, index) in publicRoleEvents" :key="`${index}-${event}`" class="ev-row">
              <div class="ev-main">{{ event }}</div>
              <div v-if="explainPublicEvent(event)" class="ev-sub">{{ explainPublicEvent(event) }}</div>
            </div>
          </div>
          <div v-else class="sit-empty">暂无关键角色事件</div>
        </div>
      </section>

      <!-- 行动面板 -->
      <section class="cc-block cc-action">
        <div class="cc-head">
          <span class="cch-title">行 动</span>
          <span v-if="isMyTurnAction" class="cch-latin is-live">轮 到 你 · {{ formatCountdown(timer) }}</span>
        </div>

        <template v-if="isMyTurnAction">
          <p class="act-message">{{ pendingAction.message }}</p>

          <!-- 发言 -->
          <div v-if="['speech', 'last_words'].includes(pendingAction.action_type)" class="act-form">
            <textarea
              v-model="speechInput"
              :placeholder="pendingAction.action_type === 'last_words' ? '留下遗言 …' : '陈词 …'"
              class="speech-input"
            ></textarea>
            <button type="button" class="btn btn-primary act-cta" @click="submitSpeech">{{ pendingAction.action_type === 'last_words' ? '留 下 遗 言' : '呈 上 发 言' }}</button>

            <div v-if="pendingAction.options?.can_self_explode" class="explode">
              <div class="ex-title">白狼王 · 自爆</div>
              <p class="ex-note">自爆立刻带走选定玩家,白天提前结束直入夜晚。慎用。</p>
              <select v-model.number="selectedExplodeTarget" class="input">
                <option :value="null">— 选择带走目标 —</option>
                <option
                  v-for="seat in (pendingAction.options.self_explode_candidates || [])"
                  :key="`explode-${seat}`" :value="seat"
                >座 {{ pad2(seat) }}</option>
              </select>
              <button
                type="button" class="btn btn-blood act-cta"
                :disabled="!selectedExplodeTarget"
                @click="submitWhiteWolfExplode"
              >自 爆 带 走 {{ selectedExplodeTarget ? '座 ' + pad2(selectedExplodeTarget) : '…' }}</button>
            </div>
          </div>

          <!-- 丘比特双选 -->
          <div v-else-if="pendingAction.action_type === 'cupid'" class="act-form">
            <p class="act-hint">在圆桌上点选两席,结为情侣。</p>
            <div class="act-picked">
              已选:<template v-if="selectedPair.length">{{ selectedPair.map(s => `座 ${pad2(s)}`).join(' 与 ') }}</template>
              <span v-else class="ap-none">未选</span>
            </div>
            <button
              type="button" class="btn btn-primary act-cta"
              :disabled="selectedPair.length !== 2"
              @click="submitCupidPair"
            >结 下 情 缘</button>
          </div>

          <!-- 通用单选目标 -->
          <div v-else-if="needsTargetSelection" class="act-form">
            <p class="act-hint">在圆桌上点选目标座位。</p>
            <div class="act-picked">
              已选:<template v-if="selectedTarget">座 {{ pad2(selectedTarget) }}</template>
              <span v-else class="ap-none">未选</span>
            </div>
            <button
              type="button" class="btn btn-primary act-cta"
              :disabled="!selectedTarget"
              @click="submitTargetAction"
            >确 认</button>
            <button v-if="canSkip" type="button" class="btn btn-ghost act-cta" @click="submitSkip">按 兵 不 动</button>
          </div>

          <!-- 替罪羊指定投票权 -->
          <div v-else-if="pendingAction.action_type === 'scapegoat'" class="act-form">
            <p class="act-hint">指定明日仍保有投票权的席位(可多选)。</p>
            <div class="scape-grid">
              <button
                v-for="seat in pendingAction.options.candidates || []"
                :key="`scapegoat-${seat}`"
                type="button"
                class="scape-seat"
                :class="{ 'is-on': selectedAllowedVoters.includes(seat) }"
                @click="toggleAllowedVoter(seat)"
              >座 {{ pad2(seat) }}</button>
            </div>
            <button
              type="button" class="btn btn-primary act-cta"
              :disabled="selectedAllowedVoters.length === 0"
              @click="submitScapegoatChoice"
            >确 认 名 单</button>
          </div>

          <!-- 女巫解药 -->
          <div v-else-if="pendingAction.action_type === 'witch_heal'" class="act-form">
            <p class="act-hint">今夜 座 {{ pad2(pendingAction.options.victim) }} 被刀。</p>
            <div class="act-duo">
              <button type="button" class="btn btn-primary" @click="submitWitchHeal(true)">用 解 药</button>
              <button type="button" class="btn btn-ghost" @click="submitWitchHeal(false)">见 死 不 救</button>
            </div>
          </div>

          <!-- 猎人 / 狼王 开枪 -->
          <div v-else-if="['hunter', 'wolf_king'].includes(pendingAction.action_type)" class="act-form">
            <p class="act-hint">{{ pendingAction.action_type === 'hunter' ? '猎人临终,可开枪带走一人。' : '狼王出局,可开枪带走一人。' }}</p>
            <div class="act-picked">
              已选:<template v-if="selectedTarget">座 {{ pad2(selectedTarget) }}</template>
              <span v-else class="ap-none">未选</span>
            </div>
            <button
              type="button" class="btn btn-blood act-cta"
              :disabled="!selectedTarget"
              @click="submitTargetAction"
            >开 枪</button>
            <button type="button" class="btn btn-ghost act-cta" @click="submitSkip">收 枪 入 土</button>
          </div>
        </template>

        <div v-else-if="gameState.waiting_for_human" class="act-wait">
          <span class="aw-fleur">✦</span>
          等待 座 {{ pad2(gameState.waiting_for_human) }} 行动 …
        </div>
        <div v-else class="act-wait">
          <span class="aw-fleur">✦</span>
          静观局势 · 月照圆桌
        </div>
      </section>
    </aside>

  </div>
</template>

<style scoped>
/* ============ 三栏骨架:应用式定高,各栏内滚 ============ */
.play {
  display: flex;
  height: calc(100vh - 72px);
  overflow: hidden;
  position: relative;
}

/* ============ 左 · 实录 ============ */
.log-col {
  width: 288px;
  flex-shrink: 0;
  display: flex;
  flex-direction: column;
  border-right: var(--border-hair) solid var(--color-border);
  background: var(--color-surface-3);
  min-height: 0;
}
.log-head {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  padding: var(--space-4) var(--space-5);
  border-bottom: var(--border-hair) solid var(--color-border);
  flex-shrink: 0;
}
.ws-dot {
  width: 7px;
  height: 7px;
  background: var(--color-blood);
  flex-shrink: 0;
}
.ws-dot.is-on { background: var(--color-success); }
.lh-title {
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: var(--text-base);
  letter-spacing: var(--tracking-wider);
  color: var(--color-text);
}
.lh-god {
  font-family: var(--font-mono);
  font-size: 9px;
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-gold);
  margin-left: auto;
}
.lh-close {
  display: none;
  margin-left: auto;
  color: var(--color-text-muted);
  font-size: var(--text-lg);
  line-height: 1;
}
.lh-god + .lh-close { margin-left: var(--space-3); }

.log-list {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: var(--space-3) var(--space-4) var(--space-5);
}
.ll-phase {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  padding: var(--space-4) 0 var(--space-2);
}
.llp-rule { flex: 1; height: 1px; background: var(--color-border-strong); }
.llp-text {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-xs);
  letter-spacing: var(--tracking-wider);
  color: var(--color-gold);
  white-space: nowrap;
}
.ll-row {
  display: grid;
  grid-template-columns: 26px minmax(0, 1fr);
  gap: var(--space-3);
  padding: var(--space-2) var(--space-2);
  align-items: baseline;
}
.ll-row:nth-child(even) { background: var(--color-surface-2); }
.llr-seat {
  font-family: var(--font-mono);
  font-size: 9px;
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text-muted);
}
.llr-content {
  font-family: var(--font-sans);
  font-size: var(--text-sm);
  line-height: var(--leading-normal);
  color: var(--color-text-2);
  overflow-wrap: break-word;
}
/* AI 发言降级徽标 · chat #0050 · 不展示 degraded_reason / 上游错误 */
.deg-badge {
  display: inline-block;
  margin-left: var(--space-2);
  padding: 1px 6px;
  vertical-align: middle;
  font-family: var(--font-mono);
  font-size: 9px;
  letter-spacing: var(--tracking-mono-sm);
  line-height: 1.4;
  color: var(--color-text-muted);
  background: var(--color-surface-2);
  border: var(--border-hair) solid var(--color-border);
  border-radius: 2px;
  white-space: nowrap;
}
.ac-label .deg-badge {
  margin-left: var(--space-3);
  color: var(--color-gold-dim, var(--color-text-muted));
}
.ll-row.is-blood .llr-content { color: var(--color-blood-hover); }
.ll-row.is-gold  .llr-content { color: var(--color-gold); }
.ll-row.is-vote  .llr-content { color: var(--color-text-muted); font-size: var(--text-xs); }
.ll-row.is-night .llr-content { color: var(--color-gold-dim); }
.ll-empty {
  padding: var(--space-8) 0;
  text-align: center;
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  color: var(--color-text-muted);
}

/* 窄屏抽屉开关 */
.log-toggle {
  display: none;
  position: fixed;
  left: 0;
  top: 50%;
  transform: translateY(-50%);
  z-index: 60;
  padding: var(--space-4) var(--space-2);
  background: var(--color-surface-1);
  border: var(--border-hair) solid var(--color-border-strong);
  border-left: none;
  color: var(--color-gold);
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  letter-spacing: var(--tracking-wider);
  line-height: 1.6;
}

/* ============ 中 · 圆桌舞台 ============ */
.stage {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  position: relative;
  overflow: hidden;
}
.night-veil {
  position: absolute;
  inset: 0;
  pointer-events: none;
  z-index: 1;
  opacity: 0;
  transition: opacity 1.2s var(--ease-in-out);
  background:
    radial-gradient(ellipse 80% 60% at 50% -10%, rgba(139, 30, 26, 0.16) 0%, transparent 60%),
    rgba(5, 4, 3, 0.5);
}
.play.is-night .night-veil { opacity: 1; }

.phase-band {
  display: flex;
  align-items: center;
  gap: var(--space-5);
  padding: var(--space-3) var(--space-6);
  border-bottom: var(--border-hair) solid var(--color-border);
  position: relative;
  z-index: 2;
  flex-shrink: 0;
}
.fault-banner {
  position: relative;
  z-index: 3;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-4);
  padding: var(--space-3) var(--space-6);
  color: var(--color-text);
  background: var(--color-surface-1);
  border-bottom: 2px solid var(--color-blood-hover);
  font-size: var(--text-sm);
  line-height: 1.5;
}
.fault-action {
  flex-shrink: 0;
  border: var(--border-hair) solid var(--color-border-strong);
  background: transparent;
  color: var(--color-gold);
  padding: var(--space-2) var(--space-3);
  cursor: pointer;
}
.fault-action:hover { background: var(--color-surface-2); }
.pb-left {
  display: flex;
  align-items: baseline;
  gap: var(--space-3);
}
.pb-moon { color: var(--color-gold); font-size: var(--text-sm); }
.play.is-night .pb-moon { color: var(--color-blood-hover); }
.pb-count {
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: var(--text-md);
  letter-spacing: var(--tracking-wider);
  color: var(--color-text);
}
.pb-sep { color: var(--color-border-strong); }
.pb-phase {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  letter-spacing: var(--tracking-wider);
  color: var(--color-text-2);
}
.pb-paused {
  font-family: var(--font-mono);
  font-size: 9px;
  letter-spacing: var(--tracking-mono-md);
  color: var(--color-gold);
  border: var(--border-hair) solid var(--color-gold-dim);
  padding: 2px 6px;
}
.pb-rule { flex: 1; height: 1px; background: var(--color-border); }
.pb-right {
  display: flex;
  align-items: center;
  gap: var(--space-3);
}
.pb-timer {
  font-family: var(--font-mono);
  font-size: var(--text-md);
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-gold);
}
.pb-btn {
  padding: var(--space-2) var(--space-4);
  background: var(--color-surface-2);
  color: var(--color-text-2);
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  letter-spacing: var(--tracking-wider);
  transition: all var(--duration-fast) var(--ease-out);
}
.pb-btn:hover { background: var(--color-surface-1); color: var(--color-text); }
.pb-btn.is-god { color: var(--color-gold); }
.pb-btn.is-danger:hover { color: var(--color-blood-hover); }

.pb-takeover {
  display: inline-flex;
  align-items: center;
  gap: var(--space-3);
  padding: var(--space-2) var(--space-3);
  background: var(--color-surface-2);
  box-shadow: inset 0 -2px 0 var(--color-gold);
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  color: var(--color-gold);
  letter-spacing: 0.18em;
}
.pb-release {
  padding: 2px var(--space-3);
  background: transparent;
  border: 1px solid var(--color-gold-dim);
  color: var(--color-gold);
  font-family: var(--font-serif-cjk);
  font-size: var(--text-xs);
  letter-spacing: 0.16em;
  cursor: pointer;
  transition: background 120ms ease, color 120ms ease;
}
.pb-release:hover { background: var(--color-gold); color: var(--color-surface-1); }
.pb-release:disabled { opacity: 0.4; cursor: not-allowed; }

.arena-wrap {
  flex: 1;
  min-height: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: var(--space-8);
  position: relative;
  z-index: 2;
}
.arena {
  position: relative;
  width: min(100%, calc(100vh - 240px), 680px);
  aspect-ratio: 1 / 1;
}
/* 桌面轮廓:两圈发丝圆环 */
.arena::before,
.arena::after {
  content: '';
  position: absolute;
  border-radius: 50%;
  border: var(--border-hair) solid var(--color-border);
  pointer-events: none;
}
.arena::before { inset: 8%; }
.arena::after  { inset: 26%; border-color: var(--color-border-strong); opacity: 0.6; }

.vote-web {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  pointer-events: none;
  z-index: 3;
}
.vote-line {
  stroke: var(--color-moonlight-dim);
  stroke-width: 0.35;
  stroke-dasharray: 3 8;
  opacity: 0.4;
}

/* 座位 */
.seat-node {
  position: absolute;
  transform: translate(-50%, -50%);
  z-index: 4;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: var(--space-2);
}
.sn-disc {
  width: 62px;
  height: 62px;
  border-radius: 50%;
  background: var(--color-surface-2);
  border: var(--border-hair) solid var(--color-border-strong);
  display: flex;
  align-items: center;
  justify-content: center;
  overflow: hidden;
  transition: box-shadow var(--duration-fast) var(--ease-out),
              transform var(--duration-fast) var(--ease-out),
              border-color var(--duration-fast) var(--ease-out);
}
.sn-disc img { width: 100%; height: 100%; object-fit: cover; }
.sn-num {
  font-family: var(--font-serif-latin);
  font-weight: 500;
  font-size: var(--text-xl);
  color: var(--color-text-2);
}
.seat-node:hover .sn-disc { border-color: var(--color-gold-dim); }

.seat-node.is-me .sn-disc { border-color: var(--color-gold); }
.seat-node.is-speaking .sn-disc {
  border-color: var(--color-gold);
  box-shadow: 0 0 18px rgba(201, 162, 74, 0.45);
}
.seat-node.is-selected .sn-disc {
  border-color: var(--color-gold);
  box-shadow: 0 0 0 2px var(--color-gold), 0 0 22px rgba(201, 162, 74, 0.4);
  transform: scale(1.08);
}
.seat-node.is-paired .sn-disc {
  border-color: var(--color-blood-hover);
  box-shadow: 0 0 0 2px var(--color-blood-hover), 0 0 22px rgba(165, 50, 42, 0.4);
  transform: scale(1.08);
}
@keyframes waitPulse {
  0%, 100% { box-shadow: 0 0 0 2px var(--color-blood), 0 0 14px rgba(165, 50, 42, 0.3); }
  50%      { box-shadow: 0 0 0 2px var(--color-blood-hover), 0 0 26px rgba(165, 50, 42, 0.6); }
}
.seat-node.is-waiting .sn-disc {
  border-color: var(--color-blood-hover);
  animation: waitPulse 1.6s ease-in-out infinite;
}
.seat-node.is-dead .sn-disc {
  filter: grayscale(1) brightness(0.55);
  border-color: var(--color-border);
}
.seat-node.is-dead .sn-num { color: var(--color-text-dim); }

/* 上帝/己知阵营描边 */
.seat-node.camp-wolf .sn-disc { border-color: var(--color-blood); }
.seat-node.camp-mid  .sn-disc { border-color: var(--color-gold-dim); }

.sn-badge {
  position: absolute;
  top: -6px;
  right: -4px;
  z-index: 5;
  min-width: 20px;
  height: 20px;
  padding: 0 4px;
  background: var(--color-blood);
  color: var(--color-text);
  font-family: var(--font-mono);
  font-size: 11px;
  display: flex;
  align-items: center;
  justify-content: center;
}
.sn-label {
  font-family: var(--font-mono);
  font-size: 9px;
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text-muted);
  white-space: nowrap;
}
.seat-node.is-me .sn-label { color: var(--color-gold); }
.seat-node.is-dead .sn-label { color: var(--color-blood); }

/* 桌心 */
.arena-center {
  position: absolute;
  left: 50%;
  top: 50%;
  transform: translate(-50%, -50%);
  width: 40%;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: var(--space-3);
  text-align: center;
  z-index: 2;
}
.ac-moon {
  font-size: var(--text-3xl);
  color: var(--color-gold);
  line-height: 1;
}
.ac-moon.is-blood {
  color: var(--color-blood);
  text-shadow: 0 0 34px rgba(139, 30, 26, 0.8);
}
.ac-title {
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: var(--text-xl);
  letter-spacing: var(--tracking-widest);
  color: var(--color-text);
}
.ac-sub, .ac-label {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-md);
  color: var(--color-text-muted);
}
.ac-label { color: var(--color-gold); }
.ac-speech {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-md);
  line-height: var(--leading-relaxed);
  color: var(--color-text-2);
  display: -webkit-box;
  -webkit-line-clamp: 4;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.ac-votes { display: flex; flex-direction: column; gap: var(--space-2); width: 100%; }
.acv-row {
  display: flex;
  justify-content: space-between;
  font-family: var(--font-mono);
  font-size: var(--text-sm);
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text-2);
  padding: var(--space-1) var(--space-3);
  background: var(--color-surface-2);
}
.acv-count { color: var(--color-blood-hover); }

/* ============ 右 · 案卷 ============ */
.case-col {
  width: 316px;
  flex-shrink: 0;
  border-left: var(--border-hair) solid var(--color-border);
  background: var(--color-surface-3);
  overflow-y: auto;
  min-height: 0;
  display: flex;
  flex-direction: column;
}
.cc-block {
  padding: var(--space-5) var(--space-6);
  border-bottom: var(--border-hair) solid var(--color-border);
}
.cc-action { border-bottom: none; }
.cc-head {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  margin-bottom: var(--space-4);
}
.cch-title {
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: var(--text-base);
  letter-spacing: var(--tracking-wider);
  color: var(--color-text);
}
.cch-latin {
  font-family: var(--font-mono);
  font-size: 9px;
  letter-spacing: var(--tracking-mono-md);
  color: var(--color-gold);
}
.cch-latin.is-live { color: var(--color-blood-hover); }
.cc-note {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  line-height: var(--leading-relaxed);
  color: var(--color-text-muted);
}

/* 我的身份 */
.identity {
  display: flex;
  align-items: center;
  gap: var(--space-4);
}
.id-portrait {
  width: 58px;
  height: 58px;
  border-radius: 50%;
  object-fit: cover;
  border: var(--border-hair) solid var(--color-border-strong);
  flex-shrink: 0;
}
.id-text { flex: 1; min-width: 0; }
.id-name {
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: var(--text-lg);
  color: var(--color-text);
  letter-spacing: var(--tracking-wide);
}
.id-camp {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-sm);
}
.id-camp.is-wolf { color: var(--color-blood-hover); }
.id-camp.is-good { color: var(--color-text-2); }
.id-camp.is-mid  { color: var(--color-gold); }
.id-glyph {
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: var(--text-2xl);
  line-height: 1;
}
.id-glyph.is-wolf { color: var(--color-faction-wolf); text-shadow: 0 0 18px rgba(165,50,42,0.4); }
.id-glyph.is-good { color: var(--color-text-muted); }
.id-glyph.is-mid  { color: var(--color-faction-mid); }
/* 公开局势 */
.sit-group { margin-bottom: var(--space-4); }
.sit-group:last-child { margin-bottom: 0; }
.sit-label {
  font-family: var(--font-mono);
  font-size: 9px;
  letter-spacing: var(--tracking-mono-md);
  color: var(--color-text-muted);
  margin-bottom: var(--space-2);
}
.sit-chips { display: flex; flex-wrap: wrap; gap: var(--space-2); }
.sit-chip {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-sm);
  padding: 2px 8px;
  background: var(--color-surface-2);
}
.sit-chip.is-gold  { color: var(--color-gold); }
.sit-chip.is-blood { color: var(--color-blood-hover); }
.sit-empty {
  font-family: var(--font-sans);
  font-size: var(--text-xs);
  color: var(--color-text-dim);
}
.pressure { display: flex; flex-direction: column; gap: var(--space-1); }
.pr-row {
  display: flex;
  align-items: baseline;
  gap: var(--space-3);
  padding: var(--space-1) var(--space-3);
  background: var(--color-surface-2);
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-sm);
}
.pr-seat { color: var(--color-text-2); }
.pr-claim { color: var(--color-gold); }
.pr-meta { margin-left: auto; color: var(--color-text-muted); }
.events { display: flex; flex-direction: column; gap: var(--space-2); }
.ev-row { padding: var(--space-2) var(--space-3); background: var(--color-surface-2); }
.ev-main {
  font-family: var(--font-sans);
  font-size: var(--text-xs);
  color: var(--color-text-2);
  line-height: var(--leading-normal);
}
.ev-sub {
  font-family: var(--font-sans);
  font-size: 10px;
  color: var(--color-text-muted);
  margin-top: 2px;
}

/* 行动面板 */
.act-message {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-md);
  line-height: var(--leading-relaxed);
  color: var(--color-gold);
  margin-bottom: var(--space-4);
}
.act-form { display: flex; flex-direction: column; gap: var(--space-3); }
.act-hint {
  font-family: var(--font-sans);
  font-size: var(--text-xs);
  color: var(--color-text-muted);
  line-height: var(--leading-relaxed);
}
.act-picked {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  color: var(--color-text);
}
.ap-none { color: var(--color-text-dim); }
.speech-input {
  width: 100%;
  height: 110px;
  resize: none;
  padding: var(--space-3) var(--space-4);
  background: var(--color-surface-2);
  border: var(--border-hair) solid var(--color-border-strong);
  color: var(--color-text);
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  line-height: var(--leading-relaxed);
}
.speech-input:focus { border-color: var(--color-gold); outline: none; }
.input {
  padding: var(--space-3) var(--space-4);
  border: var(--border-hair) solid var(--color-border-strong);
  background: var(--color-surface-2);
  color: var(--color-text);
  font-family: var(--font-mono);
  font-size: var(--text-sm);
  letter-spacing: var(--tracking-mono-sm);
  width: 100%;
}
.input:focus { border-color: var(--color-gold); outline: none; }

.btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  padding: var(--space-3) var(--space-6);
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: var(--text-base);
  letter-spacing: var(--tracking-widest);
  text-decoration: none;
  transition: all var(--duration-fast) var(--ease-out);
}
.btn:disabled { opacity: 0.35; cursor: not-allowed; }
.btn-primary {
  background: var(--color-gold);
  color: var(--color-bg);
}
.btn-primary:hover:not(:disabled) { background: var(--color-blood); color: var(--color-text); }
.btn-blood {
  background: var(--color-blood);
  color: var(--color-text);
}
.btn-blood:hover:not(:disabled) {
  background: var(--color-blood-hover);
  box-shadow: 0 0 20px rgba(165, 50, 42, 0.4);
}
.btn-ghost {
  border: var(--border-hair) solid var(--color-border-strong);
  color: var(--color-text-2);
  background: transparent;
}
.btn-ghost:hover { border-color: var(--color-gold); color: var(--color-gold); }
.act-cta { width: 100%; }
.act-duo { display: flex; gap: var(--space-3); }
.act-duo .btn { flex: 1; }

.explode {
  margin-top: var(--space-3);
  padding: var(--space-4);
  background: var(--color-surface-2);
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
}
.ex-title {
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: var(--text-sm);
  color: var(--color-blood-hover);
  letter-spacing: var(--tracking-wider);
}
.ex-note {
  font-family: var(--font-sans);
  font-size: var(--text-xs);
  color: var(--color-text-muted);
  line-height: var(--leading-relaxed);
}

.scape-grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: var(--space-2);
}
.scape-seat {
  padding: var(--space-2) 0;
  background: var(--color-surface-2);
  color: var(--color-text-2);
  font-family: var(--font-mono);
  font-size: var(--text-xs);
  letter-spacing: var(--tracking-mono-sm);
  border-bottom: 2px solid transparent;
  transition: all var(--duration-fast) var(--ease-out);
}
.scape-seat.is-on {
  background: var(--color-surface-1);
  border-bottom-color: var(--color-gold);
  color: var(--color-gold);
}

.act-wait {
  padding: var(--space-6) 0;
  text-align: center;
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  letter-spacing: var(--tracking-wide);
  color: var(--color-text-muted);
}
.aw-fleur {
  display: block;
  color: var(--color-gold-dim);
  margin-bottom: var(--space-3);
}

/* ============ 遮罩层 ============ */
.veil {
  position: fixed;
  inset: 0;
  z-index: 120;
  display: flex;
  align-items: center;
  justify-content: center;
  background: rgba(5, 4, 3, 0.88);
  padding: var(--space-6);
}
.modal {
  width: 380px;
  max-width: 100%;
  background: var(--color-surface-1);
  border-top: 2px solid var(--color-gold);
  padding: var(--space-7) var(--space-7) var(--space-8);
  display: flex;
  flex-direction: column;
  gap: var(--space-5);
}
.modal-head {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
}
.mh-title {
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: var(--text-xl);
  letter-spacing: var(--tracking-wider);
  color: var(--color-text);
}
.mh-latin {
  font-family: var(--font-mono);
  font-size: 9px;
  letter-spacing: var(--tracking-mono-md);
  color: var(--color-gold);
}
.modal-note {
  font-family: var(--font-sans);
  font-size: var(--text-sm);
  color: var(--color-text-muted);
  line-height: var(--leading-relaxed);
}
.modal-actions { display: flex; gap: var(--space-3); }
.modal-actions .btn { flex: 1; }
.picker-grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: var(--space-3);
}
.picker-seat {
  padding: var(--space-4) 0;
  background: var(--color-surface-2);
  color: var(--color-text);
  font-family: var(--font-serif-cjk);
  font-size: var(--text-base);
  letter-spacing: var(--tracking-wider);
  border-bottom: 2px solid transparent;
  transition: all var(--duration-fast) var(--ease-out);
}
.picker-seat:hover {
  background: var(--color-surface-1);
  border-bottom-color: var(--color-gold);
  color: var(--color-gold);
}

/* 角色宣告 */
.announce {
  position: fixed;
  inset: 0;
  z-index: 90;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: var(--space-5);
  pointer-events: none;
  background: rgba(5, 4, 3, 0.66);
}
.an-portrait {
  width: 168px;
  height: 168px;
  border-radius: 50%;
  object-fit: cover;
  -webkit-mask-image: radial-gradient(circle at center, black 58%, transparent 98%);
  mask-image: radial-gradient(circle at center, black 58%, transparent 98%);
}
.an-text {
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: var(--text-2xl);
  letter-spacing: var(--tracking-widest);
  color: var(--color-text);
  text-shadow: 0 0 40px rgba(139, 30, 26, 0.6);
}
.an-rule {
  width: 120px;
  height: 1px;
  background: var(--color-gold);
  box-shadow: 0 0 14px rgba(201, 162, 74, 0.6);
}
.announce-enter-active { transition: opacity var(--duration-slow) var(--ease-out); }
.announce-leave-active { transition: opacity var(--duration-normal) var(--ease-out); }
.announce-enter-from, .announce-leave-to { opacity: 0; }

/* 终局帷幕 */
.veil-curtain { overflow-y: auto; align-items: flex-start; }
.curtain {
  margin: auto;
  width: 560px;
  max-width: 100%;
  background: var(--color-surface-1);
  padding: var(--space-10) var(--space-10) var(--space-11);
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: var(--space-5);
  text-align: center;
}
.curtain.is-good { border-top: 2px solid var(--color-gold); }
.curtain.is-wolf { border-top: 2px solid var(--color-blood-hover); }
.ct-fleur { font-size: var(--text-lg); }
.curtain.is-good .ct-fleur { color: var(--color-gold); }
.curtain.is-wolf .ct-fleur { color: var(--color-blood-hover); }
.ct-verdict {
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: var(--text-4xl);
  letter-spacing: var(--tracking-widest);
  color: var(--color-text);
  line-height: 1.1;
}
.curtain.is-wolf .ct-verdict { color: var(--color-blood-hover); }
.ct-latin {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-lg);
  color: var(--color-text-muted);
}
.ct-block {
  width: 100%;
  text-align: left;
  background: var(--color-surface-2);
  padding: var(--space-5) var(--space-6);
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
}
.ctb-label {
  font-family: var(--font-mono);
  font-size: 9px;
  letter-spacing: var(--tracking-mono-md);
  color: var(--color-gold);
}
.ctb-row { border-top: var(--border-hair) solid var(--color-border); padding-top: var(--space-3); }
.ctb-row:first-of-type { border-top: none; padding-top: 0; }
.ctb-main {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  color: var(--color-text-2);
  line-height: var(--leading-relaxed);
}
.ctb-sub {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text-muted);
}
.ct-empty {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  color: var(--color-text-muted);
}
.ct-actions { display: flex; gap: var(--space-4); margin-top: var(--space-3); }

/* ============ 响应式 ============ */
@media (max-width: 1280px) {
  .log-col {
    position: fixed;
    left: 0;
    top: 72px;
    bottom: 0;
    z-index: 80;
    transform: translateX(-100%);
    transition: transform var(--duration-normal) var(--ease-out);
    box-shadow: 24px 0 60px rgba(5, 4, 3, 0.6);
  }
  .log-col.is-open { transform: none; }
  .lh-close { display: block; }
  .log-toggle { display: block; }
}
@media (max-width: 900px) {
  .fault-banner { flex-wrap: wrap; }
  .play { height: auto; flex-direction: column; overflow: visible; }
  .stage { min-height: 70vh; }
  .case-col { width: 100%; border-left: none; border-top: var(--border-hair) solid var(--color-border); }
  .arena { width: min(100%, 480px); }
  .sn-disc { width: 50px; height: 50px; }
}
</style>
