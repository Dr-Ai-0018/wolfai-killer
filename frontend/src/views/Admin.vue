<script setup>
import { ref, reactive, computed, provide, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import { adminApi } from '@/api'
import {
  formatTokenExpiry,
  showTimedToast,
} from '@/adminPanel'
import {
  fetchAdminConfig,
  getErrorMessage,
  isUnauthorizedError,
  loginAdmin,
  verifyAdminSession,
} from '@/adminRequests'

const route = useRoute()

/* ============ 会话状态 ============ */
const isAuthenticated = ref(false)
const adminConfigured = ref(true)
const tokenExpiry = ref(null)

const loginPassword = ref('')
const loginLoading = ref(false)
const loginError = ref('')
const showPassword = ref(false)

/* ============ 摘要 · 系统健康 ============ */
const currentConfig = ref({
  api_url: '',
  api_key_masked: '',
  models: [],
  model_ids: [],
  default_timeout: 60,
  model_timeout_map: {},
})

const health = ref(null)   // { api_reachable, db_writable, disk_free_mb, uptime_seconds, last_error, checked_at }
const toast = reactive({ show: false, message: '', type: 'info' })

/* 顶栏时区 */
const utcLabel = (() => {
  const m = -new Date().getTimezoneOffset()
  const sign = m >= 0 ? '+' : '−'
  const abs = Math.abs(m)
  return `UTC ${sign}${String(Math.floor(abs / 60)).padStart(2, '0')}:${String(abs % 60).padStart(2, '0')}`
})()

/* ============ 工具 ============ */
const showToast = (message, type = 'info') => showTimedToast(toast, message, type)

const handleUnauthorized = () => {
  handleLogout(true)
  showToast('凭证已失效 · 请重新验印', 'error')
}

const expiryText = computed(() => formatTokenExpiry(tokenExpiry.value))
const userMenuOpen = ref(false)

/* ============ Rail · 分组 + icon(内联 SVG line-style) ============ */
const railGroups = [
  {
    label: '网关',
    items: [
      { name: 'AdminGateway', cjk: '接口', icon: 'gateway' },
    ],
  },
  {
    label: '内容',
    items: [
      { name: 'AdminRoles',   cjk: '角色', icon: 'roles' },
      { name: 'AdminTempers', cjk: '性格', icon: 'tempers' },
      { name: 'AdminTactics', cjk: '策略', icon: 'tactics' },
      { name: 'AdminRules',   cjk: '规则', icon: 'rules' },
    ],
  },
  {
    label: '数据',
    items: [
      { name: 'AdminArchives',  cjk: '档案', icon: 'archives' },
      { name: 'AdminTelemetry', cjk: '观测', icon: 'telemetry' },
    ],
  },
]

/* ============ 会话入口 ============ */
async function checkAdminStatus() {
  try {
    const res = await adminApi.checkStatus()
    adminConfigured.value = res.data.configured
  } catch {}

  try {
    const session = await verifyAdminSession(adminApi)
    if (session.authenticated) {
      isAuthenticated.value = true
      tokenExpiry.value = session.tokenExpiry
      await Promise.all([loadConfig(), loadHealth()])
    }
  } catch {
    adminApi.clearToken()
  }
}

async function handleLogin() {
  if (!loginPassword.value) return
  loginLoading.value = true
  loginError.value = ''
  try {
    const result = await loginAdmin(adminApi, loginPassword.value)
    if (result.success) {
      isAuthenticated.value = true
      tokenExpiry.value = result.tokenExpiry
      loginPassword.value = ''
      await Promise.all([loadConfig(), loadHealth()])
      showToast('验印成功 · 已入控制堂', 'success')
    }
  } catch (error) {
    loginError.value = getErrorMessage(error, '验印失败')
  } finally {
    loginLoading.value = false
  }
}

async function handleLogout(silent = false) {
  await adminApi.logout()
  isAuthenticated.value = false
  tokenExpiry.value = null
  loginPassword.value = ''
  userMenuOpen.value = false
  if (!silent) showToast('已退印离堂', 'info')
}

async function loadConfig() {
  try {
    const snapshot = await fetchAdminConfig(adminApi)
    currentConfig.value = snapshot.currentConfig
  } catch (error) {
    if (isUnauthorizedError(error)) handleUnauthorized()
    else showToast('调档失败', 'error')
  }
}

async function loadHealth() {
  try {
    const res = await adminApi.telemetry.health()
    health.value = res.data
  } catch {
    /* health 不通不影响主流程 · 只让底部指示灯灭 */
    health.value = { api_reachable: false, db_writable: false, disk_free_mb: 0, uptime_seconds: 0, last_error: null }
  }
}

/* ============ 掩码 ============ */
function maskUrl(url) {
  if (!url) return '未 设 定'
  try {
    const u = new URL(url)
    return `${u.protocol}//${u.host}${u.pathname !== '/' ? u.pathname : ''}`
  } catch { return url }
}

function formatUptime(sec) {
  if (!sec) return '—'
  const d = Math.floor(sec / 86400)
  const h = Math.floor((sec % 86400) / 3600)
  const m = Math.floor((sec % 3600) / 60)
  if (d) return `${d}d ${h}h`
  if (h) return `${h}h ${m}m`
  return `${m}m`
}

const healthOk = computed(() => !!(health.value?.api_reachable && health.value?.db_writable))

/* ============ 向下 provide · 子画布可复用 ============ */
provide('adminBus', {
  showToast,
  handleUnauthorized,
  refetchConfig: loadConfig,
  refetchHealth: loadHealth,
  currentConfig,
  health,
  isAuthenticated,
})

onMounted(checkAdminStatus)
</script>

<template>
  <div class="admin-scope">

    <!-- ============ 未登录:验印堂(保留仪式感) ============ -->
    <div v-if="!isAuthenticated" class="login-gate">
      <div class="lg-frame">
        <div class="lg-mark">
          <span class="lg-num">§ 005</span>
          <span class="lg-sep">·</span>
          <span class="lg-tag">CONTROL</span>
        </div>

        <div class="lg-seal" aria-hidden="true">
          <span class="lg-seal-glyph">验</span>
          <span class="lg-seal-latin">SIGILLUM</span>
        </div>

        <h1 class="lg-title">验 印 堂</h1>
        <p class="lg-sub">系统配置与模型册 · 限管事人</p>

        <div v-if="!adminConfigured" class="lg-warn">
          管事密码未落于 .env<br>
          <code>WEREWOLF_ADMIN_PASSWORD</code>
        </div>

        <div class="lg-form">
          <label class="lg-label">管 事 密 语</label>
          <div class="lg-input-wrap">
            <input
              v-model="loginPassword"
              :type="showPassword ? 'text' : 'password'"
              class="lg-input"
              placeholder="……"
              autocomplete="current-password"
              @keyup.enter="handleLogin"
            />
            <button type="button" class="lg-toggle"
                    :aria-label="showPassword ? '隐藏密语' : '显示密语'"
                    @click="showPassword = !showPassword">{{ showPassword ? '隐' : '显' }}</button>
          </div>

          <button type="button" class="lg-cta"
                  :disabled="!loginPassword || loginLoading"
                  @click="handleLogin">
            <span v-if="loginLoading">验 印 中 …</span>
            <span v-else>验 印 入 堂</span>
          </button>

          <p v-if="loginError" class="lg-err">✦ {{ loginError }}</p>
        </div>

        <router-link to="/" class="lg-back">← 归 · 首 页</router-link>
      </div>
    </div>

    <!-- ============ 已登录:控制堂(dashboard 布局) ============ -->
    <div v-else class="console">

      <!-- ==== 顶栏 · 简洁 ==== -->
      <header class="topbar">
        <div class="tb-brand">
          <router-link to="/" class="tb-mark" aria-label="归首页">
            <img src="/mark.png" alt="" />
          </router-link>
          <span class="tb-name">月夜狼人杀</span>
          <span class="tb-slash">·</span>
          <span class="tb-tag">控制堂</span>
        </div>

        <div class="tb-mid">
          <div class="tb-search" role="search">
            <span class="tb-search-icon" aria-hidden="true">
              <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5"><circle cx="9" cy="9" r="6"/><path d="m14 14 3 3"/></svg>
            </span>
            <input class="tb-search-in" placeholder="搜索 · 模型编号 / 角色 code / game_id" disabled />
            <kbd class="tb-kbd">⌘K</kbd>
          </div>
        </div>

        <div class="tb-actions">
          <span class="tb-utc">{{ utcLabel }}</span>

          <button class="tb-btn" title="通知" aria-label="通知">
            <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M4 15h12l-1.5-2.5V8a4.5 4.5 0 0 0-9 0v4.5L4 15Z"/><path d="M8 17a2 2 0 0 0 4 0"/></svg>
          </button>

          <div class="tb-user" :class="{ 'is-open': userMenuOpen }">
            <button class="tb-avatar" @click="userMenuOpen = !userMenuOpen">
              <span class="tb-av-glyph">管</span>
            </button>
            <div v-if="userMenuOpen" class="tb-menu">
              <div class="tb-menu-head">
                <span class="tb-menu-avatar">管</span>
                <div>
                  <div class="tb-menu-name">管事人</div>
                  <div class="tb-menu-sub">{{ expiryText || '会话生效' }}</div>
                </div>
              </div>
              <router-link to="/" class="tb-menu-item">
                <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M3 9 10 3l7 6v8H3V9Z"/><path d="M8 17v-5h4v5"/></svg>
                归 首 页
              </router-link>
              <button class="tb-menu-item is-danger" @click="handleLogout(false)">
                <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M8 4H4v12h4"/><path d="M13 7l3 3-3 3"/><path d="M9 10h7"/></svg>
                退 印 离 堂
              </button>
            </div>
          </div>
        </div>
      </header>

      <!-- ==== Body:sidebar + main ==== -->
      <div class="body">

        <!-- ---- Sidebar ---- -->
        <nav class="sidebar" aria-label="控制堂 目录">
          <div v-for="grp in railGroups" :key="grp.label" class="sb-group">
            <div class="sb-group-label">{{ grp.label }}</div>
            <router-link
              v-for="item in grp.items"
              :key="item.name"
              :to="{ name: item.name }"
              class="sb-item"
              active-class="is-active">
              <span class="sb-icon" aria-hidden="true">
                <!-- gateway · 二端 + 电缆 -->
                <svg v-if="item.icon === 'gateway'" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5">
                  <rect x="2" y="7" width="5" height="6" rx="1"/>
                  <rect x="13" y="7" width="5" height="6" rx="1"/>
                  <path d="M7 10h6"/>
                </svg>
                <!-- roles · 用户组 -->
                <svg v-else-if="item.icon === 'roles'" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5">
                  <circle cx="7" cy="7" r="2.5"/>
                  <path d="M2.5 16c0-2.5 2-4.5 4.5-4.5s4.5 2 4.5 4.5"/>
                  <circle cx="13.5" cy="8" r="2"/>
                  <path d="M13 12.5c2 0 4 1.4 4 3.5"/>
                </svg>
                <!-- tempers · 火花 -->
                <svg v-else-if="item.icon === 'tempers'" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5">
                  <path d="M10 3l1.6 3.9L15.5 8l-3.9 1.6L10 13l-1.6-3.4L4.5 8l3.9-1.1L10 3Z"/>
                  <path d="M15.5 13l.6 1.4L17.5 15l-1.4.6L15.5 17l-.6-1.4L13.5 15l1.4-.6L15.5 13Z"/>
                </svg>
                <!-- tactics · 分岔树/策略 -->
                <svg v-else-if="item.icon === 'tactics'" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5">
                  <circle cx="10" cy="4" r="1.5"/>
                  <circle cx="4" cy="14" r="1.5"/>
                  <circle cx="16" cy="14" r="1.5"/>
                  <path d="M10 5.5v3M8.5 10l-3 2.5M11.5 10l3 2.5"/>
                  <path d="M8.5 10h3v0" stroke-linecap="round"/>
                  <circle cx="10" cy="10" r="1.2"/>
                </svg>
                <!-- rules · 盾 -->
                <svg v-else-if="item.icon === 'rules'" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5">
                  <path d="M10 2.5 4 5v5c0 3.6 2.5 6.6 6 7.5 3.5-.9 6-3.9 6-7.5V5l-6-2.5Z"/>
                  <path d="m7.5 10 2 2 3.5-4"/>
                </svg>
                <!-- archives · 档案箱 -->
                <svg v-else-if="item.icon === 'archives'" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5">
                  <rect x="2.5" y="4" width="15" height="3.5" rx="0.5"/>
                  <path d="M4 7.5v9h12v-9"/>
                  <path d="M8 11h4"/>
                </svg>
                <!-- telemetry · 波形 -->
                <svg v-else-if="item.icon === 'telemetry'" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5">
                  <path d="M2 12h3l2-6 3 12 2-9 2 4h4"/>
                </svg>
              </span>
              <span class="sb-label">{{ item.cjk }}</span>
            </router-link>
          </div>

          <div class="sb-spacer"></div>

          <!-- 系统状态迷你卡 -->
          <div class="sb-health">
            <div class="sh-row">
              <span class="sh-dot" :class="{ 'is-ok': healthOk, 'is-off': !healthOk }" aria-hidden="true"></span>
              <span class="sh-label">系统状态</span>
              <span class="sh-value">{{ healthOk ? '正常' : '离线' }}</span>
            </div>
            <div class="sh-row sh-sub">
              <span class="sh-k">DB</span>
              <span class="sh-v">{{ health?.db_writable ? '可写' : '不通' }}</span>
              <span class="sh-sep">·</span>
              <span class="sh-k">存储</span>
              <span class="sh-v">{{ health?.disk_free_mb ? (health.disk_free_mb / 1024).toFixed(1) + 'G' : '—' }}</span>
            </div>
            <div class="sh-row sh-sub">
              <span class="sh-k">UPTIME</span>
              <span class="sh-v">{{ formatUptime(health?.uptime_seconds) }}</span>
            </div>
          </div>
        </nav>

        <!-- ---- Main ---- -->
        <main class="main">
          <router-view />
        </main>
      </div>
    </div>

    <!-- ============ Toast ============ -->
    <transition name="toast">
      <div v-if="toast.show" class="toast" :class="`is-${toast.type}`">
        <span class="toast-mark">✦</span>{{ toast.message }}
      </div>
    </transition>

  </div>
</template>

<style scoped>
.admin-scope { color: var(--color-text); }

/* ============ 验印堂 · 登录门(不动) ============ */
.login-gate {
  min-height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: var(--space-16) var(--page-pad-x);
}
.lg-frame {
  width: 100%;
  max-width: 460px;
  padding: var(--space-12) var(--space-10) var(--space-10);
  background: var(--color-surface-2);
  border-top: 2px solid var(--color-gold);
  border-bottom: var(--border-hair) solid var(--color-border-strong);
  position: relative;
  text-align: center;
}
.lg-frame::before,
.lg-frame::after {
  content: '';
  position: absolute;
  left: 50%;
  width: 40%;
  height: 1px;
  background: var(--color-border-strong);
  transform: translateX(-50%);
}
.lg-frame::before { top: var(--space-6); }
.lg-frame::after  { bottom: var(--space-6); }

.lg-mark {
  font-family: var(--font-mono);
  font-size: var(--text-xs);
  letter-spacing: var(--tracking-mono-xl);
  color: var(--color-gold);
  display: inline-flex;
  gap: var(--space-3);
  margin-bottom: var(--space-8);
}
.lg-sep { color: var(--color-border-strong); }

.lg-seal {
  position: relative;
  width: 96px;
  height: 96px;
  margin: 0 auto var(--space-7);
  border: 2px solid var(--color-gold);
  display: flex;
  align-items: center;
  justify-content: center;
  background:
    radial-gradient(circle at center, rgba(201, 162, 74, 0.10) 0%, transparent 68%),
    var(--color-surface-1);
}
.lg-seal::before,
.lg-seal::after {
  content: '';
  position: absolute;
  inset: 6px;
  border: 1px solid var(--color-gold-dim);
  pointer-events: none;
}
.lg-seal::after {
  inset: 14px;
  border-color: var(--color-border-strong);
}
.lg-seal-glyph {
  font-family: var(--font-serif-cjk);
  font-size: 40px;
  font-weight: 500;
  color: var(--color-gold);
  line-height: 1;
  z-index: 1;
}
.lg-seal-latin {
  position: absolute;
  bottom: -18px;
  left: 0; right: 0;
  font-family: var(--font-mono);
  font-size: 9px;
  letter-spacing: var(--tracking-mono-lg);
  color: var(--color-text-muted);
}
.lg-title {
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: var(--text-3xl);
  color: var(--color-text);
  letter-spacing: var(--tracking-widest);
  margin-bottom: var(--space-3);
  line-height: 1;
}
.lg-sub {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  color: var(--color-text-muted);
  letter-spacing: var(--tracking-wider);
  margin-bottom: var(--space-8);
}
.lg-warn {
  padding: var(--space-4) var(--space-5);
  margin-bottom: var(--space-8);
  background: var(--color-surface-3);
  border-bottom: 2px solid var(--color-gold-dim);
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  color: var(--color-gold-dim);
  line-height: var(--leading-relaxed);
  letter-spacing: var(--tracking-wide);
}
.lg-warn code {
  font-family: var(--font-mono);
  font-size: 10px;
  color: var(--color-gold);
  letter-spacing: var(--tracking-mono-sm);
}
.lg-form {
  display: flex;
  flex-direction: column;
  gap: var(--space-4);
  text-align: left;
  margin-bottom: var(--space-8);
}
.lg-label {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-xl);
  color: var(--color-text-muted);
}
.lg-input-wrap {
  display: flex;
  align-items: stretch;
  border-bottom: var(--border-hair) solid var(--color-border-strong);
  background: var(--color-surface-3);
  transition: border-color var(--duration-fast) var(--ease-out);
}
.lg-input-wrap:focus-within { border-bottom-color: var(--color-gold); }
.lg-input {
  flex: 1;
  padding: var(--space-4) var(--space-5);
  background: transparent;
  border: none;
  outline: none;
  font-family: var(--font-mono);
  font-size: var(--text-base);
  color: var(--color-text);
  letter-spacing: var(--tracking-mono-sm);
}
.lg-input::placeholder {
  color: var(--color-text-dim);
  letter-spacing: var(--tracking-mono-md);
}
.lg-toggle {
  padding: 0 var(--space-4);
  background: transparent;
  color: var(--color-text-muted);
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  letter-spacing: var(--tracking-wider);
  border: none;
}
.lg-toggle:hover { color: var(--color-gold); }
.lg-cta {
  padding: var(--space-4) var(--space-5);
  background: var(--color-blood);
  color: var(--color-text);
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: var(--text-base);
  letter-spacing: var(--tracking-widest);
  border: none;
  cursor: pointer;
  transition: background var(--duration-fast) var(--ease-out);
  margin-top: var(--space-3);
}
.lg-cta:hover:not(:disabled) { background: var(--color-blood-hover); }
.lg-cta:disabled {
  background: var(--color-surface-1);
  color: var(--color-text-dim);
  cursor: not-allowed;
}
.lg-err {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  color: var(--color-blood-hover);
  letter-spacing: var(--tracking-wide);
  margin-top: var(--space-2);
}
.lg-back {
  font-family: var(--font-mono);
  font-size: var(--text-xs);
  letter-spacing: var(--tracking-mono-lg);
  color: var(--color-text-muted);
  text-decoration: none;
  transition: color var(--duration-fast) var(--ease-out);
}
.lg-back:hover { color: var(--color-gold); }

