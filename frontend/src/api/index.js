import axios from 'axios'
import { getSeatSecret } from '@/gameSeatAccess'

// 默认指向本地开发后端；部署时通过 .env 设 VITE_API_BASE 覆盖。
// WS_BASE 没显式设定时，自动把 API_BASE 的 http(s) 协议替换成 ws(s) —— 同主机同端口就够了。
const API_BASE = import.meta.env.VITE_API_BASE || 'http://127.0.0.1:8101'
const WS_BASE = import.meta.env.VITE_WS_BASE || API_BASE.replace(/^http/, 'ws')

const api = axios.create({
  baseURL: `${API_BASE}/api`,
  timeout: 30000,
})

// Config API
export const configApi = {
  getRoles: () => api.get('/config/roles'),
  getPersonalities: () => api.get('/config/personalities'),
  getModels: () => api.get('/config/models'),
  getPresets: () => api.get('/config/presets'),
  getRolePortraitsManifest: () => api.get('/config/role-portraits/manifest'),
}

// Game API
export const gameApi = {
  create: (config) => api.post('/game/create', config),
  getStatus: (gameId) => api.get(`/game/${gameId}/status`),
  getPlayers: (gameId) => api.get(`/game/${gameId}/players`),
  getPlayerView: (gameId, seat) => api.get(`/game/${gameId}/player/${seat}`, {
    headers: { 'X-Seat-Secret': getSeatSecret(gameId, seat) },
  }),
  getLog: (gameId, offset = 0, limit = 100) => api.get(`/game/${gameId}/log`, { params: { offset, limit } }),
  start: (gameId) => api.post(`/game/${gameId}/start`),
  pause: (gameId) => api.post(`/game/${gameId}/pause`),
  resume: (gameId) => api.post(`/game/${gameId}/resume`),
  terminate: (gameId) => api.post(`/game/${gameId}/terminate`),
  // REST fallback · 与 action-contract.md 对齐:body 带 actor_seat/action_type/phase_id/data
  // header 带 X-Seat-Secret · 与 WS 走同一 validate_action()
  submitAction: (gameId, { actorSeat, actionType, phaseId, data }) =>
    api.post(
      `/game/${gameId}/action`,
      { actor_seat: actorSeat, action_type: actionType, phase_id: phaseId || null, data },
      { headers: { 'X-Seat-Secret': getSeatSecret(gameId, actorSeat) } },
    ),
  
  // 上帝模式 API：密码走 X-God-Password header，避免泄漏到 access log / browser history
  verifyGodMode: (gameId, password) => api.post(`/game/${gameId}/god-mode/verify`, { password }),
  getGodModeLogs: (gameId, password, offset = 0, limit = 100) =>
    api.get(`/game/${gameId}/god-mode/logs`, {
      params: { offset, limit },
      headers: { 'X-God-Password': password },
    }),
  getGodModePlayers: (gameId, password) =>
    api.get(`/game/${gameId}/god-mode/players`, {
      headers: { 'X-God-Password': password },
    }),
  
  // 冥界复盘 API
  getPhantomActions: (gameId) => api.get(`/game/${gameId}/phantom-actions`),

  // 死后接管 · 400s 走 res.data.code 分支 · 不 throw
  takeover: (gameId, { target_seat, password = '', my_dead_seat = null }) =>
    api.post(`/game/${gameId}/takeover`, { target_seat, password, my_dead_seat }, {
      validateStatus: (s) => s < 500,
    }),
  release: (gameId, seat) => api.post(`/game/${gameId}/release`, { seat }),
}

// Admin API with JWT Authentication
const TOKEN_KEY = 'werewolf_admin_token'
const TOKEN_EXPIRY_KEY = 'werewolf_admin_token_expiry'

// Get stored token
const getToken = () => localStorage.getItem(TOKEN_KEY)
const getTokenExpiry = () => localStorage.getItem(TOKEN_EXPIRY_KEY)

// Store token
const setToken = (token, expiresAt) => {
  localStorage.setItem(TOKEN_KEY, token)
  localStorage.setItem(TOKEN_EXPIRY_KEY, expiresAt)
}

// Clear token
const clearToken = () => {
  localStorage.removeItem(TOKEN_KEY)
  localStorage.removeItem(TOKEN_EXPIRY_KEY)
}

// Check if token is valid
const isTokenValid = () => {
  const token = getToken()
  const expiry = getTokenExpiry()
  if (!token || !expiry) return false
  return new Date(expiry) > new Date()
}

