<script setup>
import { ref, reactive, computed, onMounted, inject } from 'vue'
import { adminApi } from '@/api'
import { getErrorMessage, isUnauthorizedError } from '@/adminRequests'

const bus = inject('adminBus', null)
const toast = (msg, type = 'info') => bus?.showToast?.(msg, type)

/* ============ 载入 ============ */
const loading = ref(true)
const loadErr = ref(null)
const gateway = ref(null)   // { primary, fallbacks, models, timeouts, retry_policy, updated_at }

async function loadGateway() {
  loading.value = true
  loadErr.value = null
  try {
    const res = await adminApi.gateway.get()
    gateway.value = res.data
    // 补齐 draft(尚未编辑时以当前值预填)
    if (!draftPrimary.base_url && res.data.primary?.base_url) {
      /* 用户可能只想覆盖 key 不动 base_url — draft 只保留输入痕迹,不预填 */
    }
  } catch (e) {
    if (isUnauthorizedError(e)) bus?.handleUnauthorized?.()
    loadErr.value = getErrorMessage(e, '调档失败')
  } finally {
    loading.value = false
  }
}

/* ============ §1a 主接口 ============ */
const draftPrimary = reactive({ base_url: '', api_key: '' })
const showPrimaryKey = ref(false)
const primaryTesting = ref(false)
const primarySaving = ref(false)
const primaryTestResult = ref(null)  // { ok: bool, latency: num, message: str }

async function testPrimary() {
  primaryTesting.value = true
  primaryTestResult.value = null
  try {
    const res = await adminApi.gateway.test('primary', {})
    if (res.data.success) {
      primaryTestResult.value = { ok: true, count: res.data.total || 0, message: `试通 · 探得 ${res.data.total || 0} 个模型` }
      toast(primaryTestResult.value.message, 'success')
    } else {
      primaryTestResult.value = { ok: false, message: res.data.message || '试通失败' }
      toast(`试通失败 · ${res.data.message || '未知'}`, 'error')
    }
  } catch (e) {
    if (isUnauthorizedError(e)) bus?.handleUnauthorized?.()
    primaryTestResult.value = { ok: false, message: getErrorMessage(e) }
    toast(`试通失败 · ${getErrorMessage(e)}`, 'error')
  } finally {
    primaryTesting.value = false
  }
}

async function savePrimary() {
  if (!draftPrimary.base_url && !draftPrimary.api_key) {
    toast('填 URL 或密钥后再落章', 'info')
    return
  }
  primarySaving.value = true
  try {
    const payload = { if_updated_at: gateway.value?.updated_at }
    if (draftPrimary.base_url) payload.base_url = draftPrimary.base_url
    if (draftPrimary.api_key) payload.api_key = draftPrimary.api_key
    const res = await adminApi.gateway.updatePrimary(payload)
    gateway.value = res.data
    draftPrimary.base_url = ''
    draftPrimary.api_key = ''
    bus?.refetchConfig?.()
    toast('主接口已落章', 'success')
  } catch (e) {
    if (isUnauthorizedError(e)) bus?.handleUnauthorized?.()
    else if (e?.response?.status === 409) {
      toast('冲突 · 另一 admin 在改 · 已重新调档', 'error')
      await loadGateway()
    }
    else toast(`落章失败 · ${getErrorMessage(e)}`, 'error')
  } finally {
    primarySaving.value = false
  }
}

/* ============ §1b 备用渠道 ============ */
const fallbackEditor = reactive({
  open: false,
  mode: 'create',   // 'create' | 'edit'
  id: null,
  label: '',
  base_url: '',
  api_key: '',
  priority: 100,
  active: true,
})
const showFallbackKey = ref(false)
const fallbackSaving = ref(false)
const fallbackTests = reactive({})   // id -> { testing, ok, latency, message }

function openCreateFallback() {
  Object.assign(fallbackEditor, { open: true, mode: 'create', id: null, label: '', base_url: '', api_key: '', priority: 100, active: true })
  showFallbackKey.value = false
}

function openEditFallback(fb) {
  Object.assign(fallbackEditor, {
    open: true,
    mode: 'edit',
    id: fb.id,
    label: fb.label || '',
    base_url: fb.base_url || '',
    api_key: '',   // 从不 prefill 密钥,留空 = 不改
    priority: fb.priority ?? 100,
    active: fb.active ?? true,
  })
  showFallbackKey.value = false
}

