<script setup>
import { ref, reactive, computed, onMounted, inject } from 'vue'
import { adminApi } from '@/api'
import { getErrorMessage, isUnauthorizedError } from '@/adminRequests'

const bus = inject('adminBus', null)
const toast = (msg, type = 'info') => bus?.showToast?.(msg, type)

/* ============ 载入 ============ */
const loading = ref(true)
const loadErr = ref(null)
const gateway = ref(null)

async function loadGateway() {
  loading.value = true
  loadErr.value = null
  try {
    const res = await adminApi.gateway.get()
    gateway.value = res.data
  } catch (e) {
    if (isUnauthorizedError(e)) bus?.handleUnauthorized?.()
    loadErr.value = getErrorMessage(e, '调档失败')
  } finally {
    loading.value = false
  }
}

/* ============ §主接口 ============ */
const draftPrimary = reactive({ base_url: '', api_key: '' })
const showPrimaryKey = ref(false)
const primaryTesting = ref(false)
const primarySaving = ref(false)
const primaryTestResult = ref(null)

async function testPrimary() {
  primaryTesting.value = true
  primaryTestResult.value = null
  try {
    const res = await adminApi.gateway.test('primary', {})
    if (res.data.success) {
      primaryTestResult.value = { ok: true, count: res.data.total || 0 }
      toast(`主接口试通 · 探得 ${res.data.total || 0} 个模型`, 'success')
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
    toast('填 URL 或密钥后再保存', 'info')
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
    toast('主接口已保存', 'success')
  } catch (e) {
    if (isUnauthorizedError(e)) bus?.handleUnauthorized?.()
    else if (e?.response?.status === 409) {
      toast('冲突 · 已重新调档', 'error')
      await loadGateway()
    }
    else toast(`保存失败 · ${getErrorMessage(e)}`, 'error')
  } finally {
    primarySaving.value = false
  }
}

/* ============ §备用渠道 ============ */
const fbEditor = reactive({
  open: false,
  mode: 'create',
  id: null,
  label: '',
  base_url: '',
  api_key: '',
  priority: 100,
  active: true,
})
const showFbKey = ref(false)
const fbSaving = ref(false)
const fbTests = reactive({})

function openCreateFb() {
  Object.assign(fbEditor, { open: true, mode: 'create', id: null, label: '', base_url: '', api_key: '', priority: 100, active: true })
  showFbKey.value = false
}
function openEditFb(fb) {
  Object.assign(fbEditor, {
    open: true,
    mode: 'edit',
    id: fb.id,
    label: fb.label || '',
    base_url: fb.base_url || '',
    api_key: '',
    priority: fb.priority ?? 100,
    active: fb.active ?? true,
  })
  showFbKey.value = false
}
function closeFb() { fbEditor.open = false }

async function saveFb() {
  if (!fbEditor.label || !fbEditor.base_url) {
    toast('渠道名与 URL 皆不可空', 'info')
    return
  }
  fbSaving.value = true
  try {
    const payload = {
      label: fbEditor.label,
      base_url: fbEditor.base_url,
      priority: Number(fbEditor.priority) || 100,
      active: !!fbEditor.active,
      if_updated_at: gateway.value?.updated_at,
    }
    if (fbEditor.mode === 'edit' && fbEditor.id) payload.id = fbEditor.id
    if (fbEditor.api_key) payload.api_key = fbEditor.api_key
    const res = await adminApi.gateway.upsertFallback(payload)
    gateway.value = res.data
    closeFb()
    bus?.refetchConfig?.()
    toast(fbEditor.mode === 'create' ? '备渠道已入册' : '备渠道已改章', 'success')
  } catch (e) {
    if (isUnauthorizedError(e)) bus?.handleUnauthorized?.()
    else if (e?.response?.status === 409) {
      toast('冲突 · 已重新调档', 'error')
      await loadGateway()
    }
    else toast(`保存失败 · ${getErrorMessage(e)}`, 'error')
  } finally {
    fbSaving.value = false
  }
}

async function toggleFbActive(fb, next) {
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
      toast('冲突 · 已重新调档', 'error')
      await loadGateway()
    }
    else toast(`操作失败 · ${getErrorMessage(e)}`, 'error')
  }
}

async function deleteFb(fb) {
  if (fb.active) {
    toast('先停用再删除', 'info')
    return
  }
  if (!window.confirm(`确认删除备渠道「${fb.label}」?此操作不可撤销。`)) return
  try {
    const res = await adminApi.gateway.deleteFallback(fb.id)
    gateway.value = res.data
    bus?.refetchConfig?.()
    toast('备渠道已删除', 'success')
  } catch (e) {
    if (isUnauthorizedError(e)) bus?.handleUnauthorized?.()
    else toast(`删除失败 · ${getErrorMessage(e)}`, 'error')
  }
}

