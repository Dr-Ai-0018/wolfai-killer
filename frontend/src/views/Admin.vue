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

/* ============ 摘要状态(rail 底部就位摘要) ============ */
const currentConfig = ref({
  api_url: '',
  api_key_masked: '',
  models: [],
  model_ids: [],
  default_timeout: 60,
  model_timeout_map: {},
})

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

const modelCount = computed(() => currentConfig.value.model_ids?.length || 0)
const timeoutMapCount = computed(() => Object.keys(currentConfig.value.model_timeout_map || {}).length)
const expiryText = computed(() => formatTokenExpiry(tokenExpiry.value))

/* ============ Rail · 七司 ============ */
const railItems = [
  { name: 'AdminGateway',   num: '01', cjk: '接 口 司',   latin: 'GATEWAY'   },
  { name: 'AdminRoles',     num: '02', cjk: '角 色 司',   latin: 'ROLES'     },
  { name: 'AdminTempers',   num: '03', cjk: '性 格 司',   latin: 'TEMPERS'   },
  { name: 'AdminTactics',   num: '04', cjk: '策 略 司',   latin: 'TACTICS'   },
  { name: 'AdminRules',     num: '05', cjk: '规 则 司',   latin: 'RULES'     },
  { name: 'AdminArchives',  num: '06', cjk: '档 案 司',   latin: 'ARCHIVES'  },
  { name: 'AdminTelemetry', num: '07', cjk: '观 测 司',   latin: 'TELEMETRY' },
]