function closeFallbackEditor() {
  fallbackEditor.open = false
}

async function saveFallback() {
  if (!fallbackEditor.label || !fallbackEditor.base_url) {
    toast('渠道名与 URL 皆不可空', 'info')
    return
  }
  fallbackSaving.value = true
  try {
    const payload = {
      label: fallbackEditor.label,
      base_url: fallbackEditor.base_url,
      priority: Number(fallbackEditor.priority) || 100,
      active: !!fallbackEditor.active,
      if_updated_at: gateway.value?.updated_at,
    }
    if (fallbackEditor.mode === 'edit' && fallbackEditor.id) payload.id = fallbackEditor.id
    if (fallbackEditor.api_key) payload.api_key = fallbackEditor.api_key
    const res = await adminApi.gateway.upsertFallback(payload)
    gateway.value = res.data
    closeFallbackEditor()
    bus?.refetchConfig?.()
    toast(fallbackEditor.mode === 'create' ? '备渠道已入册' : '备渠道已改章', 'success')
  } catch (e) {
    if (isUnauthorizedError(e)) bus?.handleUnauthorized?.()
    else if (e?.response?.status === 409) {
      toast('冲突 · 另一 admin 在改 · 已重新调档', 'error')
      await loadGateway()
    }
    else toast(`落章失败 · ${getErrorMessage(e)}`, 'error')
  } finally {
    fallbackSaving.value = false
  }
}

async function toggleFallbackActive(fb, next) {
  fallbackSaving.value = true
  try {
    const res = await adminApi.gateway.upsertFallback({
      id: fb.id,
      label: fb.label,
      base_url: fb.base_url,
      priority: fb.priority ?? 100,
      active: next,
      if_updated_at: gateway.value?.updated_at,
    })
    gateway.value = res.data
    toast(next ? '备渠道已启用' : '备渠道已停用', 'success')
  } catch (e) {
    if (isUnauthorizedError(e)) bus?.handleUnauthorized?.()
    else if (e?.response?.status === 409) {
      toast('冲突 · 另一 admin 在改 · 已重新调档', 'error')
      await loadGateway()
    }
    else toast(`改章失败 · ${getErrorMessage(e)}`, 'error')
  } finally {
    fallbackSaving.value = false
  }
}

async function hardDeleteFallback(fb) {
  if (fb.active) {
    toast('先停用再拆册', 'info')
    return
  }
  if (!window.confirm(`确认硬拆备渠道「${fb.label}」?此操作不可撤销。`)) return
  try {
    const res = await adminApi.gateway.deleteFallback(fb.id)
    gateway.value = res.data
    bus?.refetchConfig?.()
    toast('备渠道已拆册', 'success')
  } catch (e) {
    if (isUnauthorizedError(e)) bus?.handleUnauthorized?.()
    else toast(`拆册失败 · ${getErrorMessage(e)}`, 'error')
  }
}

async function testFallback(fb) {
  if (!fallbackTests[fb.id]) fallbackTests[fb.id] = { testing: false, ok: null, message: '' }
  const state = fallbackTests[fb.id]
  state.testing = true
  state.ok = null
  state.message = ''
  try {
    const res = await adminApi.gateway.test(fb.id, {})
    if (res.data.success) {
      state.ok = true
      state.message = `${res.data.total || 0} 模型`
    } else {
      state.ok = false
      state.message = res.data.message || '试通失败'
    }
  } catch (e) {
    state.ok = false
    state.message = getErrorMessage(e)
  } finally {
    state.testing = false
  }
}

/* ============ §1c 模型册 ============ */
const roster = ref([])   // 从 currentConfig(legacy /admin/config) 拿,以便包含 model_timeout_map 更完整
const modelSaving = ref(false)
const fetching = ref(false)
const fetchedModels = ref([])
const selectedFetchedModels = ref([])
const newModel = ref('')

/* 从 adminBus 拿 currentConfig 里的 model_ids · 数据源单一 */
const currentConfig = bus?.currentConfig
const modelIds = computed(() => currentConfig?.value?.model_ids || currentConfig?.value?.models || gateway.value?.models || [])

async function saveRoster(nextIds) {
  modelSaving.value = true
  try {
    await adminApi.updateConfig({ model_ids: nextIds })
    await Promise.all([loadGateway(), bus?.refetchConfig?.()])
    toast('模型册已落章', 'success')
  } catch (e) {
    if (isUnauthorizedError(e)) bus?.handleUnauthorized?.()
    else toast(`落章失败 · ${getErrorMessage(e)}`, 'error')
  } finally {
    modelSaving.value = false
  }
}

