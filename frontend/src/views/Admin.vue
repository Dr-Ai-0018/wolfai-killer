<script setup>
import { ref, reactive, computed, onMounted } from 'vue'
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

onMounted(checkAdminStatus)
</script>

<template>
  <div class="admin">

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
    <template v-else>
      <header class="page-head">
        <div class="ph-left">
          <div class="chapter-marker">
            <span>§ 005</span>
            <span class="cm-sep">·</span>
            <span>CONTROL</span>
          </div>
          <h1 class="page-title">控 制 堂</h1>
        </div>
        <p class="page-lede">
          系统配置 · 模型册 · 试通<br>
          <span class="ph-expiry" v-if="expiryText">验印有效至 {{ expiryText }}</span>
        </p>
      </header>

      <div class="admin-layout">

        <!-- ============ 主栏 ============ -->
        <div class="admin-main">

          <!-- § I 接口配置 -->
          <section class="section">
            <div class="section-head">
              <span class="section-num">§ I</span>
              <h2 class="section-title">接 口 配 置</h2>
              <span class="section-rule"></span>
              <span class="section-latin">API · KEY</span>
            </div>

            <div class="form-grid">
              <div class="form-field">
                <label class="ff-label">接 口 地 址</label>
                <input v-model="draft.apiUrl" type="url" class="ff-input"
                       placeholder="https://api.openai.com/v1" />
                <p class="ff-hint">当前 · <span class="ff-mono">{{ maskUrl(currentConfig.api_url) }}</span></p>
              </div>

              <div class="form-field">
                <label class="ff-label">接 口 密 钥</label>
                <div class="ff-input-wrap">
                  <input v-model="draft.apiKey"
                         :type="showApiKey ? 'text' : 'password'"
                         class="ff-input"
                         placeholder="sk-••••••••••••" />
                  <button type="button" class="ff-toggle"
                          :aria-label="showApiKey ? '隐藏密钥' : '显示密钥'"
                          @click="showApiKey = !showApiKey">{{ showApiKey ? '隐' : '显' }}</button>
                </div>
                <p class="ff-hint">当前 · <span class="ff-mono">{{ currentConfig.api_key_masked || '未 设 定' }}</span></p>
              </div>
            </div>

            <div class="cta-row">
              <button class="cta cta-gold" :disabled="saving" @click="saveApiConfig">
                {{ saving ? '落 章 中 …' : '落 章 保 存' }}
              </button>
              <button class="cta cta-hair" :disabled="testing" @click="testConnection">
                {{ testing ? '试 通 中 …' : '试 通 连 接' }}
              </button>
            </div>
          </section>

          <!-- § II 远程模型池 -->
          <section class="section">
            <div class="section-head">
              <span class="section-num">§ II</span>
              <h2 class="section-title">远 程 模 型 池</h2>
              <span class="section-rule"></span>
              <span class="section-latin">REMOTE · POOL</span>
            </div>

            <p class="section-lede">
              向已配接口探询,取得远端可用编号,再拣选入册。
            </p>

            <div class="cta-row">
              <button class="cta cta-blood" :disabled="fetching" @click="fetchRemoteModels">
                {{ fetching ? '探 询 中 …' : '探 询 远 程' }}
              </button>
            </div>

            <div v-if="fetchedModels.length > 0" class="pool">
              <div class="pool-head">
                <span class="pool-count">探得 <b>{{ fetchedModels.length }}</b> 个编号</span>
                <span class="pool-sel">已 拣 <b>{{ selectedFetchedModels.length }}</b></span>
                <span class="pool-rule"></span>
                <button type="button" class="pool-op" @click="selectAllFetched">全 拣</button>
                <button type="button" class="pool-op" @click="clearFetchedSelection">清 拣</button>
              </div>
              <div class="pool-list">
                <label v-for="model in fetchedModels" :key="model" class="pool-row">
                  <input type="checkbox" :value="model" v-model="selectedFetchedModels" class="pool-cb" />
                  <span class="pool-name">{{ model }}</span>
                </label>
              </div>
              <div class="cta-row">
                <button class="cta cta-gold" :disabled="selectedFetchedModels.length === 0"
                        @click="addSelectedModels">
                  拣 {{ selectedFetchedModels.length }} 个入 册
                </button>
              </div>
            </div>
          </section>

          <!-- § III 当前模型册 -->
          <section class="section">
            <div class="section-head is-sub">
              <span class="section-num">§ III</span>
              <h2 class="section-title">当 前 模 型 册</h2>
              <span class="section-rule"></span>
              <span class="section-latin">ROSTER · {{ modelCount }}</span>
            </div>

            <div v-if="!modelCount" class="empty-plate">
              册中空空 · 请由远程池拣选,或手工添录。
            </div>
            <div v-else class="chip-plate">
              <span v-for="(model, index) in currentConfig.model_ids" :key="model + index" class="model-chip">
                <span class="mc-name">{{ model }}</span>
                <button type="button" class="mc-del" :aria-label="`除册 ${model}`" @click="removeModel(index)">✕</button>
              </span>
            </div>

            <div class="add-row">
              <input v-model="newModel" class="ff-input"
                     placeholder="手工添录模型编号 …"
                     @keyup.enter="addManualModel" />
              <button class="cta cta-hair" :disabled="!newModel.trim()" @click="addManualModel">添 录</button>
            </div>

            <div class="cta-row">
              <button class="cta cta-gold" :disabled="saving" @click="saveModels">
                {{ saving ? '落 章 中 …' : '落 章 保 存 模 型 册' }}
              </button>
            </div>
          </section>

          <!-- § IV 超时策略 -->
          <section class="section">
            <div class="section-head is-sub">
              <span class="section-num">§ IV</span>
              <h2 class="section-title">超 时 策 略</h2>
              <span class="section-rule"></span>
              <span class="section-latin">TIMEOUT · READONLY</span>
            </div>
            <p class="section-lede">默认与模型特定超时,均由后端 <code>config.yaml</code> 落定,此处只作查阅。</p>

            <div class="timeout-grid">
              <div class="tg-cell">
                <span class="tg-label">默 认 超 时</span>
                <span class="tg-value">{{ currentConfig.default_timeout }} <em>s</em></span>
              </div>
              <div class="tg-cell tg-map">
                <span class="tg-label">模 型 特 定 · {{ timeoutMapCount }}</span>
                <div v-if="timeoutMapCount === 0" class="tg-empty">无特定策略</div>
                <div v-else class="tg-list">
                  <div v-for="(t, m) in currentConfig.model_timeout_map" :key="m" class="tg-row">
                    <span class="tg-model">{{ m }}</span>
                    <span class="tg-sec">{{ t }}<em>s</em></span>
                  </div>
                </div>
              </div>
            </div>
          </section>
        </div>

        <!-- ============ 案卷侧栏 ============ -->
        <aside class="admin-side">
          <div class="case-panel">
            <div class="cp-verdict is-good">
              <div class="cv-seal" aria-hidden="true">
                <span class="cv-seal-glyph">印</span>
              </div>
              <span class="cv-camp">已 就 位</span>
              <span class="cv-latin">IN SEDES</span>
            </div>

            <dl class="cp-rows">
              <div class="cp-row"><dt>验印</dt><dd>{{ expiryText || '会 话 生 效 中' }}</dd></div>
              <div class="cp-row"><dt>接口</dt><dd class="dd-mono">{{ maskUrl(currentConfig.api_url) }}</dd></div>
              <div class="cp-row"><dt>密钥</dt><dd class="dd-mono">{{ currentConfig.api_key_masked || '未 设 定' }}</dd></div>
              <div class="cp-row"><dt>模型</dt><dd>{{ modelCount }} 个编号在册</dd></div>
              <div class="cp-row"><dt>超时</dt><dd>默认 {{ currentConfig.default_timeout }}s · 特定 {{ timeoutMapCount }} 条</dd></div>
            </dl>

            <div class="cp-danger">
              <span class="cp-danger-label">离 堂</span>
              <button class="cta cta-danger" @click="handleLogout(false)">退 印 离 堂</button>
            </div>
          </div>
        </aside>
      </div>
    </template>

    <!-- ============ Toast ============ -->
    <transition name="toast">
      <div v-if="toast.show" class="toast" :class="`is-${toast.type}`">
        <span class="toast-mark">✦</span>{{ toast.message }}
      </div>
    </transition>

  </div>