/* ============ 会话入口 ============ */
async function checkAdminStatus() {
  try {
    const res = await adminApi.checkStatus()
    adminConfigured.value = res.data.configured
  } catch {
    /* 后端不通不影响登录门渲染,只是无法验印 */
  }

  try {
    const session = await verifyAdminSession(adminApi)
    if (session.authenticated) {
      isAuthenticated.value = true
      tokenExpiry.value = session.tokenExpiry
      await loadConfig()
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
      await loadConfig()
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
  if (!silent) showToast('已退印离堂', 'info')
}

/* ============ 配置载入(仅供 rail 摘要) ============ */
async function loadConfig() {
  try {
    const snapshot = await fetchAdminConfig(adminApi)
    currentConfig.value = snapshot.currentConfig
  } catch (error) {
    if (isUnauthorizedError(error)) handleUnauthorized()
    else showToast('调档失败', 'error')
  }
}

/* ============ 掩码展示 ============ */
function maskUrl(url) {
  if (!url) return '未 设 定'
  try {
    const u = new URL(url)
    return `${u.protocol}//${u.host}${u.pathname !== '/' ? u.pathname : ''}`
  } catch { return url }
}

/* ============ 向下 provide · 子画布可复用 ============ */
provide('adminBus', {
  showToast,
  handleUnauthorized,
  refetchConfig: loadConfig,
  currentConfig,
  isAuthenticated,
})

onMounted(checkAdminStatus)
</script>

<template>
  <div class="admin-scope">

    <!-- ============ 未登录:验印堂 ============ -->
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
            <button
              type="button"
              class="lg-toggle"
              :aria-label="showPassword ? '隐藏密语' : '显示密语'"
              @click="showPassword = !showPassword"
            >{{ showPassword ? '隐' : '显' }}</button>
          </div>

          <button
            type="button"
            class="lg-cta"
            :disabled="!loginPassword || loginLoading"
            @click="handleLogin"
          >
            <span v-if="loginLoading">验 印 中 …</span>
            <span v-else>验 印 入 堂</span>
          </button>

          <p v-if="loginError" class="lg-err">✦ {{ loginError }}</p>
        </div>

        <router-link to="/" class="lg-back">← 归 · 首 页</router-link>
      </div>
    </div>

    <!-- ============ 已登录:控制堂 ============ -->
    <div v-else class="console">

      <!-- ==== 48px 顶栏 ==== -->
      <header class="console-bar">
        <router-link to="/" class="cb-brand">
          <span class="cb-mark" aria-hidden="true"><img src="/mark.png" alt="" /></span>
          <span class="cb-name">月夜狼人杀</span>
          <span class="cb-slash" aria-hidden="true">·</span>
          <span class="cb-tag">CONSOLE</span>
        </router-link>

        <div class="cb-status" aria-live="polite">
          <span class="cb-dot" aria-hidden="true"></span>
          <span class="cb-label">验 印</span>
          <span class="cb-value">{{ expiryText || '会 话 生 效' }}</span>
        </div>

        <div class="cb-actions">
          <span class="cb-meta">{{ utcLabel }}</span>
          <button class="cb-logout" @click="handleLogout(false)">退 印 离 堂</button>
        </div>
      </header>

      <!-- ==== 主体:左栏 rail + 主区 ==== -->
      <div class="console-body">

        <!-- ---- Rail · 7 司真 nav ---- -->
        <nav class="console-rail" aria-label="控制堂 目录">
          <div class="rail-head">
            <span class="rh-num">§ 005</span>
            <span class="rh-title">控 制 堂</span>
          </div>

          <router-link
            v-for="item in railItems"
            :key="item.name"
            :to="{ name: item.name }"
            class="rail-item"
            active-class="is-active"
          >
            <span class="ri-num">{{ item.num }}</span>
            <span class="ri-cjk">{{ item.cjk }}</span>
            <span class="ri-latin">{{ item.latin }}</span>
          </router-link>

          <div class="rail-spacer"></div>

          <div class="rail-summary" aria-label="当前状态摘要">
            <div class="rs-caption">当 前 就 位</div>
            <div class="rs-row"><span class="rs-k">API</span><span class="rs-v">{{ maskUrl(currentConfig.api_url) }}</span></div>
            <div class="rs-row"><span class="rs-k">KEY</span><span class="rs-v">{{ currentConfig.api_key_masked || '未 设 定' }}</span></div>
            <div class="rs-row"><span class="rs-k">MDL</span><span class="rs-v">{{ modelCount }} 个 · 特定 {{ timeoutMapCount }}</span></div>
            <div class="rs-row"><span class="rs-k">TTL</span><span class="rs-v">{{ currentConfig.default_timeout }}s 默认</span></div>
          </div>

          <router-link to="/" class="rail-back">← 归 首 页</router-link>
        </nav>

        <!-- ---- 主区:各司独立右画布 ---- -->
        <main class="console-main">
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

/* ============ 验印堂 · 登录门 ============
 * App.vue 已给 /admin* 撤掉外壳 nav/footer,gate 自撑满全屏。 */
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

/* ---- 48px 顶栏(极简、sticky) ---- */
.console-bar {
  position: sticky;
  top: 0;
  z-index: var(--z-nav);
  height: 48px;
  padding: 0 var(--space-6);
  background: var(--color-surface-1);
  border-bottom: var(--border-hair) solid var(--color-border);
  display: flex;
  align-items: center;
  gap: var(--space-6);
}
.cb-brand {
  display: inline-flex;
  align-items: center;
  gap: var(--space-3);
  text-decoration: none;
  color: var(--color-text);
}
.cb-mark {
  width: 22px;
  height: 22px;
  border: 1px solid var(--color-gold);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  padding: 1px;
}
.cb-mark img { width: 100%; height: 100%; object-fit: contain; }
.cb-name {
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: var(--text-md);
  letter-spacing: var(--tracking-wider);
  color: var(--color-text);
}
.cb-slash { color: var(--color-border-strong); font-family: var(--font-mono); }
.cb-tag {
  font-family: var(--font-mono);
  font-size: var(--text-xs);
  letter-spacing: var(--tracking-mono-xl);
  color: var(--color-gold);
}

.cb-status {
  display: inline-flex;
  align-items: center;
  gap: var(--space-3);
  padding: 0 var(--space-4);
  border-left: 1px solid var(--color-border);
  border-right: 1px solid var(--color-border);
  height: 28px;
  align-self: center;
}
.cb-dot {
  width: 6px;
  height: 6px;
  background: var(--color-gold);
  box-shadow: 0 0 8px rgba(201,162,74,0.6);
}
.cb-label {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-md);
  color: var(--color-text-muted);
}
.cb-value {
  font-family: var(--font-mono);
  font-size: var(--text-xs);
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text-2);
}

.cb-actions {
  margin-left: auto;
  display: inline-flex;
  align-items: center;
  gap: var(--space-5);
}
.cb-meta {
  font-family: var(--font-mono);
  font-size: var(--text-xs);
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text-muted);
}
.cb-logout {
  padding: 6px var(--space-4);
  background: transparent;
  border: 1px solid var(--color-border-strong);
  color: var(--color-text-2);
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  letter-spacing: var(--tracking-wider);
  cursor: pointer;
  transition: all var(--duration-fast) var(--ease-out);
}
.cb-logout:hover {
  border-color: var(--color-blood);
  color: var(--color-blood-hover);
}