async function addManualModel() {
  const m = newModel.value.trim()
  if (!m) return
  const cur = [...modelIds.value]
  if (cur.includes(m)) {
    toast('该编号已在册', 'info')
    return
  }
  await saveRoster([...cur, m])
  newModel.value = ''
}

async function removeModel(id) {
  const cur = modelIds.value.filter(x => x !== id)
  await saveRoster(cur)
}

async function fetchRemoteModels() {
  fetching.value = true
  try {
    // 复用 legacy /admin/fetch-models · 传 primary 的 base_url + 空 key(后端会用已配 key)
    const apiUrl = draftPrimary.base_url || gateway.value?.primary?.base_url || ''
    const apiKey = draftPrimary.api_key || ''
    if (!apiUrl) {
      toast('主接口 URL 缺失,先落章', 'info')
      return
    }
    const res = await adminApi.fetchModels(apiUrl, apiKey)
    if (res.data.success) {
      fetchedModels.value = res.data.model_ids || res.data.models || []
      selectedFetchedModels.value = []
      toast(`探得 ${res.data.total || 0} 个模型编号`, 'success')
    } else {
      toast(`探询失败 · ${res.data.message || '未知'}`, 'error')
    }
  } catch (e) {
    if (isUnauthorizedError(e)) bus?.handleUnauthorized?.()
    else toast(`探询失败 · ${getErrorMessage(e)}`, 'error')
  } finally {
    fetching.value = false
  }
}

function togglePicked(m) {
  const i = selectedFetchedModels.value.indexOf(m)
  if (i >= 0) selectedFetchedModels.value.splice(i, 1)
  else selectedFetchedModels.value.push(m)
}
function selectAllFetched() { selectedFetchedModels.value = [...fetchedModels.value] }
function clearFetchedSelection() { selectedFetchedModels.value = [] }

async function addSelectedModels() {
  const cur = new Set(modelIds.value)
  const before = cur.size
  selectedFetchedModels.value.forEach(m => cur.add(m))
  if (cur.size === before) {
    toast('所拣皆已在册', 'info')
    return
  }
  await saveRoster([...cur])
  selectedFetchedModels.value = []
}

/* ============ §1e 重试策略折叠 ============ */
const retryOpen = ref(false)

/* ============ 辅助 ============ */
function maskUrl(url) {
  if (!url) return '未设'
  try {
    const u = new URL(url)
    return `${u.protocol}//${u.host}${u.pathname !== '/' ? u.pathname : ''}`
  } catch { return url }
}
const modelCount = computed(() => modelIds.value.length)
const fallbackCount = computed(() => gateway.value?.fallbacks?.length || 0)
const fallbackActiveCount = computed(() => (gateway.value?.fallbacks || []).filter(f => f.active).length)
const timeoutMapEntries = computed(() => Object.entries(gateway.value?.timeouts?.model_timeout_map || {}))

onMounted(loadGateway)
</script>