</template>

<style scoped>
.admin {
  max-width: var(--page-max);
  margin: 0 auto;
  padding: var(--space-12) var(--page-pad-x) var(--space-25);
}

/* ============ 验印堂 · 登录门 ============ */
.login-gate {
  min-height: calc(100vh - 200px);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: var(--space-16) 0;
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

/* ============ 页头 ============ */
.page-head {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: var(--space-10);
  padding: var(--space-4) 0 var(--space-12);
  border-bottom: var(--border-hair) solid var(--color-border);
  margin-bottom: var(--space-12);
}
.chapter-marker {
  font-family: var(--font-mono);
  font-size: var(--text-sm);
  letter-spacing: var(--tracking-mono-xl);
  color: var(--color-gold);
  margin-bottom: var(--space-5);
  display: flex;
  align-items: baseline;
  gap: var(--space-4);
}
.cm-sep { color: var(--color-border-strong); }
.page-title {
  font-family: var(--font-serif);
  font-weight: 500;
  font-size: var(--text-5xl);
  letter-spacing: var(--tracking-widest);
  color: var(--color-text);
  line-height: 1;
}
.page-lede {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-base);
  color: var(--color-text-muted);
  line-height: var(--leading-relaxed);
  text-align: right;
  flex-shrink: 0;
}
.ph-expiry {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-gold-dim);
}