/* ============ 控制台外壳 ============ */
.console {
  min-height: 100vh;
  display: flex;
  flex-direction: column;
  background: var(--color-bg);
}

/* ---- 顶栏 ---- */
.topbar {
  position: sticky;
  top: 0;
  z-index: var(--z-nav);
  height: 56px;
  padding: 0 var(--space-6);
  background: var(--color-surface-1);
  border-bottom: var(--border-hair) solid var(--color-border);
  display: flex;
  align-items: center;
  gap: var(--space-6);
}
.tb-brand {
  display: inline-flex;
  align-items: center;
  gap: var(--space-3);
  flex-shrink: 0;
}
.tb-mark {
  width: 26px;
  height: 26px;
  border: 1px solid var(--color-gold);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  padding: 2px;
  text-decoration: none;
}
.tb-mark img { width: 100%; height: 100%; object-fit: contain; }
.tb-name {
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: var(--text-md);
  letter-spacing: var(--tracking-wider);
  color: var(--color-text);
}
.tb-slash { color: var(--color-border-strong); font-family: var(--font-mono); }
.tb-tag {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  letter-spacing: var(--tracking-wide);
  color: var(--color-gold);
}

.tb-mid {
  flex: 1;
  display: flex;
  justify-content: center;
  min-width: 0;
}
.tb-search {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  width: 100%;
  max-width: 420px;
  padding: 6px var(--space-4);
  background: var(--color-surface-3);
  border: 1px solid var(--color-border);
  border-radius: 6px;
  transition: border-color var(--duration-fast) var(--ease-out);
}
.tb-search:focus-within { border-color: var(--color-gold-dim); }
.tb-search-icon { color: var(--color-text-muted); display: flex; }
.tb-search-icon svg { width: 16px; height: 16px; }
.tb-search-in {
  flex: 1;
  background: transparent;
  border: none;
  outline: none;
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  color: var(--color-text-2);
  letter-spacing: var(--tracking-wide);
}
.tb-search-in::placeholder { color: var(--color-text-dim); }
.tb-kbd {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text-muted);
  padding: 2px 6px;
  border: 1px solid var(--color-border);
  border-radius: 3px;
  background: var(--color-bg);
}