<template>
  <div class="gw" v-if="!loading || gateway">

    <!-- ============ §1a 主接口 ============ -->
    <section class="arc" id="arc-primary">
      <div class="arc-head">
        <span class="ah-num">#01·1</span>
        <h2 class="ah-title">主 接 口</h2>
        <span class="ah-rule" aria-hidden="true"></span>
        <span class="ah-tag" v-if="primaryTestResult">
          <em :class="primaryTestResult.ok ? 'is-ok' : 'is-fail'">{{ primaryTestResult.ok ? '试通' : '失败' }}</em>
          · {{ primaryTestResult.message }}
        </span>
        <span class="ah-latin">GATEWAY · PRIMARY</span>
      </div>

      <div class="row-grid">
        <div class="row">
          <span class="rk">接 口 地 址</span>
          <input v-model="draftPrimary.base_url" type="url" class="in in-mono"
                 name="admin-primary-url" autocomplete="off"
                 :placeholder="gateway?.primary?.base_url || 'https://api.openai.com/v1'" />
          <span class="cur" :title="gateway?.primary?.base_url">当前 · <em>{{ maskUrl(gateway?.primary?.base_url) }}</em></span>
        </div>

        <div class="row">
          <span class="rk">接 口 密 钥</span>
          <div class="in-wrap">
            <input v-model="draftPrimary.api_key"
                   :type="showPrimaryKey ? 'text' : 'password'"
                   class="in in-mono"
                   name="admin-primary-key" autocomplete="new-password"
                   placeholder="留空 = 不改 · sk-••••••••" />
            <button type="button" class="in-tog" @click="showPrimaryKey = !showPrimaryKey">{{ showPrimaryKey ? '隐' : '显' }}</button>
          </div>
          <span class="cur">当前 · <em>{{ gateway?.primary?.api_key_masked || '未 设 定' }}</em></span>
        </div>

        <div class="row-actions">
          <button class="btn btn-hair" :disabled="primaryTesting" @click="testPrimary">
            {{ primaryTesting ? '试 通 中 …' : '试 通 主 接 口' }}
          </button>
          <button class="btn btn-gold" :disabled="primarySaving" @click="savePrimary">
            {{ primarySaving ? '落 章 中 …' : '落 章 保 存' }}
          </button>
        </div>
      </div>
    </section>

    <!-- ============ §1b 备用渠道 ============ -->
    <section class="arc" id="arc-fallbacks">
      <div class="arc-head">
        <span class="ah-num">#01·2</span>
        <h2 class="ah-title">备 用 渠 道</h2>
        <span class="ah-rule" aria-hidden="true"></span>
        <span class="ah-tag"><em>{{ fallbackCount }}</em> 条 · <em>{{ fallbackActiveCount }}</em> 启</span>
        <span class="ah-latin">FALLBACKS</span>
        <div class="ah-actions">
          <button class="btn btn-blood btn-sm" @click="openCreateFallback">＋ 新 增 备 渠 道</button>
        </div>
      </div>

      <!-- 新增/编辑抽屉 -->
      <div v-if="fallbackEditor.open" class="editor">
        <div class="ed-head">
          <span class="ed-tag">{{ fallbackEditor.mode === 'create' ? '新 增' : '改 章' }}</span>
          <span class="ed-title">{{ fallbackEditor.mode === 'create' ? '登 记 备 渠 道' : fallbackEditor.label }}</span>
          <button class="ed-x" @click="closeFallbackEditor" aria-label="关闭">✕</button>
        </div>
        <div class="ed-body">
          <label class="fld">
            <span class="fk">渠 道 名</span>
            <input v-model="fallbackEditor.label" class="in" placeholder="备渠道·B" name="admin-fb-label" autocomplete="off" />
          </label>
          <label class="fld">
            <span class="fk">接 口 地 址</span>
            <input v-model="fallbackEditor.base_url" class="in in-mono" placeholder="https://api.b.com/v1" name="admin-fb-url" autocomplete="off" />
          </label>
          <label class="fld">
            <span class="fk">接 口 密 钥</span>
            <div class="in-wrap">
              <input v-model="fallbackEditor.api_key"
                     :type="showFallbackKey ? 'text' : 'password'"
                     class="in in-mono"
                     name="admin-fb-key" autocomplete="new-password"
                     :placeholder="fallbackEditor.mode === 'edit' ? '留空 = 不改' : 'sk-...'" />
              <button type="button" class="in-tog" @click="showFallbackKey = !showFallbackKey">{{ showFallbackKey ? '隐' : '显' }}</button>
            </div>
          </label>
          <label class="fld fld-h">
            <span class="fk">优 先 级</span>
            <input v-model.number="fallbackEditor.priority" type="number" min="1" max="999" class="in in-mono in-narrow" />
            <span class="fh">值越小越先试</span>
          </label>
          <label class="fld fld-h">
            <span class="fk">启 用</span>
            <input v-model="fallbackEditor.active" type="checkbox" class="cb" />
            <span class="fh">仅启用的会进入试链</span>
          </label>
        </div>
        <div class="ed-actions">
          <button class="btn btn-hair" @click="closeFallbackEditor">取 消</button>
          <button class="btn btn-gold" :disabled="fallbackSaving" @click="saveFallback">
            {{ fallbackSaving ? '落 章 中 …' : (fallbackEditor.mode === 'create' ? '落 章 入 册' : '落 章 改 章') }}
          </button>
        </div>
      </div>

      <!-- 列表 -->
      <div v-if="fallbackCount === 0" class="empty">
        尚无备渠道 · 点击右上「新增备渠道」登记。
      </div>
      <div v-else class="fb-list">
        <div v-for="fb in gateway.fallbacks" :key="fb.id" class="fb-row" :class="{ 'is-off': !fb.active }">
          <span class="fb-dot" :class="fb.active ? 'is-on' : ''" aria-hidden="true"></span>
          <div class="fb-main">
            <span class="fb-label">{{ fb.label }}</span>
            <span class="fb-url" :title="fb.base_url">{{ maskUrl(fb.base_url) }}</span>
          </div>
          <span class="fb-priority" title="值越小越先">P<em>{{ fb.priority }}</em></span>
          <span class="fb-key">{{ fb.api_key_masked || '未 设' }}</span>
          <span class="fb-test" v-if="fallbackTests[fb.id]" :class="{
              'is-ok': fallbackTests[fb.id].ok,
              'is-fail': fallbackTests[fb.id].ok === false,
              'is-testing': fallbackTests[fb.id].testing
            }">
            {{ fallbackTests[fb.id].testing ? '…' : fallbackTests[fb.id].message }}
          </span>
          <div class="fb-actions">
            <button class="btn btn-hair btn-xs" :disabled="fallbackTests[fb.id]?.testing" @click="testFallback(fb)">试通</button>
            <button class="btn btn-hair btn-xs" @click="openEditFallback(fb)">编辑</button>
            <button v-if="fb.active" class="btn btn-hair btn-xs" @click="toggleFallbackActive(fb, false)">停用</button>
            <button v-else class="btn btn-hair btn-xs" @click="toggleFallbackActive(fb, true)">启用</button>
            <button v-if="!fb.active" class="btn btn-blood btn-xs" @click="hardDeleteFallback(fb)">拆册</button>
          </div>
        </div>
      </div>
    </section>

    <!-- ============ §1c 模型册 + 远程池 ============ -->
    <section class="arc" id="arc-models">
      <div class="arc-head">
        <span class="ah-num">#01·3</span>
        <h2 class="ah-title">模 型 册</h2>
        <span class="ah-rule" aria-hidden="true"></span>
        <span class="ah-tag"><em>{{ modelCount }}</em> 在册 · 池 <em>{{ fetchedModels.length }}</em></span>
        <span class="ah-latin">ROSTER · POOL</span>
        <div class="ah-actions">
          <button class="btn btn-blood btn-sm" :disabled="fetching" @click="fetchRemoteModels">
            {{ fetching ? '探 询 中 …' : (fetchedModels.length ? '再 探 一 次' : '探 询 远 程') }}
          </button>
        </div>
      </div>

      <!-- 在册 chip 网格 -->
      <div v-if="!modelCount" class="empty">册 中 空 空 · 探询远程或手工添录后落章。</div>
      <div v-else class="roster-grid">
        <span v-for="(m, i) in modelIds" :key="m + i" class="mchip">
          <span class="mchip-idx">{{ String(i + 1).padStart(2, '0') }}</span>
          <span class="mchip-name" :title="m">{{ m }}</span>
          <button class="mchip-del" :disabled="modelSaving" :aria-label="`除册 ${m}`" @click="removeModel(m)">✕</button>
        </span>
      </div>

      <!-- 手工添录 -->
      <div class="add-row">
        <span class="rk">手 工 添 录</span>
        <input v-model="newModel" class="in in-mono"
               name="admin-new-model" autocomplete="off"
               placeholder="填入模型编号 · 回车即添"
               @keyup.enter="addManualModel" />
        <button class="btn btn-hair btn-sm" :disabled="!newModel.trim() || modelSaving" @click="addManualModel">添 录</button>
      </div>

      <!-- 远程池 -->
      <div v-if="fetchedModels.length" class="pool">
        <div class="pool-bar">
          <button class="pool-op" @click="selectAllFetched">全 拣</button>
          <button class="pool-op" @click="clearFetchedSelection">清 拣</button>
          <span class="pool-rule" aria-hidden="true"></span>
          <button class="btn btn-gold btn-sm" :disabled="selectedFetchedModels.length === 0 || modelSaving"
                  @click="addSelectedModels">
            拣 {{ selectedFetchedModels.length }} 个 入 册
          </button>
        </div>
        <div class="pool-grid">
          <label v-for="m in fetchedModels" :key="m" class="pool-row"
                 :class="{ 'is-picked': selectedFetchedModels.includes(m), 'is-in': modelIds.includes(m) }">
            <input type="checkbox" :checked="selectedFetchedModels.includes(m)" @change="togglePicked(m)" class="pool-cb" />
            <span class="pool-name">{{ m }}</span>
            <span v-if="modelIds.includes(m)" class="pool-tag">在 册</span>
          </label>
        </div>
      </div>
    </section>

    <!-- ============ §1d 超时策略 · 只读 ============ -->
    <section class="arc" id="arc-timeout">
      <div class="arc-head">
        <span class="ah-num">#01·4</span>
        <h2 class="ah-title">超 时 策 略</h2>
        <span class="ah-rule" aria-hidden="true"></span>
        <span class="ah-tag ah-tag-lock"><em>READONLY</em> · config.yaml</span>
        <span class="ah-latin">TIMEOUT</span>
      </div>

      <div class="tt-grid">
        <div class="tt-default">
          <span class="tt-cap">默 认 超 时</span>
          <div class="tt-big">
            <span class="tt-num">{{ gateway?.timeouts?.default_timeout ?? 60 }}</span>
            <span class="tt-unit">s</span>
          </div>
          <span class="tt-hint">未在特定表内的模型,统一按此。</span>
        </div>
        <div class="tt-table">
          <div class="tt-th"><span>模 型 编 号</span><span>特 定 超 时</span></div>
          <div v-if="!timeoutMapEntries.length" class="tt-empty">无 · 特 定 策 略</div>
          <div v-else class="tt-rows">
            <div v-for="[m, t] in timeoutMapEntries" :key="m" class="tt-row">
              <span class="tt-model">{{ m }}</span>
              <span class="tt-sec">{{ t }}<em>s</em></span>
            </div>
          </div>
        </div>
      </div>
    </section>

    <!-- ============ §1e 重试策略 · 折叠只读 ============ -->
    <section class="arc" id="arc-retry">
      <div class="arc-head">
        <span class="ah-num">#01·5</span>
        <h2 class="ah-title">重 试 策 略</h2>
        <span class="ah-rule" aria-hidden="true"></span>
        <span class="ah-tag ah-tag-lock"><em>READONLY</em> · config.yaml</span>
        <span class="ah-latin">RETRY</span>
        <div class="ah-actions">
          <button class="btn btn-hair btn-xs" @click="retryOpen = !retryOpen">
            {{ retryOpen ? '收 拢' : '展 开' }}
          </button>
        </div>
      </div>
      <div v-if="retryOpen" class="rt-grid">
        <div class="rt-cell">
          <span class="rt-k">MAX ATTEMPTS · 每端点</span>
          <span class="rt-v">{{ gateway?.retry_policy?.max_attempts_per_endpoint ?? '—' }}</span>
        </div>
        <div class="rt-cell">
          <span class="rt-k">BACKOFF SECONDS</span>
          <span class="rt-v rt-list">
            <span v-for="s in gateway?.retry_policy?.backoff_seconds || []" :key="s">{{ s }}s</span>
          </span>
        </div>
        <div class="rt-cell">
          <span class="rt-k">RETRYABLE HTTP</span>
          <span class="rt-v rt-list">
            <span v-for="c in gateway?.retry_policy?.retryable_http || []" :key="c">{{ c }}</span>
          </span>
        </div>
      </div>
    </section>

  </div>

  <div v-else-if="loading" class="stub-loading">调 档 中 …</div>
  <div v-else-if="loadErr" class="stub-err">✦ {{ loadErr }}</div>