async function testFb(fb) {
  if (!fbTests[fb.id]) fbTests[fb.id] = { testing: false, ok: null, message: '' }
  const state = fbTests[fb.id]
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
      state.message = res.data.message || '失败'
    }
  } catch (e) {
    state.ok = false
    state.message = getErrorMessage(e)
  } finally {
    state.testing = false
  }
}

/* ============ §模型册 ============ */
const currentConfig = bus?.currentConfig
const modelIds = computed(() => currentConfig?.value?.model_ids || currentConfig?.value?.models || gateway.value?.models || [])
const modelSaving = ref(false)
const fetching = ref(false)
const fetchedModels = ref([])
const selectedFetchedModels = ref([])
const newModel = ref('')

async function saveRoster(nextIds) {
  modelSaving.value = true
  try {
    await adminApi.updateConfig({ model_ids: nextIds })
    await Promise.all([loadGateway(), bus?.refetchConfig?.()])
    toast('模型册已保存', 'success')
  } catch (e) {
    if (isUnauthorizedError(e)) bus?.handleUnauthorized?.()
    else toast(`保存失败 · ${getErrorMessage(e)}`, 'error')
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
    const apiUrl = draftPrimary.base_url || gateway.value?.primary?.base_url || ''
    const apiKey = draftPrimary.api_key || ''
    if (!apiUrl) {
      toast('主接口 URL 缺失,先保存', 'info')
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
const timeoutMap = computed(() => gateway.value?.timeouts?.model_timeout_map || {})
const defaultTimeout = computed(() => gateway.value?.timeouts?.default_timeout ?? 60)

onMounted(loadGateway)
</script>

<template>
  <div class="gw" v-if="!loading || gateway">

    <!-- ============ Page header ============ -->
    <header class="ph">
      <div class="ph-left">
        <h1 class="ph-title">接口配置</h1>
        <p class="ph-sub">主接口 · 备渠道 · 模型册 · 超时 & 重试</p>
      </div>
      <div class="ph-right">
        <button class="btn btn-ghost" @click="loadGateway">
          <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M4 10a6 6 0 1 1 1.7 4.2M4 15v-3h3"/></svg>
          刷新
        </button>
        <button class="btn btn-primary" :disabled="primaryTesting" @click="testPrimary">
          <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M4 10l3 3L16 5"/></svg>
          {{ primaryTesting ? '试通中…' : '试通主接口' }}
        </button>
      </div>
    </header>

    <!-- ============ KPI cards ============ -->
    <div class="kpi-row">
      <div class="kpi">
        <div class="kpi-icon" aria-hidden="true">
          <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5"><rect x="2" y="7" width="5" height="6" rx="1"/><rect x="13" y="7" width="5" height="6" rx="1"/><path d="M7 10h6"/></svg>
        </div>
        <div class="kpi-body">
          <div class="kpi-label">主接口</div>
          <div class="kpi-value">
            <span class="kpi-num">{{ gateway?.primary?.api_key_configured ? '就绪' : '待配' }}</span>
            <span class="kpi-status" :class="{ 'is-ok': gateway?.primary?.api_key_configured, 'is-warn': !gateway?.primary?.api_key_configured }">
              <span class="dot" aria-hidden="true"></span>
              {{ gateway?.primary?.api_key_configured ? '密钥已设' : '密钥未设' }}
            </span>
          </div>
          <div class="kpi-hint" :title="gateway?.primary?.base_url">{{ maskUrl(gateway?.primary?.base_url) }}</div>
        </div>
      </div>

      <div class="kpi">
        <div class="kpi-icon" aria-hidden="true">
          <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M3 6h14M3 10h14M3 14h14"/><circle cx="6" cy="6" r="1" fill="currentColor"/><circle cx="6" cy="10" r="1" fill="currentColor"/><circle cx="6" cy="14" r="1" fill="currentColor"/></svg>
        </div>
        <div class="kpi-body">
          <div class="kpi-label">备用渠道</div>
          <div class="kpi-value">
            <span class="kpi-num">{{ fallbackCount }}</span>
            <span class="kpi-unit">条</span>
          </div>
          <div class="kpi-hint">{{ fallbackActiveCount }} 启用 · {{ fallbackCount - fallbackActiveCount }} 停用</div>
        </div>
      </div>

      <div class="kpi">
        <div class="kpi-icon" aria-hidden="true">
          <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5"><circle cx="10" cy="7" r="3"/><path d="M4 16c0-3.3 2.7-6 6-6s6 2.7 6 6"/></svg>
        </div>
        <div class="kpi-body">
          <div class="kpi-label">模型册</div>
          <div class="kpi-value">
            <span class="kpi-num">{{ modelCount }}</span>
            <span class="kpi-unit">个在册</span>
          </div>
          <div class="kpi-hint">特定超时 {{ Object.keys(timeoutMap).length }} 条</div>
        </div>
      </div>

      <div class="kpi">
        <div class="kpi-icon" aria-hidden="true">
          <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5"><circle cx="10" cy="10" r="7"/><path d="M10 5v5l3 2"/></svg>
        </div>
        <div class="kpi-body">
          <div class="kpi-label">默认超时</div>
          <div class="kpi-value">
            <span class="kpi-num">{{ defaultTimeout }}</span>
            <span class="kpi-unit">秒</span>
          </div>
          <div class="kpi-hint">重试 {{ gateway?.retry_policy?.max_attempts_per_endpoint ?? '—' }} 次 · 退避 {{ (gateway?.retry_policy?.backoff_seconds || []).join('/') }}s</div>
        </div>
      </div>
    </div>

    <!-- ============ §主接口 form ============ -->
    <section class="panel">
      <div class="panel-head">
        <h2 class="panel-title">主接口</h2>
        <span class="panel-hint" v-if="primaryTestResult">
          <span :class="primaryTestResult.ok ? 'st st-ok' : 'st st-err'">
            <span class="dot"></span>
            {{ primaryTestResult.ok ? `试通 · ${primaryTestResult.count} 模型` : primaryTestResult.message }}
          </span>
        </span>
        <div class="panel-actions">
          <button class="btn btn-ghost btn-sm" :disabled="primaryTesting" @click="testPrimary">
            {{ primaryTesting ? '试通中…' : '试通' }}
          </button>
          <button class="btn btn-primary btn-sm" :disabled="primarySaving" @click="savePrimary">
            {{ primarySaving ? '保存中…' : '保存' }}
          </button>
        </div>
      </div>
      <div class="panel-body">
        <div class="form-grid">
          <label class="fld">
            <span class="fk">接口地址</span>
            <input v-model="draftPrimary.base_url" class="in in-mono"
                   name="admin-primary-url" autocomplete="off"
                   :placeholder="gateway?.primary?.base_url || 'https://api.openai.com/v1'" />
            <span class="fh">当前 · {{ maskUrl(gateway?.primary?.base_url) }}</span>
          </label>
          <label class="fld">
            <span class="fk">接口密钥</span>
            <div class="in-wrap">
              <input v-model="draftPrimary.api_key"
                     :type="showPrimaryKey ? 'text' : 'password'"
                     class="in in-mono"
                     name="admin-primary-key" autocomplete="new-password"
                     placeholder="留空 = 不改 · sk-••••••••" />
              <button type="button" class="in-tog" @click="showPrimaryKey = !showPrimaryKey">
                <svg v-if="!showPrimaryKey" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M2 10s3-6 8-6 8 6 8 6-3 6-8 6-8-6-8-6Z"/><circle cx="10" cy="10" r="2.5"/></svg>
                <svg v-else viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M2 10s3-6 8-6c1.5 0 2.9.5 4.1 1.4M18 10s-3 6-8 6c-1.5 0-2.9-.5-4.1-1.4"/><path d="M3 3l14 14"/></svg>
              </button>
            </div>
            <span class="fh">当前 · {{ gateway?.primary?.api_key_masked || '未设' }}</span>
          </label>
        </div>
      </div>
    </section>

    <!-- ============ §备用渠道 table ============ -->
    <section class="panel">
      <div class="panel-head">
        <h2 class="panel-title">备用渠道</h2>
        <span class="panel-count">{{ fallbackCount }} 条 · {{ fallbackActiveCount }} 启用</span>
        <div class="panel-actions">
          <button class="btn btn-primary btn-sm" @click="openCreateFb">
            <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6"><path d="M10 4v12M4 10h12"/></svg>
            新增
          </button>
        </div>
      </div>

      <!-- 编辑抽屉 -->
      <div v-if="fbEditor.open" class="editor">
        <div class="editor-head">
          <span class="editor-tag">{{ fbEditor.mode === 'create' ? '新增备渠道' : `改章 · ${fbEditor.label}` }}</span>
          <button class="editor-x" @click="closeFb" aria-label="关闭">
            <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6"><path d="M5 5l10 10M15 5L5 15"/></svg>
          </button>
        </div>
        <div class="editor-body">
          <label class="fld">
            <span class="fk">渠道名</span>
            <input v-model="fbEditor.label" class="in" placeholder="备渠道·B" name="admin-fb-label" autocomplete="off" />
          </label>
          <label class="fld">
            <span class="fk">接口地址</span>
            <input v-model="fbEditor.base_url" class="in in-mono" placeholder="https://api.b.com/v1" name="admin-fb-url" autocomplete="off" />
          </label>
          <label class="fld">
            <span class="fk">接口密钥</span>
            <div class="in-wrap">
              <input v-model="fbEditor.api_key"
                     :type="showFbKey ? 'text' : 'password'"
                     class="in in-mono"
                     name="admin-fb-key" autocomplete="new-password"
                     :placeholder="fbEditor.mode === 'edit' ? '留空 = 不改' : 'sk-...'" />
              <button type="button" class="in-tog" @click="showFbKey = !showFbKey">{{ showFbKey ? '隐' : '显' }}</button>
            </div>
          </label>
          <label class="fld">
            <span class="fk">优先级 <span class="fh-inline">(值越小越先试)</span></span>
            <input v-model.number="fbEditor.priority" type="number" min="1" max="999" class="in in-mono" />
          </label>
          <label class="fld fld-check">
            <input v-model="fbEditor.active" type="checkbox" class="cb" />
            <span class="fk">启用</span>
            <span class="fh-inline">仅启用的会进入试链</span>
          </label>
        </div>
        <div class="editor-actions">
          <button class="btn btn-ghost btn-sm" @click="closeFb">取消</button>
          <button class="btn btn-primary btn-sm" :disabled="fbSaving" @click="saveFb">
            {{ fbSaving ? '保存中…' : (fbEditor.mode === 'create' ? '入册' : '改章') }}
          </button>
        </div>
      </div>

      <!-- 表格 -->
      <div class="tbl-wrap">
        <table class="tbl" v-if="fallbackCount">
          <thead>
            <tr>
              <th class="th-st">状态</th>
              <th>名称</th>
              <th>接口地址</th>
              <th class="th-num">优先级</th>
              <th>密钥</th>
              <th>试通</th>
              <th class="th-op">操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="fb in gateway.fallbacks" :key="fb.id" :class="{ 'is-off': !fb.active }">
              <td class="td-st">
                <span class="st" :class="fb.active ? 'st-ok' : 'st-off'">
                  <span class="dot"></span>
                  {{ fb.active ? '启用' : '停用' }}
                </span>
              </td>
              <td class="td-name">{{ fb.label }}</td>
              <td class="td-url" :title="fb.base_url"><code>{{ maskUrl(fb.base_url) }}</code></td>
              <td class="td-num"><code>{{ fb.priority }}</code></td>
              <td class="td-key"><code>{{ fb.api_key_masked || '未设' }}</code></td>
              <td class="td-test">
                <span v-if="fbTests[fb.id]" class="st"
                      :class="{ 'st-ok': fbTests[fb.id].ok, 'st-err': fbTests[fb.id].ok === false }">
                  <span v-if="fbTests[fb.id].testing">试通中…</span>
                  <span v-else>{{ fbTests[fb.id].message }}</span>
                </span>
                <span v-else class="td-muted">—</span>
              </td>
              <td class="td-op">
                <button class="ico-btn" title="试通" :disabled="fbTests[fb.id]?.testing" @click="testFb(fb)">
                  <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M4 10l3 3L16 5"/></svg>
                </button>
                <button class="ico-btn" title="编辑" @click="openEditFb(fb)">
                  <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M14 3l3 3L7 16H4v-3L14 3Z"/></svg>
                </button>
                <button v-if="fb.active" class="ico-btn" title="停用" @click="toggleFbActive(fb, false)">
                  <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M6 6l8 8M14 6l-8 8"/></svg>
                </button>
                <button v-else class="ico-btn is-ok" title="启用" @click="toggleFbActive(fb, true)">
                  <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M4 10l3 3L16 5"/></svg>
                </button>
                <button v-if="!fb.active" class="ico-btn is-danger" title="删除" @click="deleteFb(fb)">
                  <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M4 6h12M8 6V4h4v2M6 6l1 10h6l1-10"/></svg>
                </button>
              </td>
            </tr>
          </tbody>
        </table>

        <div v-else class="empty">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.2" class="empty-glyph">
            <rect x="3" y="9" width="18" height="4" rx="0.5"/>
            <path d="M5 13v6h14v-6M10 15h4"/>
          </svg>
          <div class="empty-title">尚无备渠道</div>
          <div class="empty-hint">主接口宕机时,备渠道按优先级接管。点击右上「新增」登记。</div>
        </div>
      </div>
    </section>

    <!-- ============ §模型册 + 超时 table ============ -->
    <section class="panel">
      <div class="panel-head">
        <h2 class="panel-title">模型册</h2>
        <span class="panel-count">{{ modelCount }} 在册 · 远程池 {{ fetchedModels.length }}</span>
        <div class="panel-actions">
          <button class="btn btn-ghost btn-sm" :disabled="fetching" @click="fetchRemoteModels">
            <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5"><circle cx="10" cy="10" r="7"/><path d="M3 10h14M10 3c2 2.5 3 5.5 3 7s-1 4.5-3 7c-2-2.5-3-5.5-3-7s1-4.5 3-7Z"/></svg>
            {{ fetching ? '探询中…' : (fetchedModels.length ? '再探一次' : '探询远程') }}
          </button>
        </div>
      </div>

      <!-- 在册表 -->
      <div class="tbl-wrap">
        <table class="tbl" v-if="modelCount">
          <thead>
            <tr>
              <th class="th-idx">#</th>
              <th>模型编号</th>
              <th class="th-num">超时</th>
              <th class="th-tag">超时源</th>
              <th class="th-op">操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(m, i) in modelIds" :key="m + i">
              <td class="td-idx"><code>{{ String(i + 1).padStart(2, '0') }}</code></td>
              <td class="td-name"><code>{{ m }}</code></td>
              <td class="td-num"><code>{{ timeoutMap[m] ?? defaultTimeout }}<span class="td-unit">s</span></code></td>
              <td>
                <span class="tag" :class="timeoutMap[m] ? 'tag-gold' : 'tag-muted'">
                  {{ timeoutMap[m] ? '特定' : '默认' }}
                </span>
              </td>
              <td class="td-op">
                <button class="ico-btn is-danger" title="删除" :disabled="modelSaving" @click="removeModel(m)">
                  <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M4 6h12M8 6V4h4v2M6 6l1 10h6l1-10"/></svg>
                </button>
              </td>
            </tr>
          </tbody>
        </table>
        <div v-else class="empty">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.2" class="empty-glyph">
            <circle cx="12" cy="9" r="3"/>
            <path d="M5 20c0-4 3-7 7-7s7 3 7 7"/>
          </svg>
          <div class="empty-title">册中空空</div>
          <div class="empty-hint">探询远程或手工添录后保存。</div>
        </div>
      </div>

      <!-- 手工添录 bar -->
      <div class="add-bar">
        <input v-model="newModel" class="in in-mono"
               name="admin-new-model" autocomplete="off"
               placeholder="手工添录 · 填入模型编号"
               @keyup.enter="addManualModel" />
        <button class="btn btn-ghost btn-sm" :disabled="!newModel.trim() || modelSaving" @click="addManualModel">
          <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6"><path d="M10 4v12M4 10h12"/></svg>
          添录
        </button>
      </div>

      <!-- 远程池(展开) -->
      <div v-if="fetchedModels.length" class="pool-panel">
        <div class="pool-bar">
          <span class="pool-title">远程池 · {{ fetchedModels.length }} 编号</span>
          <button class="btn btn-ghost btn-xs" @click="selectAllFetched">全拣</button>
          <button class="btn btn-ghost btn-xs" @click="clearFetchedSelection">清拣</button>
          <span class="pool-rule"></span>
          <button class="btn btn-primary btn-sm" :disabled="selectedFetchedModels.length === 0 || modelSaving"
                  @click="addSelectedModels">
            拣 {{ selectedFetchedModels.length }} 个入册
          </button>
        </div>
        <div class="pool-grid">
          <label v-for="m in fetchedModels" :key="m" class="pool-row"
                 :class="{ 'is-picked': selectedFetchedModels.includes(m), 'is-in': modelIds.includes(m) }">
            <input type="checkbox" :checked="selectedFetchedModels.includes(m)" @change="togglePicked(m)" class="pool-cb" />
            <code class="pool-name">{{ m }}</code>
            <span v-if="modelIds.includes(m)" class="tag tag-gold">在册</span>
          </label>
        </div>
      </div>
    </section>

    <!-- ============ §重试策略 mini bar ============ -->
    <section class="panel panel-mini">
      <div class="panel-head">
        <h2 class="panel-title">重试策略</h2>
        <span class="panel-hint">READONLY · config.yaml</span>
      </div>
      <div class="mini-grid">
        <div class="mini-cell">
          <span class="mini-k">MAX ATTEMPTS</span>
          <span class="mini-v">{{ gateway?.retry_policy?.max_attempts_per_endpoint ?? '—' }}<span class="mini-u">次/端点</span></span>
        </div>
        <div class="mini-cell">
          <span class="mini-k">BACKOFF</span>
          <span class="mini-v mini-list">
            <code v-for="s in gateway?.retry_policy?.backoff_seconds || []" :key="s">{{ s }}s</code>
          </span>
        </div>
        <div class="mini-cell mini-cell-wide">
          <span class="mini-k">RETRYABLE HTTP</span>
          <span class="mini-v mini-list">
            <code v-for="c in gateway?.retry_policy?.retryable_http || []" :key="c">{{ c }}</code>
          </span>
        </div>
      </div>
    </section>

  </div>

  <div v-else-if="loading" class="loading-state">调档中 …</div>
  <div v-else-if="loadErr" class="error-state">✦ {{ loadErr }}</div>
</template>

<style scoped>
.gw {
  display: flex;
  flex-direction: column;
  gap: var(--space-6);
}

/* ============ Page header ============ */
.ph {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: var(--space-6);
  padding-bottom: var(--space-4);
  border-bottom: var(--border-hair) solid var(--color-border);
}
.ph-left { display: flex; flex-direction: column; gap: var(--space-1); min-width: 0; }
.ph-title {
  margin: 0;
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: var(--text-xl);
  letter-spacing: var(--tracking-wider);
  color: var(--color-text);
  line-height: 1.2;
}
.ph-sub {
  margin: 0;
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  color: var(--color-text-muted);
  letter-spacing: var(--tracking-wide);
}
.ph-right { display: inline-flex; gap: var(--space-2); flex-shrink: 0; }

/* ============ KPI cards ============ */
.kpi-row {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
  gap: var(--space-4);
}
.kpi {
  display: flex;
  gap: var(--space-3);
  padding: var(--space-4);
  background: var(--color-surface-1);
  border: 1px solid var(--color-border);
  border-radius: 6px;
  transition: border-color var(--duration-fast) var(--ease-out);
}
.kpi:hover { border-color: var(--color-gold-dim); }
.kpi-icon {
  width: 36px;
  height: 36px;
  border-radius: 4px;
  background: var(--color-surface-3);
  color: var(--color-gold);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}
.kpi-icon svg { width: 18px; height: 18px; }
.kpi-body { display: flex; flex-direction: column; gap: 2px; min-width: 0; flex: 1; }
.kpi-label {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-md);
  color: var(--color-text-muted);
  text-transform: uppercase;
}
.kpi-value {
  display: inline-flex;
  align-items: baseline;
  gap: var(--space-2);
  flex-wrap: wrap;
}
.kpi-num {
  font-family: var(--font-serif-latin);
  font-weight: 500;
  font-size: var(--text-2xl);
  color: var(--color-text);
  line-height: 1;
  letter-spacing: -0.01em;
}
.kpi-unit {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-xs);
  color: var(--color-text-muted);
}
.kpi-status {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-sm);
  display: inline-flex;
  align-items: center;
  gap: 4px;
}
.kpi-status.is-ok { color: var(--color-gold); }
.kpi-status.is-warn { color: var(--color-blood-hover); }
.kpi-hint {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

/* ============ Panel · 通用面板 ============ */
.panel {
  background: var(--color-surface-1);
  border: 1px solid var(--color-border);
  border-radius: 6px;
  overflow: hidden;
}
.panel-head {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  padding: var(--space-3) var(--space-5);
  border-bottom: var(--border-hair) solid var(--color-border);
  background: var(--color-surface-2);
}
.panel-title {
  margin: 0;
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: var(--text-md);
  letter-spacing: var(--tracking-wider);
  color: var(--color-text);
}
.panel-count {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text-muted);
}
.panel-hint {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-md);
  color: var(--color-text-dim);
}
.panel-actions { margin-left: auto; display: inline-flex; gap: var(--space-2); }
.panel-body { padding: var(--space-4) var(--space-5); }
.panel-mini { display: flex; flex-direction: column; }