.tb-actions {
  display: inline-flex;
  align-items: center;
  gap: var(--space-4);
  flex-shrink: 0;
}
.tb-utc {
  font-family: var(--font-mono);
  font-size: var(--text-xs);
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text-muted);
}
.tb-btn {
  width: 32px;
  height: 32px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  background: transparent;
  border: 1px solid transparent;
  color: var(--color-text-muted);
  cursor: pointer;
  border-radius: 4px;
  transition: all var(--duration-fast) var(--ease-out);
}
.tb-btn svg { width: 18px; height: 18px; }
.tb-btn:hover { color: var(--color-gold); border-color: var(--color-border); background: var(--color-surface-3); }

.tb-user { position: relative; }
.tb-avatar {
  width: 32px;
  height: 32px;
  border-radius: 50%;
  background: var(--color-surface-3);
  border: 1px solid var(--color-gold-dim);
  color: var(--color-gold);
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  transition: all var(--duration-fast) var(--ease-out);
}
.tb-avatar:hover { border-color: var(--color-gold); }
.tb-user.is-open .tb-avatar { border-color: var(--color-gold); }
.tb-av-glyph { line-height: 1; }
.tb-menu {
  position: absolute;
  top: calc(100% + var(--space-2));
  right: 0;
  min-width: 220px;
  background: var(--color-surface-2);
  border-top: 2px solid var(--color-gold);
  border-bottom: var(--border-hair) solid var(--color-border-strong);
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.6);
  z-index: var(--z-nav);
  padding: var(--space-2) 0;
}
.tb-menu-head {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  padding: var(--space-3) var(--space-4);
  border-bottom: var(--border-hair) solid var(--color-border);
  margin-bottom: var(--space-2);
}
.tb-menu-avatar {
  width: 34px;
  height: 34px;
  border-radius: 50%;
  background: var(--color-bg-deep);
  border: 1px solid var(--color-gold-dim);
  color: var(--color-gold);
  font-family: var(--font-serif-cjk);
  font-size: var(--text-md);
  display: inline-flex;
  align-items: center;
  justify-content: center;
}
.tb-menu-name {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  letter-spacing: var(--tracking-wider);
  color: var(--color-text);
}
.tb-menu-sub {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text-muted);
}
.tb-menu-item {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  padding: var(--space-2) var(--space-4);
  background: transparent;
  border: none;
  color: var(--color-text-2);
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  letter-spacing: var(--tracking-wider);
  cursor: pointer;
  text-decoration: none;
  text-align: left;
  width: 100%;
  transition: background var(--duration-fast) var(--ease-out);
}
.tb-menu-item svg { width: 14px; height: 14px; color: var(--color-text-muted); }
.tb-menu-item:hover { background: var(--color-surface-3); color: var(--color-gold); }
.tb-menu-item:hover svg { color: var(--color-gold); }
.tb-menu-item.is-danger:hover { color: var(--color-blood-hover); }
.tb-menu-item.is-danger:hover svg { color: var(--color-blood-hover); }