/* ---- Body 双栏 ---- */
.console-body {
  flex: 1;
  display: grid;
  grid-template-columns: 220px minmax(0, 1fr);
  min-height: 0;
}

/* ---- Rail ---- */
.console-rail {
  position: sticky;
  top: 48px;
  align-self: start;
  height: calc(100vh - 48px);
  overflow-y: auto;
  background: var(--color-bg-deep);
  border-right: var(--border-hair) solid var(--color-border);
  padding: var(--space-5) 0 var(--space-4);
  display: flex;
  flex-direction: column;
}
.console-rail::-webkit-scrollbar { width: 4px; }
.console-rail::-webkit-scrollbar-track { background: transparent; }
.console-rail::-webkit-scrollbar-thumb { background: var(--color-border); }

.rail-head {
  padding: 0 var(--space-5) var(--space-5);
  display: flex;
  flex-direction: column;
  gap: var(--space-1);
  border-bottom: var(--border-hair) solid var(--color-border);
  margin-bottom: var(--space-3);
}
.rh-num {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-xl);
  color: var(--color-gold);
}
.rh-title {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-lg);
  letter-spacing: var(--tracking-widest);
  color: var(--color-text);
}

.rail-item {
  padding: var(--space-3) var(--space-4);
  display: grid;
  grid-template-columns: 20px minmax(0, 1fr) auto;
  align-items: baseline;
  gap: var(--space-2);
  text-decoration: none;
  color: var(--color-text-muted);
  transition: all var(--duration-fast) var(--ease-out);
  border-bottom: 1px solid transparent;
}
.rail-item:hover {
  color: var(--color-text-2);
  background: rgba(20, 16, 16, 0.6);
}
.rail-item.is-active {
  color: var(--color-gold);
  background: var(--color-surface-1);
  border-bottom-color: var(--color-gold);
}

.ri-num {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-md);
  color: var(--color-gold);
}
.ri-cjk {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  letter-spacing: var(--tracking-wide);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.ri-latin {
  font-family: var(--font-mono);
  font-size: 9px;
  letter-spacing: 0.12em;
  color: var(--color-text-muted);
  white-space: nowrap;
}
.rail-item.is-active .ri-latin { color: var(--color-gold-dim); }

.rail-spacer { flex: 1; min-height: var(--space-6); }

.rail-summary {
  padding: var(--space-4) var(--space-5) var(--space-3);
  border-top: var(--border-hair) solid var(--color-border);
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
}
.rs-caption {
  font-family: var(--font-mono);
  font-size: 9px;
  letter-spacing: var(--tracking-mono-xl);
  color: var(--color-text-muted);
  margin-bottom: var(--space-2);
}
.rs-row {
  display: grid;
  grid-template-columns: 32px 1fr;
  gap: var(--space-3);
  align-items: baseline;
}
.rs-k {
  font-family: var(--font-mono);
  font-size: 9px;
  letter-spacing: var(--tracking-mono-md);
  color: var(--color-gold);
}
.rs-v {
  font-family: var(--font-mono);
  font-size: 10px;
  color: var(--color-text-2);
  letter-spacing: var(--tracking-mono-sm);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.rail-back {
  padding: var(--space-3) var(--space-5) 0;
  margin-top: var(--space-3);
  border-top: var(--border-hair) solid var(--color-border);
  font-family: var(--font-mono);
  font-size: var(--text-xs);
  letter-spacing: var(--tracking-mono-lg);
  color: var(--color-text-muted);
  text-decoration: none;
  padding-bottom: var(--space-1);
}
.rail-back:hover { color: var(--color-gold); }

/* ---- Main ---- */
.console-main {
  padding: var(--space-8) var(--space-10);
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: var(--space-12);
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

/* ============ 响应式 ============
 * 用户主力宽度 ~975px（分屏），rail 220 必须撑到 900 才让位；
 * 中间宽度只压缩主区 padding 与 arc gap,rail 完整保留。 */
@media (max-width: 1240px) {
  .console-main { padding: var(--space-6) var(--space-8); gap: var(--space-10); }
}
@media (max-width: 900px) {
  .console-body { grid-template-columns: 1fr; }
  .console-rail {
    position: static;
    height: auto;
    border-right: none;
    border-bottom: var(--border-hair) solid var(--color-border);
  }
  .console-main { padding: var(--space-6) var(--space-5); }
  .cb-status { display: none; }
}
</style>