/* ============ Buttons ============ */
.btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 6px var(--space-3);
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  letter-spacing: var(--tracking-wide);
  border: 1px solid var(--color-border-strong);
  background: transparent;
  color: var(--color-text-2);
  cursor: pointer;
  border-radius: 4px;
  transition: all var(--duration-fast) var(--ease-out);
  white-space: nowrap;
}
.btn svg { width: 14px; height: 14px; }
.btn:disabled { opacity: 0.4; cursor: not-allowed; }
.btn-sm { padding: 5px var(--space-3); font-size: var(--text-xs); }
.btn-xs { padding: 3px var(--space-2); font-size: 11px; }

.btn-primary {
  background: var(--color-gold);
  color: var(--color-bg);
  border-color: var(--color-gold);
}
.btn-primary:hover:not(:disabled) { background: var(--color-text); border-color: var(--color-text); }

.btn-ghost {
  background: transparent;
  color: var(--color-text-2);
  border-color: var(--color-border-strong);
}
.btn-ghost:hover:not(:disabled) { color: var(--color-gold); border-color: var(--color-gold-dim); background: var(--color-surface-3); }

/* ============ Form ============ */
.form-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
  gap: var(--space-4);
}
.fld { display: flex; flex-direction: column; gap: 6px; }
.fld-check {
  flex-direction: row;
  align-items: center;
  gap: var(--space-3);
  padding: var(--space-2) 0;
}
.fk {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-md);
  color: var(--color-text-muted);
  text-transform: uppercase;
}
.fh {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text-dim);
}
.fh-inline {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-xs);
  color: var(--color-text-dim);
  letter-spacing: var(--tracking-wide);
}

