import { buildPendingAction, buildPlayStateSnapshot } from '@/gamePlay'
import { getSeatSecret } from '@/gameSeatAccess'

export function buildConnectedSnapshot(data, mySeat) {
  const gameState = buildPlayStateSnapshot(data.game_state, { paused: false, winner: null })
  return {
    gameState,
    players: data.game_state.players,
    logs: data.game_state.logs || [],
    godModeEnabled: data.game_state.god_mode_enabled || false,
    pendingAction: data.game_state.waiting_for_human === mySeat
      ? buildPendingAction(
          mySeat,
          data.game_state.human_action_type,
          data.game_state.human_action_options,
          data.game_state.human_action_phase_id,
        )
      : null,
  }
}

export function buildStateSnapshot(data, mySeat) {
  const pendingAction = data.waiting_for_human === mySeat && data.human_action_type
    ? buildPendingAction(
        mySeat,
        data.human_action_type,
        data.human_action_options,
        data.human_action_phase_id,
      )
    : null

  return {
    gameState: buildPlayStateSnapshot(data),
    players: data.players,
    pendingAction,
    timer: data.human_action_options?.timeout || 120,
  }
}

export function buildActionRequiredSnapshot(data, mySeat) {
  if (data.seat !== mySeat) {
    return null
  }
  return {
    pendingAction: buildPendingAction(data.seat, data.action_type, data.options, data.phase_id),
    timer: data.timeout || 120,
  }
}

export function applyRoleResult(roleState, data, type) {
  if (!roleState) {
    return null
  }
  if (type === 'seer') {
    return {
      ...roleState,
      seer_results: {
        ...(roleState.seer_results || {}),
        [data.target]: data.result,
      },
    }
  }
  const nextFoxChecks = {
    ...(roleState.fox_checks || {}),
    [data.target]: data.result,
  }
  return {
    ...roleState,
    fox_checks: nextFoxChecks,
    fox_power_active: data.result === '没有狼人' ? false : roleState.fox_power_active,
  }
}

export function applyLoverInfo(roleState, data) {
  if (!roleState || !data || typeof data !== 'object' || Array.isArray(data)) {
    return roleState
  }

  const nextRole = { ...roleState }
  if (data.lover_hidden === true) {
    delete nextRole.lover
    delete nextRole.lover_role
    nextRole.lover_hidden = true
    return nextRole
  }

  const loverSeat = Number(data.lover)
  if (!Number.isInteger(loverSeat) || loverSeat <= 0) {
    return roleState
  }

  delete nextRole.lover_hidden
  nextRole.lover = loverSeat
  if (typeof data.lover_role === 'string' && data.lover_role.trim()) {
    nextRole.lover_role = data.lover_role
  } else {
    delete nextRole.lover_role
  }
  return nextRole
}

export async function fetchInitialPlayerContext(api, gameId, seatHint = null) {
  const playersRes = await api.getPlayers(gameId)
  const players = playersRes.data
  const humanSeats = players.filter((p) => p.is_human).map((p) => p.seat)

  // 优先认 URL 上指定的座位；其次单真人时自动落到那一位（保留原 UX）
  // 接管场景:public is_human 冻结为开局值 · 但本地有 seat_secret 就试
  let resolvedSeat = null
  if (seatHint != null) {
    const seatNum = Number(seatHint)
    if (humanSeats.includes(seatNum) || getSeatSecret(gameId, seatNum)) {
      resolvedSeat = seatNum
    }
  } else if (humanSeats.length === 1) {
    resolvedSeat = humanSeats[0]
  }

  if (resolvedSeat == null) {
    // 多真人 + 未指定 → 由 UI 弹选座
    return { players, mySeat: null, myRole: null, humanSeats }
  }

  try {
    const viewRes = await api.getPlayerView(gameId, resolvedSeat)
    return {
      players,
      mySeat: resolvedSeat,
      myRole: viewRes.data,
      humanSeats,
    }
  } catch (_) {
    // seat_secret 无效 · 回落观战
    return { players, mySeat: null, myRole: null, humanSeats }
  }
}