/* ============ 双栏 ============ */
.admin-layout {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 316px;
  gap: var(--space-14);
}
.admin-main {
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: var(--space-16);
}

/* ============ Section 通用 ============ */
.section-head {
  display: flex;
  align-items: baseline;
  gap: var(--space-6);
  margin-bottom: var(--space-6);
}
.section-num {
  font-family: var(--font-mono);
  font-size: var(--text-sm);
  letter-spacing: var(--tracking-mono-xl);
  color: var(--color-gold);
}
.section-title {
  font-family: var(--font-serif);
  font-weight: 500;
  font-size: var(--text-2xl);
  color: var(--color-text);
  letter-spacing: var(--tracking-wide);
}
.section-rule { flex: 1; height: 1px; background: var(--color-border-strong); }
.section-latin {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-md);
  color: var(--color-text-muted);
}
.section-lede {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-md);
  color: var(--color-text-muted);
  letter-spacing: var(--tracking-wide);
  line-height: var(--leading-relaxed);
  margin-bottom: var(--space-6);
}
.section-lede code {
  font-family: var(--font-mono);
  font-size: var(--text-xs);
  color: var(--color-gold);
  letter-spacing: var(--tracking-mono-sm);
}

/* ============ 表单 ============ */
.form-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: var(--space-8);
  margin-bottom: var(--space-6);
}
.form-field { display: flex; flex-direction: column; gap: var(--space-2); }
.ff-label {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-xl);
  color: var(--color-text-muted);
}
.ff-input-wrap {
  display: flex;
  align-items: stretch;
  border-bottom: var(--border-hair) solid var(--color-border-strong);
  background: var(--color-surface-3);
  transition: border-color var(--duration-fast) var(--ease-out);
}
.ff-input-wrap:focus-within { border-bottom-color: var(--color-gold); }
.ff-input {
  flex: 1;
  padding: var(--space-3) var(--space-4);
  background: var(--color-surface-3);
  border: none;
  border-bottom: var(--border-hair) solid var(--color-border-strong);
  outline: none;
  font-family: var(--font-mono);
  font-size: var(--text-base);
  color: var(--color-text);
  letter-spacing: var(--tracking-mono-sm);
  transition: border-color var(--duration-fast) var(--ease-out);
}
.ff-input-wrap .ff-input { border-bottom: none; }
.ff-input:focus { border-bottom-color: var(--color-gold); }
.ff-input::placeholder {
  color: var(--color-text-dim);
  letter-spacing: var(--tracking-mono-md);
}
.ff-toggle {
  padding: 0 var(--space-4);
  background: transparent;
  color: var(--color-text-muted);
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  letter-spacing: var(--tracking-wider);
  border: none;
}
.ff-toggle:hover { color: var(--color-gold); }
.ff-hint {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-xs);
  color: var(--color-text-muted);
  letter-spacing: var(--tracking-wide);
}
.ff-mono {
  font-family: var(--font-mono);
  font-size: 10px;
  color: var(--color-text-2);
  letter-spacing: var(--tracking-mono-sm);
}

