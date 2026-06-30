import { buildSeatModelMap, countWolves, DEFAULT_MODELS, DEFAULT_ROLES } from '@/gameSetup'

export function buildDefaultPresetState() {
  return {
    id: '',
    name: '',
    description: '',
    roleConfig: null,
  }
}

export function applyPresetToSetup(config, preset) {
  if (!preset) return
  config.totalPlayers = preset.total_players
  config.roleConfig = { ...preset.role_config }
}

export function sanitizeHumanSeats(humanSeats, totalPlayers) {
  return humanSeats.filter((seat) => seat <= totalPlayers)
}

export function toggleHumanSeatSelection(humanSeats, seat) {
  if (humanSeats.includes(seat)) {
    return humanSeats.filter((item) => item !== seat)
  }
  return [...humanSeats, seat]
}

export function validateGameSetup(roleCountValid, wolfCountValid, passwordError) {
  if (!roleCountValid) {
    return '角色数量不匹配，请调整配置'
  }
  if (!wolfCountValid) {
    return '狼人阵营人数过多，当前人数局不允许'
  }
  if (passwordError) {
    return passwordError
  }
  return ''
}

export function buildGameCreationPayload(config) {
  const seatModelMap = !config.aiConfig.randomModel
    ? buildSeatModelMap(config.seatModelMap)
    : {}
  const presetRoleConfig = config.preset?.roleConfig || null
  const presetStillMatches = presetRoleConfig && roleConfigsEqual(config.roleConfig, presetRoleConfig)

  return {
    preset_id: presetStillMatches ? config.preset.id : null,
    total_players: config.totalPlayers,
    num_wolves: countWolves(config.roleConfig),
    role_config: config.roleConfig,
    human_seats: config.humanSeats,
    random_models: config.aiConfig.randomModel,
    seat_model_map: Object.keys(seatModelMap).length > 0 ? seatModelMap : null,
    god_mode: config.godMode.enabled
      ? {
          enabled: true,
          password: config.godMode.password,
        }
      : null,
  }
}

export function roleConfigsEqual(left, right) {
  const keys = new Set([...Object.keys(left || {}), ...Object.keys(right || {})])
  for (const key of keys) {
    if (Number(left?.[key] || 0) !== Number(right?.[key] || 0)) {
      return false
    }
  }
  return true
}

export async function loadSetupResources(configApi) {
  const snapshot = {
    roles: DEFAULT_ROLES,
    models: DEFAULT_MODELS,
    presets: [],
  }

  const [rolesRes, modelsRes, presetsRes] = await Promise.all([
    configApi.getRoles(),
    configApi.getModels(),
    configApi.getPresets(),
  ])

  if (rolesRes.data && Array.isArray(rolesRes.data) && rolesRes.data.length > 0) {
    snapshot.roles = rolesRes.data
  }
  if (modelsRes.data && Array.isArray(modelsRes.data) && modelsRes.data.length > 0) {
    snapshot.models = modelsRes.data
  }
  if (presetsRes.data && Array.isArray(presetsRes.data) && presetsRes.data.length > 0) {
    snapshot.presets = presetsRes.data
  }

  return snapshot
}
