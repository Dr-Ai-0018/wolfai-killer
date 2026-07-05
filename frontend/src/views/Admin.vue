<script setup>
import { ref, reactive, computed, onMounted, onBeforeUnmount, watch, nextTick } from 'vue'
import { adminApi } from '@/api'
import {
  formatTokenExpiry,
  mergeSelectedModels,
  showTimedToast,
} from '@/adminPanel'
import {
  fetchAdminConfig,
  getErrorMessage,
  isUnauthorizedError,
  loginAdmin,
  requestRemoteModels,
  updateAdminApiConfig,
  updateAdminModels,
  verifyAdminSession,
} from '@/adminRequests'

/* ============ 会话状态 ============ */
const isAuthenticated = ref(false)
const adminConfigured = ref(true)
const tokenExpiry = ref(null)

const loginPassword = ref('')
const loginLoading = ref(false)
const loginError = ref('')
const showPassword = ref(false)

/* ============ 配置状态 ============ */
const currentConfig = ref({
  api_url: '',
  api_key_masked: '',
  models: [],
  model_ids: [],
  default_timeout: 60,
  model_timeout_map: {},
})

const draft = reactive({ apiUrl: '', apiKey: '' })
const showApiKey = ref(false)
const saving = ref(false)
const testing = ref(false)

const fetching = ref(false)
const fetchedModels = ref([])
const selectedFetchedModels = ref([])
const newModel = ref('')

const toast = reactive({ show: false, message: '', type: 'info' })

/* 控制堂 rail 高亮的当前 section */
const activeArc = ref('api')
let sectionObserver = null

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