</template>

<style scoped>
.gw {
  display: flex;
  flex-direction: column;
  gap: var(--space-12);
}

/* ============ 通用小件 ============ */
.rk {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  letter-spacing: var(--tracking-wider);
  color: var(--color-text-muted);
  white-space: nowrap;
}
.fk {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-xl);
  color: var(--color-text-muted);
}
.fh {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-xs);
  color: var(--color-text-dim);
  letter-spacing: var(--tracking-wide);
}
.in {
  width: 100%;
  padding: var(--space-2) var(--space-3);
  background: var(--color-surface-3);
  border: none;
  border-bottom: var(--border-hair) solid var(--color-border-strong);
  outline: none;
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  color: var(--color-text);
  letter-spacing: var(--tracking-wide);
  transition: border-color var(--duration-fast) var(--ease-out);
}
.in.in-mono {
  font-family: var(--font-mono);
  letter-spacing: var(--tracking-mono-sm);
}
.in.in-narrow { width: 84px; }
.in::placeholder { color: var(--color-text-dim); letter-spacing: var(--tracking-mono-md); }
.in:focus { border-bottom-color: var(--color-gold); }
.in-wrap {
  display: flex;
  background: var(--color-surface-3);
  border-bottom: var(--border-hair) solid var(--color-border-strong);
  transition: border-color var(--duration-fast) var(--ease-out);
}
.in-wrap:focus-within { border-bottom-color: var(--color-gold); }
.in-wrap .in { border-bottom: none; background: transparent; }
.in-tog {
  padding: 0 var(--space-3);
  background: transparent;
  border: none;
  color: var(--color-text-muted);
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  cursor: pointer;
}
.in-tog:hover { color: var(--color-gold); }
.cb {
  appearance: none;
  width: 14px;
  height: 14px;
  border: 1px solid var(--color-border-strong);
  background: var(--color-surface-3);
  cursor: pointer;
  position: relative;
  vertical-align: middle;
}
.cb:checked { background: var(--color-gold); border-color: var(--color-gold); }
.cb:checked::after {
  content: '';
  position: absolute;
  left: 3px; top: 0;
  width: 4px; height: 8px;
  border-right: 2px solid var(--color-bg);
  border-bottom: 2px solid var(--color-bg);
  transform: rotate(45deg);
}
.cur {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-xs);
  color: var(--color-text-muted);
  letter-spacing: var(--tracking-wide);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.cur em {
  font-style: normal;
  font-family: var(--font-mono);
  color: var(--color-text-2);
  letter-spacing: var(--tracking-mono-sm);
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
.btn-xs { padding: 4px var(--space-3); font-size: 11px; }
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
.btn-hair.btn-xs { padding-bottom: 3px; }
.btn-hair:hover:not(:disabled) { color: var(--color-gold); border-bottom-color: var(--color-gold); }

/* ============ §1a 主接口 row-grid ============ */
.row-grid { display: flex; flex-direction: column; }
.row {
  display: grid;
  grid-template-columns: 88px minmax(0, 1fr) 260px;
  gap: var(--space-5);
  align-items: center;
  padding: var(--space-3) 0;
  border-bottom: var(--border-hair) solid var(--color-border);
}
.row-actions {
  display: flex;
  justify-content: flex-end;
  gap: var(--space-3);
  padding-top: var(--space-4);
}
.ah-tag em.is-ok { color: var(--color-gold); }
.ah-tag em.is-fail { color: var(--color-blood-hover); }

/* ============ §1b 备渠道 ============ */
.editor {
  background: var(--color-surface-2);
  border-top: 2px solid var(--color-gold);
  border-bottom: var(--border-hair) solid var(--color-border-strong);
  margin-bottom: var(--space-4);
  display: flex;
  flex-direction: column;
}
.ed-head {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  padding: var(--space-3) var(--space-5);
  border-bottom: var(--border-hair) solid var(--color-border);
}
.ed-tag {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-xl);
  color: var(--color-gold);
}
.ed-title {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-md);
  letter-spacing: var(--tracking-widest);
  color: var(--color-text);
}
.ed-x {
  margin-left: auto;
  background: transparent;
  border: none;
  color: var(--color-text-muted);
  font-size: 14px;
  cursor: pointer;
  padding: 0 var(--space-2);
}
.ed-x:hover { color: var(--color-blood-hover); }
.ed-body {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: var(--space-4) var(--space-6);
  padding: var(--space-4) var(--space-5);
}
.fld { display: flex; flex-direction: column; gap: var(--space-2); }
.fld-h { flex-direction: row; align-items: center; gap: var(--space-3); }
.ed-actions {
  display: flex;
  justify-content: flex-end;
  gap: var(--space-3);
  padding: var(--space-3) var(--space-5);
  border-top: var(--border-hair) solid var(--color-border);
}