.in {
  width: 100%;
  padding: 7px var(--space-3);
  background: var(--color-bg-deep);
  border: 1px solid var(--color-border-strong);
  border-radius: 4px;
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
.in:focus { border-color: var(--color-gold-dim); }
.in::placeholder { color: var(--color-text-dim); }
.in-wrap {
  display: flex;
  align-items: stretch;
  background: var(--color-bg-deep);
  border: 1px solid var(--color-border-strong);
  border-radius: 4px;
  transition: border-color var(--duration-fast) var(--ease-out);
}
.in-wrap:focus-within { border-color: var(--color-gold-dim); }
.in-wrap .in { border: none; background: transparent; }
.in-tog {
  padding: 0 var(--space-3);
  background: transparent;
  border: none;
  color: var(--color-text-muted);
  cursor: pointer;
  display: inline-flex;
  align-items: center;
}
.in-tog svg { width: 14px; height: 14px; }
.in-tog:hover { color: var(--color-gold); }
.cb {
  appearance: none;
  width: 14px;
  height: 14px;
  border: 1px solid var(--color-border-strong);
  background: var(--color-bg-deep);
  cursor: pointer;
  position: relative;
  border-radius: 2px;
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

/* ============ Editor drawer ============ */
.editor {
  background: var(--color-surface-2);
  border-top: 1px solid var(--color-gold-dim);
  border-bottom: 1px solid var(--color-border);
}
.editor-head {
  display: flex;
  align-items: center;
  padding: var(--space-3) var(--space-5);
  border-bottom: var(--border-hair) solid var(--color-border);
}
.editor-tag {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  letter-spacing: var(--tracking-wider);
  color: var(--color-gold);
}
.editor-x {
  margin-left: auto;
  background: transparent;
  border: none;
  color: var(--color-text-muted);
  cursor: pointer;
  display: inline-flex;
  padding: var(--space-2);
}
.editor-x svg { width: 14px; height: 14px; }
.editor-x:hover { color: var(--color-blood-hover); }
.editor-body {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
  gap: var(--space-4);
  padding: var(--space-4) var(--space-5);
}
.editor-actions {
  display: flex;
  justify-content: flex-end;
  gap: var(--space-2);
  padding: var(--space-3) var(--space-5);
  border-top: var(--border-hair) solid var(--color-border);
  background: var(--color-surface-1);
}

/* ============ Table ============ */
.tbl-wrap { overflow-x: auto; }
.tbl {
  width: 100%;
  border-collapse: collapse;
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
}
.tbl thead th {
  padding: var(--space-2) var(--space-3);
  text-align: left;
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-md);
  color: var(--color-text-muted);
  text-transform: uppercase;
  border-bottom: var(--border-hair) solid var(--color-border);
  background: var(--color-surface-2);
  white-space: nowrap;
}
.tbl thead th.th-num, .tbl thead th.th-idx, .tbl thead th.th-op { text-align: right; }
.tbl thead th.th-tag { width: 88px; }
.tbl thead th.th-idx { width: 44px; }
.tbl thead th.th-st { width: 88px; }
.tbl tbody td {
  padding: var(--space-3);
  border-bottom: var(--border-hair) solid var(--color-border);
  color: var(--color-text);
  vertical-align: middle;
}
.tbl tbody tr { transition: background var(--duration-fast) var(--ease-out); }
.tbl tbody tr:hover { background: var(--color-surface-2); }
.tbl tbody tr.is-off { opacity: 0.55; }
.tbl tbody tr:last-child td { border-bottom: none; }

.td-idx, .td-num { text-align: right; }
.td-op { text-align: right; white-space: nowrap; }
.td-op .ico-btn + .ico-btn { margin-left: 4px; }
.td-name { font-weight: 500; color: var(--color-text); }
.td-url, .td-key { max-width: 260px; overflow: hidden; text-overflow: ellipsis; }
.td-url code, .td-key code, .td-idx code, .td-num code, .td-name code {
  font-family: var(--font-mono);
  font-size: var(--text-xs);
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text-2);
}
.td-name code { color: var(--color-text); }
.td-idx code { color: var(--color-gold); }
.td-num code { color: var(--color-gold); }
.td-unit { color: var(--color-text-muted); margin-left: 2px; }
.td-muted { color: var(--color-text-dim); font-family: var(--font-mono); font-size: 10px; }
.td-test .st { max-width: 180px; overflow: hidden; text-overflow: ellipsis; }