/* ============ CTA ============ */
.cta-row {
  display: flex;
  gap: var(--space-4);
  flex-wrap: wrap;
}
.cta {
  padding: var(--space-3) var(--space-8);
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: var(--text-base);
  letter-spacing: var(--tracking-widest);
  border: none;
  cursor: pointer;
  transition: all var(--duration-fast) var(--ease-out);
}
.cta:disabled { opacity: 0.4; cursor: not-allowed; }

.cta-gold {
  background: var(--color-gold);
  color: var(--color-bg);
}
.cta-gold:hover:not(:disabled) {
  background: var(--color-text);
}
.cta-blood {
  background: var(--color-blood);
  color: var(--color-text);
}
.cta-blood:hover:not(:disabled) { background: var(--color-blood-hover); }
.cta-hair {
  background: transparent;
  color: var(--color-text-2);
  border-bottom: 2px solid var(--color-border-strong);
  padding-bottom: calc(var(--space-3) - 2px);
}
.cta-hair:hover:not(:disabled) {
  color: var(--color-gold);
  border-bottom-color: var(--color-gold);
}
.cta-danger {
  width: 100%;
  background: transparent;
  color: var(--color-blood-hover);
  border-bottom: 2px solid var(--color-blood);
  padding-bottom: calc(var(--space-3) - 2px);
}
.cta-danger:hover {
  background: var(--color-blood);
  color: var(--color-text);
  border-bottom-color: var(--color-blood-hover);
}

/* ============ 远程模型池 ============ */
.pool { margin-top: var(--space-6); }
.pool-head {
  display: flex;
  align-items: baseline;
  gap: var(--space-4);
  padding: var(--space-3) 0;
  border-bottom: var(--border-hair) solid var(--color-border);
}
.pool-count,
.pool-sel {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  color: var(--color-text-muted);
  letter-spacing: var(--tracking-wide);
}
.pool-count b,
.pool-sel b {
  color: var(--color-gold);
  font-family: var(--font-mono);
  font-size: var(--text-base);
  letter-spacing: var(--tracking-mono-sm);
  margin: 0 4px;
}
.pool-rule { flex: 1; height: 1px; background: var(--color-border); }
.pool-op {
  padding: 2px var(--space-3);
  background: transparent;
  color: var(--color-text-muted);
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  letter-spacing: var(--tracking-wider);
  border: none;
}
.pool-op:hover { color: var(--color-gold); }

.pool-list {
  max-height: 260px;
  overflow-y: auto;
  padding: var(--space-2) 0;
  border-bottom: var(--border-hair) solid var(--color-border);
  margin-bottom: var(--space-5);
}
.pool-list::-webkit-scrollbar { width: 6px; }
.pool-list::-webkit-scrollbar-track { background: var(--color-surface-3); }
.pool-list::-webkit-scrollbar-thumb { background: var(--color-border-strong); }