.empty {
  padding: var(--space-6);
  text-align: center;
  border: var(--border-hair) dashed var(--color-border-strong);
  background: var(--color-surface-3);
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  color: var(--color-text-muted);
  letter-spacing: var(--tracking-wide);
}
.fb-list {
  display: flex;
  flex-direction: column;
  border-top: var(--border-hair) solid var(--color-border);
}
.fb-row {
  display: grid;
  grid-template-columns: 12px minmax(0, 1fr) 56px 96px 130px auto;
  align-items: center;
  gap: var(--space-4);
  padding: var(--space-3) var(--space-3);
  background: var(--color-surface-3);
  border-bottom: var(--border-hair) solid var(--color-border);
  transition: background var(--duration-fast) var(--ease-out);
}
.fb-row:hover { background: var(--color-surface-1); box-shadow: var(--mat-edge-gold-hover); }
.fb-row.is-off { opacity: 0.55; background: var(--color-surface-3); }
.fb-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--color-border-strong);
  box-shadow: 0 0 0 2px var(--color-surface-3);
}
.fb-dot.is-on {
  background: var(--color-gold);
  box-shadow: 0 0 8px rgba(201, 162, 74, 0.6), 0 0 0 2px var(--color-surface-3);
}
.fb-main { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
.fb-label {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  letter-spacing: var(--tracking-wider);
  color: var(--color-text);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.fb-url {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.fb-priority {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-md);
  color: var(--color-text-muted);
}
.fb-priority em {
  font-style: normal;
  color: var(--color-gold);
  font-size: var(--text-sm);
  margin-left: 2px;
}
.fb-key {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.fb-test {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.fb-test.is-ok { color: var(--color-gold); }
.fb-test.is-fail { color: var(--color-blood-hover); }
.fb-test.is-testing { color: var(--color-text-2); }
.fb-actions {
  display: inline-flex;
  gap: var(--space-2);
  justify-self: end;
}

/* ============ §1c 模型册 + 池 ============ */
.roster-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
  gap: 0;
  border-top: var(--border-hair) solid var(--color-border);
  margin-bottom: var(--space-4);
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
.mchip-del:disabled { opacity: 0.3; cursor: not-allowed; }

.add-row {
  display: grid;
  grid-template-columns: 88px minmax(0, 1fr) auto;
  gap: var(--space-4);
  align-items: center;
  padding: var(--space-3) 0;
  border-top: var(--border-hair) solid var(--color-border);
  margin-bottom: var(--space-5);
}

.pool {
  border-top: var(--border-hair) solid var(--color-border);
  padding-top: var(--space-3);
}
.pool-bar {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  padding-bottom: var(--space-3);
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
}
.pool-op:hover { color: var(--color-gold); border-color: var(--color-border-strong); }
.pool-rule { flex: 1; height: 1px; background: var(--color-border); }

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

/* ============ §1d 超时策略 ============ */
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
.tt-big { display: flex; align-items: baseline; gap: var(--space-2); }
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
.tt-table { border-top: var(--border-hair) solid var(--color-border-strong); }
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
}
.tt-sec {
  font-family: var(--font-mono);
  font-size: var(--text-sm);
  color: var(--color-gold);
  letter-spacing: var(--tracking-mono-sm);
  text-align: right;
}
.tt-sec em { font-style: normal; color: var(--color-text-muted); margin-left: 2px; }

/* ============ §1e 重试策略 ============ */
.rt-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
  gap: var(--space-5);
  padding-top: var(--space-3);
}
.rt-cell {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
  padding: var(--space-4);
  background: var(--color-surface-3);
  border-bottom: 1px solid var(--color-gold-dim);
}
.rt-k {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-xl);
  color: var(--color-text-muted);
}
.rt-v {
  font-family: var(--font-mono);
  font-size: var(--text-md);
  color: var(--color-gold);
  letter-spacing: var(--tracking-mono-sm);
}
.rt-list {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2);
  font-size: var(--text-sm);
}
.rt-list > span {
  padding: 2px var(--space-2);
  background: var(--color-surface-2);
  border: 1px solid var(--color-border);
  color: var(--color-text-2);
}

/* ============ 响应式 ============ */
@media (max-width: 1240px) {
  .row { grid-template-columns: 88px minmax(0, 1fr); }
  .row .cur { grid-column: 2 / -1; padding-left: 0; }
  .tt-grid { grid-template-columns: 220px minmax(0, 1fr); gap: var(--space-6); }
  .ed-body { grid-template-columns: 1fr; }
  .fb-row { grid-template-columns: 12px minmax(0, 1fr) 52px 90px auto; gap: var(--space-3); }
  .fb-row .fb-key { display: none; }
}
@media (max-width: 1040px) {
  .tt-grid { grid-template-columns: 1fr; }
  .fb-row {
    grid-template-columns: 12px minmax(0, 1fr) auto;
    row-gap: var(--space-2);
  }
  .fb-row .fb-priority, .fb-row .fb-key, .fb-row .fb-test { grid-column: 2 / -1; }
  .fb-row .fb-actions { grid-column: 1 / -1; justify-content: flex-end; flex-wrap: wrap; }
}
</style>