/* ============ 会话入口 ============ */
async function checkAdminStatus() {
  try {
    const res = await adminApi.checkStatus()
    adminConfigured.value = res.data.configured
  } catch (e) {
    // 后端不通不影响登录门渲染,只是无法验印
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
  draft.apiUrl = ''
  draft.apiKey = ''
  fetchedModels.value = []
  selectedFetchedModels.value = []
  if (!silent) showToast('已退印离堂', 'info')
}

/* ============ 配置 CRUD ============ */
async function loadConfig() {
  try {
    const snapshot = await fetchAdminConfig(adminApi)
    currentConfig.value = snapshot.currentConfig
    draft.apiUrl = snapshot.apiUrl
  } catch (error) {
    if (isUnauthorizedError(error)) handleUnauthorized()
    else showToast('调档失败', 'error')
  }
}

async function saveApiConfig() {
  if (!draft.apiUrl && !draft.apiKey) {
    showToast('填写 API 地址或密钥后再落章', 'info')
    return
  }
  saving.value = true
  try {
    await updateAdminApiConfig(adminApi, draft)
    await loadConfig()
    draft.apiKey = ''
    showToast('接口配置已落章', 'success')
  } catch (error) {
    if (isUnauthorizedError(error)) handleUnauthorized()
    else showToast(`落章失败 · ${getErrorMessage(error)}`, 'error')
  } finally {
    saving.value = false
  }
}

async function testConnection() {
  testing.value = true
  try {
    const result = await requestRemoteModels(adminApi, draft, currentConfig.value)
    if (result.missingApiUrl) { showToast(result.message, 'error'); return }
    if (result.success) showToast(`试通完成 · 探得 ${result.total} 个模型编号`, 'success')
    else showToast(`试通失败 · ${result.message}`, 'error')
  } catch (error) {
    if (isUnauthorizedError(error)) handleUnauthorized()
    else showToast(`试通失败 · ${getErrorMessage(error)}`, 'error')
  } finally {
    testing.value = false
  }
}

async function fetchRemoteModels() {
  fetching.value = true
  try {
    const result = await requestRemoteModels(adminApi, draft, currentConfig.value)
    if (result.missingApiUrl) { showToast(result.message, 'error'); return }
    if (result.success) {
      fetchedModels.value = result.models
      selectedFetchedModels.value = []
      showToast(`探得 ${result.total} 个模型编号`, 'success')
    } else {
      showToast(`调档失败 · ${result.message}`, 'error')
    }
  } catch (error) {
    if (isUnauthorizedError(error)) handleUnauthorized()
    else showToast(`调档失败 · ${getErrorMessage(error)}`, 'error')
  } finally {
    fetching.value = false
  }
}

function selectAllFetched() { selectedFetchedModels.value = [...fetchedModels.value] }
function clearFetchedSelection() { selectedFetchedModels.value = [] }

async function addSelectedModels() {
  const result = mergeSelectedModels(currentConfig.value.model_ids, selectedFetchedModels.value)
  if (result.added.length === 0) {
    showToast('所选编号已在册', 'info')
    return
  }
  currentConfig.value.model_ids = result.merged
  await saveModels()
  selectedFetchedModels.value = []
}

function addManualModel() {
  const model = newModel.value.trim()
  if (!model) return
  if (currentConfig.value.model_ids?.includes(model)) {
    showToast('该编号已在册', 'info')
    return
  }
  currentConfig.value.model_ids = [...(currentConfig.value.model_ids || []), model]
  newModel.value = ''
}

function removeModel(index) {
  currentConfig.value.model_ids.splice(index, 1)
}

async function saveModels() {
  saving.value = true
  try {
    await updateAdminModels(adminApi, currentConfig.value.model_ids)
    showToast('模型册已落章', 'success')
  } catch (error) {
    if (isUnauthorizedError(error)) handleUnauthorized()
    else showToast('落章失败', 'error')
  } finally {
    saving.value = false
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

/* ============ Rail 高亮 · IntersectionObserver ============ */
function setupSectionObserver() {
  teardownSectionObserver()
  const ids = ['arc-api', 'arc-pool', 'arc-roster', 'arc-timeout']
  const els = ids.map(id => document.getElementById(id)).filter(Boolean)
  if (!els.length) return
  sectionObserver = new IntersectionObserver(
    (entries) => {
      // 取最靠上、且 isIntersecting 的那个;若全不 intersect 保留上次
      const visible = entries
        .filter(e => e.isIntersecting)
        .sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top)
      if (visible[0]) activeArc.value = visible[0].target.id.replace('arc-', '')
    },
    { rootMargin: '-72px 0px -55% 0px', threshold: 0 }
  )
  els.forEach(el => sectionObserver.observe(el))
}

function teardownSectionObserver() {
  if (sectionObserver) {
    sectionObserver.disconnect()
    sectionObserver = null
  }
}

function scrollToArc(id, e) {
  e?.preventDefault?.()
  const el = document.getElementById(`arc-${id}`)
  if (!el) return
  el.scrollIntoView({ behavior: 'smooth', block: 'start' })
  activeArc.value = id
}

watch(isAuthenticated, async (v) => {
  if (v) {
    await nextTick()
    setupSectionObserver()
  } else {
    teardownSectionObserver()
  }
})

onMounted(checkAdminStatus)
onBeforeUnmount(teardownSectionObserver)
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

    <!-- ============ 已登录:控制堂(独立控制台布局) ============ -->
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

        <!-- ---- Rail ---- -->
        <nav class="console-rail" aria-label="控制堂 目录">
          <div class="rail-head">
            <span class="rh-num">§ 005</span>
            <span class="rh-title">控 制 堂</span>
          </div>

          <a href="#arc-api"     class="rail-item" :class="{ 'is-active': activeArc === 'api' }"     @click="scrollToArc('api', $event)">
            <span class="ri-num">01</span>
            <span class="ri-cjk">接 口 配 置</span>
            <span class="ri-latin">API</span>
          </a>
          <a href="#arc-pool"    class="rail-item" :class="{ 'is-active': activeArc === 'pool' }"    @click="scrollToArc('pool', $event)">
            <span class="ri-num">02</span>
            <span class="ri-cjk">远 程 模 型 池</span>
            <span class="ri-latin">POOL</span>
          </a>
          <a href="#arc-roster"  class="rail-item" :class="{ 'is-active': activeArc === 'roster' }"  @click="scrollToArc('roster', $event)">
            <span class="ri-num">03</span>
            <span class="ri-cjk">当 前 模 型 册</span>
            <span class="ri-latin">ROSTER {{ modelCount }}</span>
          </a>
          <a href="#arc-timeout" class="rail-item" :class="{ 'is-active': activeArc === 'timeout' }" @click="scrollToArc('timeout', $event)">
            <span class="ri-num">04</span>
            <span class="ri-cjk">超 时 策 略</span>
            <span class="ri-latin">TIMEOUT</span>
          </a>

          <!-- 灰占位:提示后续要接的模块 -->
          <div class="rail-item is-ghost" aria-disabled="true">
            <span class="ri-num">05</span>
            <span class="ri-cjk">日 志 追 踪</span>
            <span class="ri-latin">SOON</span>
          </div>
          <div class="rail-item is-ghost" aria-disabled="true">
            <span class="ri-num">06</span>
            <span class="ri-cjk">用 量 统 计</span>
            <span class="ri-latin">SOON</span>
          </div>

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

        <!-- ---- 主区 ---- -->
        <main class="console-main">

          <!-- ===== 01 接口配置 ===== -->
          <section id="arc-api" class="arc">
            <div class="arc-head">
              <span class="ah-num">#01</span>
              <h2 class="ah-title">接 口 配 置</h2>
              <span class="ah-rule" aria-hidden="true"></span>
              <span class="ah-latin">API · KEY</span>
            </div>

            <div class="arc-body">
              <div class="arc-row">
                <span class="ar-label">接 口 地 址</span>
                <input v-model="draft.apiUrl" type="url" class="ar-input"
                       placeholder="https://api.openai.com/v1" />
                <span class="ar-current" :title="currentConfig.api_url">
                  当 前 · <em>{{ maskUrl(currentConfig.api_url) }}</em>
                </span>
              </div>

              <div class="arc-row">
                <span class="ar-label">接 口 密 钥</span>
                <div class="ar-input-wrap">
                  <input v-model="draft.apiKey"
                         :type="showApiKey ? 'text' : 'password'"
                         class="ar-input"
                         placeholder="sk-••••••••••••" />
                  <button type="button" class="ar-toggle"
                          :aria-label="showApiKey ? '隐藏密钥' : '显示密钥'"
                          @click="showApiKey = !showApiKey">{{ showApiKey ? '隐' : '显' }}</button>
                </div>
                <span class="ar-current">当 前 · <em>{{ currentConfig.api_key_masked || '未 设 定' }}</em></span>
              </div>

              <div class="arc-actions">
                <button class="btn btn-hair" :disabled="testing" @click="testConnection">
                  {{ testing ? '试 通 中 …' : '试 通 连 接' }}
                </button>
                <button class="btn btn-gold" :disabled="saving" @click="saveApiConfig">
                  {{ saving ? '落 章 中 …' : '落 章 保 存' }}
                </button>
              </div>
            </div>
          </section>

          <!-- ===== 02 远程模型池 ===== -->
          <section id="arc-pool" class="arc">
            <div class="arc-head">
              <span class="ah-num">#02</span>
              <h2 class="ah-title">远 程 模 型 池</h2>
              <span class="ah-rule" aria-hidden="true"></span>
              <span class="ah-tag" v-if="fetchedModels.length">
                <em>{{ fetchedModels.length }}</em>&nbsp;个 编号 · 已 拣 <em>{{ selectedFetchedModels.length }}</em>
              </span>
              <span class="ah-latin">REMOTE · POOL</span>
              <div class="ah-actions">
                <button class="btn btn-blood" :disabled="fetching" @click="fetchRemoteModels">
                  {{ fetching ? '探 询 中 …' : (fetchedModels.length ? '再 次 探 询' : '探 询 远 程') }}
                </button>
              </div>
            </div>

            <div class="arc-body">
              <div v-if="!fetchedModels.length" class="pool-empty">
                尚未探询 · 点击右上「探 询 远 程」向已配接口取得编号列表。
              </div>

              <div v-else class="pool">
                <div class="pool-bar">
                  <button type="button" class="pool-op" @click="selectAllFetched">全 拣</button>
                  <button type="button" class="pool-op" @click="clearFetchedSelection">清 拣</button>
                  <span class="pool-bar-rule" aria-hidden="true"></span>
                  <button class="btn btn-gold btn-sm" :disabled="selectedFetchedModels.length === 0"
                          @click="addSelectedModels">
                    拣 {{ selectedFetchedModels.length }} 个 入 册
                  </button>
                </div>
                <div class="pool-grid">
                  <label v-for="model in fetchedModels" :key="model" class="pool-row"
                         :class="{ 'is-picked': selectedFetchedModels.includes(model), 'is-in-roster': currentConfig.model_ids?.includes(model) }">
                    <input type="checkbox" :value="model" v-model="selectedFetchedModels" class="pool-cb" />
                    <span class="pool-name">{{ model }}</span>
                    <span class="pool-tag" v-if="currentConfig.model_ids?.includes(model)">在 册</span>
                  </label>
                </div>
              </div>
            </div>
          </section>

          <!-- ===== 03 当前模型册 ===== -->
          <section id="arc-roster" class="arc">
            <div class="arc-head">
              <span class="ah-num">#03</span>
              <h2 class="ah-title">当 前 模 型 册</h2>
              <span class="ah-rule" aria-hidden="true"></span>
              <span class="ah-tag"><em>{{ modelCount }}</em>&nbsp;个 在 册</span>
              <span class="ah-latin">ROSTER</span>
              <div class="ah-actions">
                <button class="btn btn-gold btn-sm" :disabled="saving" @click="saveModels">
                  {{ saving ? '落 章 中 …' : '落 章 保 存' }}
                </button>
              </div>
            </div>

            <div class="arc-body">
              <div v-if="!modelCount" class="roster-empty">
                册中空空 · 请由远程池拣选,或手工添录。
              </div>
              <div v-else class="roster-grid">
                <span v-for="(model, index) in currentConfig.model_ids" :key="model + index" class="mchip">
                  <span class="mchip-idx">{{ String(index + 1).padStart(2, '0') }}</span>
                  <span class="mchip-name">{{ model }}</span>
                  <button type="button" class="mchip-del" :aria-label="`除册 ${model}`" @click="removeModel(index)">✕</button>
                </span>
              </div>

              <div class="add-row">
                <span class="ar-label">手 工 添 录</span>
                <input v-model="newModel" class="ar-input"
                       placeholder="填入模型编号 · 回车即添"
                       @keyup.enter="addManualModel" />
                <button class="btn btn-hair btn-sm" :disabled="!newModel.trim()" @click="addManualModel">添 录</button>
              </div>
            </div>
          </section>

          <!-- ===== 04 超时策略 ===== -->
          <section id="arc-timeout" class="arc">
            <div class="arc-head">
              <span class="ah-num">#04</span>
              <h2 class="ah-title">超 时 策 略</h2>
              <span class="ah-rule" aria-hidden="true"></span>
              <span class="ah-tag ah-tag-lock"><em>READONLY</em> · config.yaml</span>
              <span class="ah-latin">TIMEOUT</span>
            </div>

            <div class="arc-body">
              <div class="tt-grid">
                <!-- 左:默认值大字 -->
                <div class="tt-default">
                  <span class="tt-cap">默 认 超 时</span>
                  <div class="tt-big">
                    <span class="tt-num">{{ currentConfig.default_timeout }}</span>
                    <span class="tt-unit">s</span>
                  </div>
                  <span class="tt-hint">未在特定表内的模型,统一按此。</span>
                </div>

                <!-- 右:特定表 -->
                <div class="tt-table">
                  <div class="tt-th">
                    <span>模 型 编 号</span>
                    <span>特 定 超 时</span>
                  </div>
                  <div v-if="timeoutMapCount === 0" class="tt-empty">无 · 特定 策略</div>
                  <div v-else class="tt-rows">
                    <div v-for="(t, m) in currentConfig.model_timeout_map" :key="m" class="tt-row">
                      <span class="tt-model">{{ m }}</span>
                      <span class="tt-sec">{{ t }}<em>s</em></span>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </section>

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
 * App.vue 已给 /admin 撤掉外壳 nav/footer,gate 自撑满全屏。 */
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
.rail-item.is-ghost {
  color: var(--color-text-dim);
  cursor: not-allowed;
  opacity: 0.5;
}
.rail-item.is-ghost:hover { background: transparent; }

.ri-num {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-md);
  color: var(--color-gold);
}
.rail-item.is-ghost .ri-num { color: var(--color-text-dim); }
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

/* ============ Arc(section) 通用 ============ */
.arc { scroll-margin-top: 64px; }

.arc-head {
  display: flex;
  align-items: center;
  gap: var(--space-4);
  padding: 0 0 var(--space-3);
  border-bottom: var(--border-hair) solid var(--color-border-strong);
  margin-bottom: var(--space-5);
  min-height: 32px;
}
.ah-num {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-xl);
  color: var(--color-gold);
  flex-shrink: 0;
}
.ah-title {
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: var(--text-lg);
  color: var(--color-text);
  letter-spacing: var(--tracking-widest);
  line-height: 1;
  flex-shrink: 0;
}
.ah-rule {
  flex: 1;
  height: 1px;
  background: var(--color-border);
  min-width: 24px;
}
.ah-tag {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-xs);
  letter-spacing: var(--tracking-wide);
  color: var(--color-text-muted);
  flex-shrink: 0;
}
.ah-tag em {
  font-style: normal;
  font-family: var(--font-mono);
  color: var(--color-gold);
  letter-spacing: var(--tracking-mono-sm);
}
.ah-tag-lock em { color: var(--color-moonlight); }
.ah-latin {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-md);
  color: var(--color-text-muted);
  flex-shrink: 0;
}
.ah-actions {
  display: inline-flex;
  gap: var(--space-2);
  margin-left: var(--space-3);
  flex-shrink: 0;
}