/* ---- Body 双栏 ---- */
.body {
  flex: 1;
  display: grid;
  grid-template-columns: 232px minmax(0, 1fr);
  min-height: 0;
}

/* ---- Sidebar ---- */
.sidebar {
  position: sticky;
  top: 56px;
  align-self: start;
  height: calc(100vh - 56px);
  overflow-y: auto;
  background: var(--color-bg-deep);
  border-right: var(--border-hair) solid var(--color-border);
  padding: var(--space-5) 0 var(--space-4);
  display: flex;
  flex-direction: column;
}
.sidebar::-webkit-scrollbar { width: 4px; }
.sidebar::-webkit-scrollbar-track { background: transparent; }
.sidebar::-webkit-scrollbar-thumb { background: var(--color-border); }

.sb-group + .sb-group { margin-top: var(--space-4); }
.sb-group-label {
  padding: 0 var(--space-5) var(--space-2);
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-xl);
  color: var(--color-text-dim);
  text-transform: uppercase;
}

.sb-item {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  padding: 8px var(--space-5);
  text-decoration: none;
  color: var(--color-text-muted);
  transition: all var(--duration-fast) var(--ease-out);
  border-left: 2px solid transparent;
}
.sb-item:hover {
  color: var(--color-text);
  background: rgba(20, 16, 16, 0.6);
}
.sb-item.is-active {
  color: var(--color-gold);
  background: var(--color-surface-1);
  /* NOT 左侧竖条 · 用底边 hairline 高亮 · 见 memory feedback_no_left_border_accent */
  border-left-color: transparent;
  box-shadow: inset 0 -1px 0 var(--color-gold);
}
.sb-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 18px;
  height: 18px;
  flex-shrink: 0;
  color: currentColor;
}
.sb-icon svg { width: 100%; height: 100%; }
.sb-label {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  letter-spacing: var(--tracking-wider);
  white-space: nowrap;
}