/* status pills */
.st {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 2px 8px;
  border-radius: 100px;
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-sm);
  white-space: nowrap;
}
.st .dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: currentColor;
}
.st-ok {
  color: var(--color-gold);
  background: rgba(201, 162, 74, 0.12);
  border: 1px solid var(--color-gold-dim);
}
.st-err {
  color: var(--color-blood-hover);
  background: rgba(139, 30, 26, 0.12);
  border: 1px solid var(--color-blood);
}
.st-off {
  color: var(--color-text-muted);
  background: transparent;
  border: 1px solid var(--color-border);
}

/* tag pills */
.tag {
  display: inline-flex;
  align-items: center;
  padding: 2px 6px;
  border-radius: 3px;
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-sm);
}
.tag-gold {
  color: var(--color-gold);
  background: rgba(201, 162, 74, 0.10);
  border: 1px solid var(--color-gold-dim);
}
.tag-muted {
  color: var(--color-text-muted);
  background: var(--color-surface-3);
  border: 1px solid var(--color-border);
}

/* icon buttons in tables */
.ico-btn {
  width: 26px;
  height: 26px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  background: transparent;
  border: 1px solid transparent;
  color: var(--color-text-muted);
  cursor: pointer;
  border-radius: 3px;
  transition: all var(--duration-fast) var(--ease-out);
}
.ico-btn svg { width: 14px; height: 14px; }
.ico-btn:hover { color: var(--color-gold); border-color: var(--color-border); background: var(--color-surface-3); }
.ico-btn:disabled { opacity: 0.3; cursor: not-allowed; }
.ico-btn.is-ok:hover { color: var(--color-gold); border-color: var(--color-gold-dim); }
.ico-btn.is-danger:hover { color: var(--color-blood-hover); border-color: var(--color-blood); background: rgba(139, 30, 26, 0.08); }