/* ============ 表单行(接口 section) ============ */
.arc-body { display: flex; flex-direction: column; }
.arc-row {
  display: grid;
  grid-template-columns: 88px minmax(0, 1fr) 260px;
  gap: var(--space-5);
  align-items: center;
  padding: var(--space-3) 0;
  border-bottom: var(--border-hair) solid var(--color-border);
}
.arc-row + .arc-row { }
.ar-label {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  letter-spacing: var(--tracking-wider);
  color: var(--color-text-muted);
}
.ar-input {
  width: 100%;
  padding: var(--space-2) var(--space-3);
  background: var(--color-surface-3);
  border: none;
  border-bottom: var(--border-hair) solid var(--color-border-strong);
  outline: none;
  font-family: var(--font-mono);
  font-size: var(--text-sm);
  color: var(--color-text);
  letter-spacing: var(--tracking-mono-sm);
  transition: border-color var(--duration-fast) var(--ease-out);
}
.ar-input:focus { border-bottom-color: var(--color-gold); }
.ar-input::placeholder { color: var(--color-text-dim); letter-spacing: var(--tracking-mono-md); }

.ar-input-wrap {
  display: flex;
  align-items: stretch;
  background: var(--color-surface-3);
  border-bottom: var(--border-hair) solid var(--color-border-strong);
  transition: border-color var(--duration-fast) var(--ease-out);
}
.ar-input-wrap:focus-within { border-bottom-color: var(--color-gold); }
.ar-input-wrap .ar-input { border-bottom: none; background: transparent; }
.ar-toggle {
  padding: 0 var(--space-3);
  background: transparent;
  border: none;
  color: var(--color-text-muted);
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  cursor: pointer;
  letter-spacing: var(--tracking-wider);
}
.ar-toggle:hover { color: var(--color-gold); }