.sb-spacer { flex: 1; min-height: var(--space-6); }

.sb-health {
  margin: var(--space-4) var(--space-4) 0;
  padding: var(--space-3) var(--space-4);
  background: var(--color-surface-1);
  border-top: 1px solid var(--color-gold-dim);
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
}
.sh-row {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text-muted);
}
.sh-row.sh-sub { font-size: 10px; }
.sh-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--color-border-strong);
  flex-shrink: 0;
}
.sh-dot.is-ok {
  background: var(--color-gold);
  box-shadow: 0 0 6px rgba(201, 162, 74, 0.5);
}
.sh-dot.is-off {
  background: var(--color-blood);
  box-shadow: 0 0 6px rgba(139, 30, 26, 0.4);
}
.sh-label {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-xs);
  letter-spacing: var(--tracking-wide);
  color: var(--color-text-2);
}
.sh-value {
  margin-left: auto;
  font-family: var(--font-mono);
  font-size: 10px;
  color: var(--color-gold);
}
.sh-k { color: var(--color-text-dim); }
.sh-v { color: var(--color-text-2); }
.sh-sep { color: var(--color-border-strong); }

/* ---- Main ---- */
.main {
  padding: var(--space-6) var(--space-8);
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: var(--space-6);
}

/* ============ Toast ============ */
.toast {
  position: fixed;
  bottom: var(--space-8);
  right: var(--space-8);
  padding: var(--space-4) var(--space-6);
  background: var(--color-surface-2);
  border-bottom: 2px solid var(--color-gold);
  z-index: var(--z-toast);
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  color: var(--color-text);
  letter-spacing: var(--tracking-wider);
  display: flex;
  align-items: center;
  gap: var(--space-3);
  max-width: 380px;
}
.toast-mark { font-size: var(--text-sm); color: var(--color-gold); }
.toast.is-success { border-bottom-color: var(--color-gold); }
.toast.is-success .toast-mark { color: var(--color-gold); }
.toast.is-error   { border-bottom-color: var(--color-blood-hover); }
.toast.is-error   .toast-mark { color: var(--color-blood-hover); }
.toast.is-info    { border-bottom-color: var(--color-text-muted); }
.toast.is-info    .toast-mark { color: var(--color-text-muted); }

.toast-enter-active,
.toast-leave-active { transition: all var(--duration-normal) var(--ease-out); }
.toast-enter-from,
.toast-leave-to { opacity: 0; transform: translateY(12px); }

/* ============ 响应式 ============ */
@media (max-width: 1240px) {
  .main { padding: var(--space-5) var(--space-6); }
  .tb-utc { display: none; }
}
@media (max-width: 900px) {
  .body { grid-template-columns: 1fr; }
  .sidebar {
    position: static;
    height: auto;
    border-right: none;
    border-bottom: var(--border-hair) solid var(--color-border);
    padding: var(--space-3) 0;
  }
  .sb-group + .sb-group { margin-top: var(--space-3); }
  .main { padding: var(--space-5); }
  .tb-mid { display: none; }
}
</style>