// Get auth header
const getAuthHeader = () => {
  const token = getToken()
  return token ? { Authorization: `Bearer ${token}` } : {}
}

export const adminApi = {
  // Token management
  getToken,
  setToken,
  clearToken,
  isTokenValid,
  
  // Check if admin is configured
  checkStatus: () => api.get('/admin/check'),
  
  // Login and get JWT token
  login: async (password) => {
    const res = await api.post('/admin/login', { password })
    if (res.data.success && res.data.access_token) {
      setToken(res.data.access_token, res.data.expires_at)
    }
    return res
  },
  
  // Logout
  logout: () => {
    clearToken()
    return Promise.resolve({ data: { success: true } })
  },
  
  // Verify current token
  verify: () => api.get('/admin/verify', { headers: getAuthHeader() }),
  
  // Refresh token
  refresh: async () => {
    const res = await api.post('/admin/refresh', {}, { headers: getAuthHeader() })
    if (res.data.success && res.data.access_token) {
      setToken(res.data.access_token, res.data.expires_at)
    }
    return res
  },
  
  // Get config (requires auth)
  getConfig: () => api.get('/admin/config', { headers: getAuthHeader() }),
  
  // Update config (requires auth)
  updateConfig: (config) => api.post('/admin/config', config, { headers: getAuthHeader() }),
  
  // Fetch remote models (requires auth)
  fetchModels: (apiUrl, apiKey) => api.post('/admin/fetch-models',
    { api_url: apiUrl, api_key: apiKey },
    { headers: getAuthHeader() }
  ),

  // ---- 司一 · gateway ----
  gateway: {
    get: () => api.get('/admin/gateway', { headers: getAuthHeader() }),
    updatePrimary: (payload) =>
      api.post('/admin/gateway/primary', payload, { headers: getAuthHeader() }),
    upsertFallback: (payload) =>
      api.post('/admin/gateway/fallback', payload, { headers: getAuthHeader() }),
    deleteFallback: (id) =>
      api.delete(`/admin/gateway/fallback/${id}`, { headers: getAuthHeader() }),
    test: (endpointId, payload = {}) =>
      api.post(`/admin/gateway/test/${endpointId}`, payload, { headers: getAuthHeader() }),
  },

  // ---- 司二 · roles ----
  roles: {
    list: () => api.get('/admin/roles', { headers: getAuthHeader() }),
    get: (code) => api.get(`/admin/roles/${code}`, { headers: getAuthHeader() }),
    update: (code, payload) =>
      api.put(`/admin/roles/${code}`, payload, { headers: getAuthHeader() }),
    create: (payload) => api.post('/admin/roles', payload, { headers: getAuthHeader() }),
    remove: (code) => api.delete(`/admin/roles/${code}`, { headers: getAuthHeader() }),
    getPrompt: (code) =>
      api.get(`/admin/roles/${code}/prompt`, { headers: getAuthHeader() }),
    updatePrompt: (code, payload) =>
      api.put(`/admin/roles/${code}/prompt`, payload, { headers: getAuthHeader() }),
  },

  // ---- 司二·分册 · portraits(v3 角色档案 · 图库 CRUD + 生图 job)----
  portraits: {
    list: (code) =>
      api.get(`/admin/roles/${code}/portraits`, { headers: getAuthHeader() }),
    select: (code, portraitId, payload) =>
      api.post(`/admin/roles/${code}/portraits/${portraitId}/select`, payload, { headers: getAuthHeader() }),
    remove: (code, portraitId, payload = {}) =>
      api.delete(`/admin/roles/${code}/portraits/${portraitId}`, {
        headers: getAuthHeader(),
        data: payload,
      }),
    generate: (code, payload) =>
      api.post(`/admin/roles/${code}/portraits/generate`, payload, { headers: getAuthHeader() }),
    getJob: (jobId) =>
      api.get(`/admin/portrait-jobs/${jobId}`, { headers: getAuthHeader() }),
    listJobs: (params = {}) =>
      api.get('/admin/portrait-jobs', { headers: getAuthHeader(), params }),
    cancelJob: (jobId) =>
      api.post(`/admin/portrait-jobs/${jobId}/cancel`, {}, { headers: getAuthHeader() }),
  },

  // ---- 司三 · tempers ----
  tempers: {
    list: () => api.get('/admin/tempers', { headers: getAuthHeader() }),
    update: (code, payload) =>
      api.put(`/admin/tempers/${code}`, payload, { headers: getAuthHeader() }),
    create: (payload) => api.post('/admin/tempers', payload, { headers: getAuthHeader() }),
    remove: (code) => api.delete(`/admin/tempers/${code}`, { headers: getAuthHeader() }),
    preview: (code, payload) =>
      api.post(`/admin/tempers/${code}/preview`, payload, { headers: getAuthHeader() }),
  },

  // ---- 司四 · tactics ----
  tactics: {
    list: () => api.get('/admin/tactics', { headers: getAuthHeader() }),
    matrix: () => api.get('/admin/tactics/matrix', { headers: getAuthHeader() }),
    get: (id) => api.get(`/admin/tactics/${id}`, { headers: getAuthHeader() }),
    variables: (id) =>
      api.get(`/admin/tactics/variables/${id}`, { headers: getAuthHeader() }),
    create: (payload) => api.post('/admin/tactics', payload, { headers: getAuthHeader() }),
    update: (id, payload) =>
      api.put(`/admin/tactics/${id}`, payload, { headers: getAuthHeader() }),
    remove: (id) => api.delete(`/admin/tactics/${id}`, { headers: getAuthHeader() }),
    preview: (id, payload) =>
      api.post(`/admin/tactics/${id}/preview`, payload, { headers: getAuthHeader() }),
  },

  // ---- 司五 · rules ----
  rules: {
    get: () => api.get('/admin/rules', { headers: getAuthHeader() }),
    update: (payload) => api.put('/admin/rules', payload, { headers: getAuthHeader() }),
    listPresets: () => api.get('/admin/rules/presets', { headers: getAuthHeader() }),
    createPreset: (payload) =>
      api.post('/admin/rules/presets', payload, { headers: getAuthHeader() }),
    updatePreset: (id, payload) =>
      api.put(`/admin/rules/presets/${id}`, payload, { headers: getAuthHeader() }),
    deletePreset: (id) =>
      api.delete(`/admin/rules/presets/${id}`, { headers: getAuthHeader() }),
  },

  // ---- 司六 · archives ----
  archives: {
    dashboard: () => api.get('/admin/archives/dashboard', { headers: getAuthHeader() }),
    remove: (gameId, payload = {}) =>
      api.delete(`/admin/archives/${gameId}`, {
        headers: getAuthHeader(),
        data: payload,
      }),
    tag: (gameId, payload) =>
      api.post(`/admin/archives/${gameId}/tag`, payload, { headers: getAuthHeader() }),
    export: (gameId) =>
      api.get(`/admin/archives/${gameId}/export`, { headers: getAuthHeader() }),
    cleanup: (payload) =>
      api.post('/admin/archives/cleanup', payload, { headers: getAuthHeader() }),
  },

  // ---- 司七 · telemetry ----
  telemetry: {
    health: () => api.get('/admin/telemetry/health', { headers: getAuthHeader() }),
    logs: (params = {}) =>
      api.get('/admin/telemetry/logs', { headers: getAuthHeader(), params }),
    export: (params = {}) =>
      api.get('/admin/telemetry/export', {
        headers: getAuthHeader(),
        params,
        responseType: params.format === 'csv' ? 'blob' : 'json',
      }),
    stats: {
      overview: () => api.get('/admin/stats/overview', { headers: getAuthHeader() }),
      dashboard: () => api.get('/admin/stats/dashboard', { headers: getAuthHeader() }),
      timeline: (params = {}) =>
        api.get('/admin/stats/timeline', { headers: getAuthHeader(), params }),
      models: () => api.get('/admin/stats/models', { headers: getAuthHeader() }),
      llm: () => api.get('/admin/stats/llm', { headers: getAuthHeader() }),
      distributions: () => api.get('/admin/stats/distributions', { headers: getAuthHeader() }),
    },
  },
}