.ar-current {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-xs);
  color: var(--color-text-muted);
  letter-spacing: var(--tracking-wide);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.ar-current em {
  font-style: normal;
  font-family: var(--font-mono);
  color: var(--color-text-2);
  letter-spacing: var(--tracking-mono-sm);
}

.arc-actions {
  display: flex;
  justify-content: flex-end;
  gap: var(--space-3);
  padding-top: var(--space-4);
}

/* ============ 按钮 ============ */
.btn {
  padding: 8px var(--space-5);
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: var(--text-sm);
  letter-spacing: var(--tracking-widest);
  border: none;
  cursor: pointer;
  transition: all var(--duration-fast) var(--ease-out);
  white-space: nowrap;
}
.btn:disabled { opacity: 0.4; cursor: not-allowed; }
.btn-sm { padding: 6px var(--space-4); font-size: var(--text-xs); }

.btn-gold {
  background: var(--color-gold);
  color: var(--color-bg);
}
.btn-gold:hover:not(:disabled) { background: var(--color-text); }

.btn-blood {
  background: var(--color-blood);
  color: var(--color-text);
}
.btn-blood:hover:not(:disabled) { background: var(--color-blood-hover); }

.btn-hair {
  background: transparent;
  color: var(--color-text-2);
  border-bottom: 1px solid var(--color-border-strong);
  padding-bottom: 7px;
}
.btn-hair.btn-sm { padding-bottom: 5px; }
.btn-hair:hover:not(:disabled) { color: var(--color-gold); border-bottom-color: var(--color-gold); }