/* ============ Empty state ============ */
.empty {
  padding: var(--space-8) var(--space-6);
  text-align: center;
  color: var(--color-text-muted);
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: var(--space-2);
}
.empty-glyph {
  width: 40px;
  height: 40px;
  color: var(--color-text-dim);
  margin-bottom: var(--space-1);
}
.empty-title {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-md);
  color: var(--color-text-2);
  letter-spacing: var(--tracking-wider);
}
.empty-hint {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-xs);
  color: var(--color-text-muted);
  letter-spacing: var(--tracking-wide);
  max-width: 320px;
}

/* ============ Add bar (模型手工添录) ============ */
.add-bar {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  padding: var(--space-3) var(--space-5);
  background: var(--color-bg-deep);
  border-top: var(--border-hair) solid var(--color-border);
}
.add-bar .in { max-width: 480px; }

/* ============ 远程池 ============ */
.pool-panel {
  background: var(--color-surface-2);
  border-top: var(--border-hair) solid var(--color-border);
}
.pool-bar {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  padding: var(--space-3) var(--space-5);
  border-bottom: var(--border-hair) solid var(--color-border);
}
.pool-title {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  letter-spacing: var(--tracking-wider);
  color: var(--color-text-2);
}
.pool-rule { flex: 1; height: 1px; background: var(--color-border); }
.pool-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
  gap: 0;
  padding: var(--space-2) 0;
}
.pool-row {
  display: grid;
  grid-template-columns: 18px minmax(0, 1fr) auto;
  align-items: center;
  gap: var(--space-3);
  padding: 6px var(--space-5);
  cursor: pointer;
  transition: background var(--duration-fast) var(--ease-out);
}
.pool-row:hover { background: var(--color-surface-3); }
.pool-row.is-picked { background: rgba(201, 162, 74, 0.06); }
.pool-cb {
  appearance: none;
  width: 14px;
  height: 14px;
  border: 1px solid var(--color-border-strong);
  background: var(--color-bg-deep);
  cursor: pointer;
  position: relative;
  border-radius: 2px;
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
  font-size: var(--text-xs);
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text-2);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