.pool-row {
  display: grid;
  grid-template-columns: 20px 1fr;
  align-items: center;
  gap: var(--space-3);
  padding: var(--space-2) var(--space-3);
  cursor: pointer;
  transition: background var(--duration-fast) var(--ease-out);
}
.pool-row:hover { background: var(--color-surface-3); }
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
.pool-cb:checked {
  background: var(--color-gold);
  border-color: var(--color-gold);
}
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

/* ============ 当前模型 chips ============ */
.empty-plate {
  padding: var(--space-8);
  text-align: center;
  border: var(--border-hair) dashed var(--color-border-strong);
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  color: var(--color-text-muted);
  letter-spacing: var(--tracking-wide);
  margin-bottom: var(--space-5);
}
.chip-plate {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2);
  padding: var(--space-5);
  background: var(--color-surface-3);
  border-bottom: var(--border-hair) solid var(--color-border);
  margin-bottom: var(--space-5);
  min-height: 80px;
  align-content: flex-start;
}
.model-chip {
  display: inline-flex;
  align-items: center;
  gap: var(--space-2);
  padding: 6px var(--space-3);
  background: var(--color-surface-1);
  border-bottom: 1px solid var(--color-border-strong);
  transition: all var(--duration-fast) var(--ease-out);
}
.model-chip:hover {
  border-bottom-color: var(--color-gold-dim);
}
.mc-name {
  font-family: var(--font-mono);
  font-size: var(--text-sm);
  color: var(--color-text);
  letter-spacing: var(--tracking-mono-sm);
}
.mc-del {
  background: transparent;
  color: var(--color-text-dim);
  font-size: 10px;
  border: none;
  padding: 0;
  cursor: pointer;
  transition: color var(--duration-fast) var(--ease-out);
}
.model-chip:hover .mc-del { color: var(--color-blood-hover); }

.add-row {
  display: flex;
  gap: var(--space-3);
  margin-bottom: var(--space-5);
}
.add-row .ff-input { flex: 1; }