/* ============ 远程池 ============ */
.pool-empty {
  padding: var(--space-6);
  text-align: center;
  border: var(--border-hair) dashed var(--color-border-strong);
  background: var(--color-surface-3);
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  color: var(--color-text-muted);
  letter-spacing: var(--tracking-wide);
}
.pool-bar {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  padding: var(--space-2) 0 var(--space-3);
  border-bottom: var(--border-hair) solid var(--color-border);
  margin-bottom: var(--space-3);
}
.pool-op {
  padding: 4px var(--space-3);
  background: transparent;
  color: var(--color-text-muted);
  font-family: var(--font-serif-cjk);
  font-size: var(--text-xs);
  letter-spacing: var(--tracking-wider);
  border: 1px solid var(--color-border);
  cursor: pointer;
  transition: all var(--duration-fast) var(--ease-out);
}
.pool-op:hover { color: var(--color-gold); border-color: var(--color-border-strong); }
.pool-bar-rule { flex: 1; height: 1px; background: var(--color-border); }

.pool-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(240px, 1fr));
  gap: 0;
  border-top: var(--border-hair) solid var(--color-border);
}
.pool-row {
  display: grid;
  grid-template-columns: 20px minmax(0, 1fr) auto;
  align-items: center;
  gap: var(--space-3);
  padding: var(--space-2) var(--space-3);
  cursor: pointer;
  transition: background var(--duration-fast) var(--ease-out);
  border-bottom: var(--border-hair) solid var(--color-border);
}
.pool-row:hover { background: var(--color-surface-1); }
.pool-row.is-picked { background: rgba(201, 162, 74, 0.06); }
.pool-cb {
  appearance: none;
  width: 14px;
  height: 14px;
  border: 1px solid var(--color-border-strong);
  background: var(--color-surface-3);
  cursor: pointer;
  position: relative;
  transition: all var(--duration-fast) var(--ease-out);
}
.pool-cb:checked { background: var(--color-gold); border-color: var(--color-gold); }
.pool-cb:checked::after {
  content: '';
  position: absolute;
  left: 3px; top: 0;
  width: 4px; height: 8px;
  border-right: 2px solid var(--color-bg);
  border-bottom: 2px solid var(--color-bg);
  transform: rotate(45deg);
}
.pool-name {
  font-family: var(--font-mono);
  font-size: var(--text-sm);
  color: var(--color-text-2);
  letter-spacing: var(--tracking-mono-sm);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.pool-tag {
  font-family: var(--font-mono);
  font-size: 9px;
  letter-spacing: var(--tracking-mono-md);
  color: var(--color-gold);
  padding: 2px var(--space-2);
  border: 1px solid var(--color-gold-dim);
  white-space: nowrap;
}

/* ============ 模型册 ============ */
.roster-empty {
  padding: var(--space-6);
  text-align: center;
  border: var(--border-hair) dashed var(--color-border-strong);
  background: var(--color-surface-3);
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  color: var(--color-text-muted);
  letter-spacing: var(--tracking-wide);
  margin-bottom: var(--space-4);
}
.roster-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
  gap: 0;
  margin-bottom: var(--space-4);
  border-top: var(--border-hair) solid var(--color-border);
}
.mchip {
  display: grid;
  grid-template-columns: 28px minmax(0, 1fr) 20px;
  align-items: center;
  gap: var(--space-3);
  padding: var(--space-2) var(--space-3);
  background: var(--color-surface-3);
  border-bottom: var(--border-hair) solid var(--color-border);
  transition: all var(--duration-fast) var(--ease-out);
}
.mchip:hover {
  background: var(--color-surface-1);
  box-shadow: var(--mat-edge-gold-hover);
}
.mchip-idx {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-md);
  color: var(--color-gold);
}
.mchip-name {
  font-family: var(--font-mono);
  font-size: var(--text-sm);
  color: var(--color-text);
  letter-spacing: var(--tracking-mono-sm);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.mchip-del {
  background: transparent;
  color: var(--color-text-dim);
  font-size: 11px;
  border: none;
  padding: 0;
  cursor: pointer;
  transition: color var(--duration-fast) var(--ease-out);
}
.mchip:hover .mchip-del { color: var(--color-blood-hover); }

.add-row {
  display: grid;
  grid-template-columns: 88px minmax(0, 1fr) auto;
  gap: var(--space-4);
  align-items: center;
  padding: var(--space-3) 0 0;
  border-top: var(--border-hair) solid var(--color-border);
}

/* ============ 超时策略 ============ */
.tt-grid {
  display: grid;
  grid-template-columns: 240px minmax(0, 1fr);
  gap: var(--space-10);
  align-items: start;
}
.tt-default {
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
  padding: var(--space-4) var(--space-5);
  background: var(--color-surface-3);
  border-bottom: 2px solid var(--color-gold);
  position: relative;
  overflow: hidden;
}
.tt-default::before {
  content: '';
  position: absolute;
  inset: 0;
  pointer-events: none;
  background-image: var(--mat-etched);
  opacity: 0.9;
}
.tt-default > * { position: relative; }
.tt-cap {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-xl);
  color: var(--color-text-muted);
}
.tt-big {
  display: flex;
  align-items: baseline;
  gap: var(--space-2);
}
.tt-num {
  font-family: var(--font-serif-latin);
  font-weight: 400;
  font-size: var(--text-4xl);
  color: var(--color-gold);
  line-height: 1;
}
.tt-unit {
  font-family: var(--font-mono);
  font-size: var(--text-md);
  color: var(--color-text-muted);
  letter-spacing: var(--tracking-mono-sm);
}
.tt-hint {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-xs);
  color: var(--color-text-muted);
  letter-spacing: var(--tracking-wide);
  line-height: var(--leading-relaxed);
}