/* ============ §重试 mini grid ============ */
.mini-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
  gap: var(--space-4);
  padding: var(--space-4) var(--space-5);
}
.mini-cell-wide { grid-column: span 2; min-width: 0; }
.mini-cell {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: var(--space-3);
  background: var(--color-bg-deep);
  border: 1px solid var(--color-border);
  border-radius: 4px;
}
.mini-k {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-md);
  color: var(--color-text-muted);
  text-transform: uppercase;
}
.mini-v {
  font-family: var(--font-serif-latin);
  font-weight: 500;
  font-size: var(--text-lg);
  color: var(--color-gold);
  display: inline-flex;
  align-items: baseline;
  gap: 4px;
}
.mini-u {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-xs);
  color: var(--color-text-muted);
  font-weight: normal;
}
.mini-list {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  font-size: var(--text-sm);
}
.mini-list code {
  font-family: var(--font-mono);
  font-size: var(--text-xs);
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text);
  padding: 2px 6px;
  background: var(--color-surface-2);
  border: 1px solid var(--color-border);
  border-radius: 3px;
}

/* ============ Loading / Error ============ */
.loading-state, .error-state {
  padding: var(--space-8);
  text-align: center;
  font-family: var(--font-serif-cjk);
  color: var(--color-text-muted);
  letter-spacing: var(--tracking-wide);
}
.error-state { color: var(--color-blood-hover); }

/* ============ 响应式 ============ */
@media (max-width: 1240px) {
  .ph { flex-direction: column; align-items: flex-start; gap: var(--space-3); }
  .ph-right { align-self: flex-end; }
}
@media (max-width: 900px) {
  .form-grid, .editor-body { grid-template-columns: 1fr; }
  .kpi-row { grid-template-columns: repeat(2, 1fr); }
  .mini-cell-wide { grid-column: span 1; }
}
</style>