// Stats API
export const statsApi = {
  getOverview: () => api.get('/stats/overview'),
  getDetailed: () => api.get('/stats/detailed'),
  getRoleStats: () => api.get('/stats/roles'),
  getPersonalityStats: () => api.get('/stats/personalities'),
  getModelStats: () => api.get('/stats/models'),
  getHistory: (page = 1, perPage = 20) => api.get('/stats/history', { params: { page, per_page: perPage } }),
  getGameDetail: (gameId) => api.get(`/stats/game/${gameId}`),
  // v2 聚合口径(见 docs/backend-briefs/2026-07-01-stats-api-v2.md)
  getDashboard: () => api.get('/stats/dashboard'),
  getTimeline: (granularity = 'day', limit) =>
    api.get('/stats/timeline', { params: { granularity, ...(limit ? { limit } : {}) } }),
  getDistributions: () => api.get('/stats/distributions'),
  getLlm: () => api.get('/stats/llm'),
}

// WebSocket connection class
export class GameWebSocket {
  constructor(gameId, seat, callbacks = {}) {
    this.gameId = gameId
    this.seat = seat
    this.callbacks = callbacks
    this.ws = null
    this.reconnectAttempts = 0
    this.maxReconnectAttempts = 5
  }

  connect() {
    const secret = getSeatSecret(this.gameId, this.seat)
    const query = secret ? `?seat_secret=${encodeURIComponent(secret)}` : ''
    const url = `${WS_BASE}/ws/${this.gameId}/${this.seat}${query}`
    console.log('正在连接实时通道')
    
    this.ws = new WebSocket(url)
    
    this.ws.onopen = () => {
      console.log('实时通道已连接')
      this.reconnectAttempts = 0
      if (this.callbacks.onConnect) {
        this.callbacks.onConnect()
      }
    }
    
    this.ws.onmessage = (event) => {
      try {
        const message = JSON.parse(event.data)
        console.log('收到实时消息：', message)
        
        if (this.callbacks.onMessage) {
          this.callbacks.onMessage(message)
        }
        
        // Handle specific events
        if (message.event === 'state' && this.callbacks.onState) {
          this.callbacks.onState(message.data)
        }
        if (message.event === 'action_required' && this.callbacks.onActionRequired) {
          this.callbacks.onActionRequired(message.data)
        }
        if (message.event === 'connected' && this.callbacks.onConnected) {
          this.callbacks.onConnected(message.data)
        }
        if (message.event === 'your_role' && this.callbacks.onRole) {
          this.callbacks.onRole(message.data)
        }
        if (message.event === 'seer_result' && this.callbacks.onSeerResult) {
          this.callbacks.onSeerResult(message.data)
        }
        if (message.event === 'fox_result' && this.callbacks.onFoxResult) {
          this.callbacks.onFoxResult(message.data)
        }
        if (message.event === 'controller_changed' && this.callbacks.onControllerChanged) {
          this.callbacks.onControllerChanged(message.data)
        }
        if (message.event === 'action_received' && this.callbacks.onActionReceived) {
          this.callbacks.onActionReceived(message.data)
        }
      } catch (e) {
        console.error('解析实时消息失败：', e)
      }
    }
    
    this.ws.onclose = () => {
      console.log('实时通道已关闭')
      if (this.callbacks.onDisconnect) {
        this.callbacks.onDisconnect()
      }
      
      // Auto reconnect
      if (this.reconnectAttempts < this.maxReconnectAttempts) {
        this.reconnectAttempts++
        console.log(`正在重连，第 ${this.reconnectAttempts} 次尝试`)
        setTimeout(() => this.connect(), 2000)
      }
    }
    
    this.ws.onerror = (error) => {
      console.error('实时通道发生错误：', error)
      if (this.callbacks.onError) {
        this.callbacks.onError(error)
      }
    }
  }
  
  // 统一 action 契约(docs/action-contract.md):
  // { type:'action', action_type, phase_id, actor_seat, data }
  // action_type / phase_id 来自当前 pending action(WS action_required 或 state.human_action_phase_id)
  // 后端在兼容窗口内允许缺省,但前端从此开始一律回传
  sendAction({ actionType, phaseId, data }) {
    if (!this.ws || this.ws.readyState !== WebSocket.OPEN) return false
    this.ws.send(JSON.stringify({
      type: 'action',
      action_type: actionType || null,
      phase_id: phaseId || null,
      actor_seat: this.seat,
      data,
    }))
    return true
  }
  
  ping() {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify({ type: 'ping' }))
    }
  }
  
  close() {
    this.maxReconnectAttempts = 0  // Prevent reconnect
    if (this.ws) {
      this.ws.close()
    }
  }
}

// Avatar URL helper
export const getAvatarUrl = (avatar) => {
  if (!avatar) return null
  return `${API_BASE}/emojis/${avatar}`
}

export default api