.tt-table {
  border-top: var(--border-hair) solid var(--color-border-strong);
}
.tt-th {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: var(--space-4);
  padding: var(--space-2) var(--space-3);
  background: var(--color-surface-3);
  border-bottom: var(--border-hair) solid var(--color-border-strong);
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-md);
  color: var(--color-text-muted);
}
.tt-th > span:last-child { text-align: right; }
.tt-empty {
  padding: var(--space-4) var(--space-3);
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  color: var(--color-text-dim);
  letter-spacing: var(--tracking-wide);
  text-align: center;
}
.tt-rows { display: flex; flex-direction: column; }
.tt-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: var(--space-4);
  padding: var(--space-2) var(--space-3);
  border-bottom: var(--border-hair) solid var(--color-border);
  transition: background var(--duration-fast) var(--ease-out);
}
.tt-row:hover { background: var(--color-surface-1); }
.tt-model {
  font-family: var(--font-mono);
  font-size: var(--text-sm);
  color: var(--color-text-2);
  letter-spacing: var(--tracking-mono-sm);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.tt-sec {
  font-family: var(--font-mono);
  font-size: var(--text-sm);
  color: var(--color-gold);
  letter-spacing: var(--tracking-mono-sm);
  text-align: right;
}
.tt-sec em {
  font-style: normal;
  color: var(--color-text-muted);
  margin-left: 2px;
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
 * 中间宽度只压缩 arc-row 的第三列（当前值下沉一行），rail 完整保留。 */
@media (max-width: 1240px) {
  .arc-row { grid-template-columns: 88px minmax(0, 1fr); }
  .arc-row .ar-current {
    grid-column: 2 / -1;
    padding-left: 0;
  }
  .tt-grid { grid-template-columns: 220px minmax(0, 1fr); gap: var(--space-6); }
  .console-main { padding: var(--space-6) var(--space-8); gap: var(--space-10); }
}
@media (max-width: 1040px) {
  .tt-grid { grid-template-columns: 1fr; }
  .arc-head { flex-wrap: wrap; row-gap: var(--space-2); }
  .ah-latin { order: 3; }
  .ah-actions { margin-left: auto; }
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