/* ============ 超时策略 ============ */
.timeout-grid {
  display: grid;
  grid-template-columns: 200px minmax(0, 1fr);
  gap: var(--space-8);
}
.tg-cell {
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
}
.tg-label {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-xl);
  color: var(--color-text-muted);
}
.tg-value {
  font-family: var(--font-serif);
  font-weight: 400;
  font-size: var(--text-3xl);
  color: var(--color-gold);
  line-height: 1;
}
.tg-value em {
  font-family: var(--font-mono);
  font-style: normal;
  font-size: var(--text-md);
  color: var(--color-text-muted);
  margin-left: 4px;
  letter-spacing: var(--tracking-mono-sm);
}
.tg-empty {
  padding: var(--space-3) 0;
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  color: var(--color-text-dim);
  letter-spacing: var(--tracking-wide);
}
.tg-list {
  display: flex;
  flex-direction: column;
  max-height: 200px;
  overflow-y: auto;
}
.tg-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: var(--space-4);
  padding: var(--space-2) 0;
  border-top: var(--border-hair) solid var(--color-border);
}
.tg-row:first-child { border-top: none; }
.tg-model {
  font-family: var(--font-mono);
  font-size: var(--text-sm);
  color: var(--color-text-2);
  letter-spacing: var(--tracking-mono-sm);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.tg-sec {
  font-family: var(--font-mono);
  font-size: var(--text-sm);
  color: var(--color-gold);
  letter-spacing: var(--tracking-mono-sm);
}
.tg-sec em {
  font-style: normal;
  color: var(--color-text-muted);
  margin-left: 2px;
}

/* ============ 案卷侧栏 ============ */
.admin-side { min-width: 0; }
.case-panel {
  position: sticky;
  top: 96px;
  background: var(--color-surface-2);
  border-top: 2px solid var(--color-gold);
  padding: var(--space-6) var(--space-6) var(--space-7);
  display: flex;
  flex-direction: column;
  gap: var(--space-6);
  overflow: hidden;
}
.case-panel::before {
  content: '';
  position: absolute; inset: 0;
  pointer-events: none;
  background-image: var(--mat-paper);
  opacity: 0.45;
  z-index: 0;
}
.case-panel::after {
  content: '';
  position: absolute;
  top: 2px; left: 0; right: 0;
  height: 32%;
  pointer-events: none;
  background-image: var(--mat-glass-top);
  z-index: 0;
}
.case-panel > * { position: relative; z-index: 1; }

.cp-verdict {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: var(--space-2);
  padding: var(--space-5) 0 var(--space-6);
  border-bottom: var(--border-hair) solid var(--color-border);
}
/* 迷你验印章：呼应验印堂 SIGILLUM，让 Admin 案卷不再和其他页共用 ✦ 装饰 */
.cv-seal {
  width: 32px;
  height: 32px;
  border: 1.5px solid var(--color-gold);
  display: flex;
  align-items: center;
  justify-content: center;
  position: relative;
  margin-bottom: var(--space-2);
  background:
    radial-gradient(circle at center, rgba(201, 162, 74, 0.08) 0%, transparent 70%),
    var(--color-surface-1);
}
.cv-seal::before {
  content: '';
  position: absolute;
  inset: 4px;
  border: 1px solid var(--color-gold-dim);
  pointer-events: none;
}
.cv-seal-glyph {
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: 15px;
  color: var(--color-gold);
  line-height: 1;
  z-index: 1;
}

.cv-camp {
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: var(--text-2xl);
  letter-spacing: var(--tracking-widest);
  color: var(--color-text);
}
.cv-latin {
  font-family: var(--font-mono);
  font-size: 9px;
  letter-spacing: var(--tracking-mono-lg);
  color: var(--color-text-muted);
}

.cp-rows { display: flex; flex-direction: column; }
.cp-row {
  display: grid;
  grid-template-columns: 48px 1fr;
  gap: var(--space-4);
  padding: var(--space-3) 0;
  border-top: var(--border-hair) solid var(--color-border);
}
.cp-row:first-child { border-top: none; }
.cp-row dt {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-md);
  color: var(--color-text-muted);
  padding-top: 2px;
}
.cp-row dd {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  color: var(--color-text-2);
  letter-spacing: var(--tracking-wide);
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.cp-row dd.dd-mono {
  font-family: var(--font-mono);
  font-size: var(--text-xs);
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text-2);
}

.cp-danger {
  padding-top: var(--space-4);
  border-top: var(--border-hair) solid var(--color-border);
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
}
.cp-danger-label {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-xl);
  color: var(--color-blood-hover);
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
.toast-mark {
  font-size: var(--text-sm);
  color: var(--color-gold);
}
.toast.is-success { border-bottom-color: var(--color-gold); }
.toast.is-success .toast-mark { color: var(--color-gold); }
.toast.is-error   { border-bottom-color: var(--color-blood-hover); }
.toast.is-error   .toast-mark { color: var(--color-blood-hover); }
.toast.is-info    { border-bottom-color: var(--color-text-muted); }
.toast.is-info    .toast-mark { color: var(--color-text-muted); }

.toast-enter-active,
.toast-leave-active {
  transition: all var(--duration-normal) var(--ease-out);
}
.toast-enter-from,
.toast-leave-to {
  opacity: 0;
  transform: translateY(12px);
}

/* ============ 响应式 ============ */
@media (max-width: 1160px) {
  .admin-layout { grid-template-columns: 1fr; }
  .case-panel { position: static; }
  .page-head { flex-direction: column; align-items: flex-start; gap: var(--space-6); }
  .page-lede { text-align: left; }
  .form-grid { grid-template-columns: 1fr; gap: var(--space-6); }
  .timeout-grid { grid-template-columns: 1fr; gap: var(--space-6); }
}
</style>
