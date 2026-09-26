<script setup>
import { ref, watch, computed, nextTick, onMounted, onBeforeUnmount } from 'vue'
import { adminApi } from '@/api'
import { getErrorMessage, isUnauthorizedError } from '@/adminRequests'
import { useConfirm } from '@/composables/useConfirm'
import { phaseLabel, roleLabel, formatUpdatedAt, PHASE_ORDER, ROLE_LABELS } from './tacticsLabels'

const props = defineProps({
  open: { type: Boolean, default: false },
  mode: { type: String, default: 'edit' }, // edit | create
  templateId: { type: String, default: '' },
})

const emit = defineEmits(['close', 'saved', 'deleted', 'unauthorized', 'conflict'])
const confirm = useConfirm()
const closeBtn = ref(null)
let opener = null

watch(() => props.open, async (open, wasOpen) => {
  if (open && !wasOpen) {
    opener = document.activeElement
    await nextTick()
    closeBtn.value?.focus()
  } else if (!open && wasOpen) {
    await nextTick()
    opener?.focus?.()
    opener = null
  }
})

function onKeydown(event) {
  if (props.open && event.key === 'Escape') emit('close')
}
onMounted(() => window.addEventListener('keydown', onKeydown))
onBeforeUnmount(() => window.removeEventListener('keydown', onKeydown))

const loading = ref(false)
const saving = ref(false)
const previewing = ref(false)
const err = ref(null)

const form = ref(emptyForm())
const variables = ref([])
const variablesError = ref(null)
const previewResult = ref(null)
const previewModel = ref('')
const mockJson = ref('{}')
const showAdvanced = ref(false)

const isCreate = computed(() => props.mode === 'create')
const phaseOptions = PHASE_ORDER.filter((p) => p !== 'unknown')
const roleOptions = Object.keys(ROLE_LABELS).filter((k) => k !== '' && k !== '*')

function emptyForm() {
  return {
    id: '',
    phase: 'night',
    role_code: '',
    active: true,
    system_template: '',
    user_template: '',
    llm_params: {},
    updated_at: '',
  }
}

function reset() {
  form.value = emptyForm()
  variables.value = []
  variablesError.value = null
  previewResult.value = null
  previewModel.value = ''
  mockJson.value = '{}'
  err.value = null
}

async function loadDetail(id) {
  if (!id) return
  loading.value = true
  err.value = null
  try {
    const detailRes = await adminApi.tactics.get(id)
    const d = detailRes.data || {}
    form.value = {
      id: d.id || id,
      phase: d.phase || 'night',
      role_code: d.role_code || '',
      active: d.active !== false,
      system_template: d.system_template || '',
      user_template: d.user_template || '',
      llm_params: d.llm_params && typeof d.llm_params === 'object' ? { ...d.llm_params } : {},
      updated_at: d.updated_at || '',
    }
    await loadVariables(id)
    previewResult.value = null
  } catch (e) {
    if (isUnauthorizedError(e)) emit('unauthorized')
    err.value = getErrorMessage(e, '读取策略失败')
  } finally {
    loading.value = false
  }
}

async function loadVariables(id) {
  variablesError.value = null
  try {
    const res = await adminApi.tactics.variables(id)
    variables.value = res.data?.variables || []
    mockJson.value = JSON.stringify(Object.fromEntries(variables.value.map(v => [v.name, v.sample])), null, 2)
  } catch (e) {
    if (isUnauthorizedError(e)) emit('unauthorized')
    variables.value = []
    mockJson.value = '{}'
    variablesError.value = getErrorMessage(e, '变量读取失败')
  }
}

watch(
  () => [props.open, props.mode, props.templateId],
  ([open, mode, id]) => {
    if (!open) return
    if (mode === 'create') {
      reset()
      form.value.phase = 'night'
    } else if (id) {
      loadDetail(id)
    }
  },
  { immediate: true },
)

function parseMockContext() {
  try {
    const obj = JSON.parse(mockJson.value || '{}')
    if (!obj || typeof obj !== 'object' || Array.isArray(obj)) {
      throw new Error('mock_context 必须是 JSON 对象')
    }
    return obj
  } catch (e) {
    throw new Error(e.message || 'mock_context JSON 无效')
  }
}

async function save() {
  saving.value = true
  err.value = null
  try {
    if (isCreate.value) {
      const id = String(form.value.id || '').trim()
      if (!id) throw new Error('模板 id 不能为空')
      if (!form.value.phase) throw new Error('phase 不能为空')
      const res = await adminApi.tactics.create({
        id,
        phase: form.value.phase,
        role_code: form.value.role_code || '',
        active: !!form.value.active,
        system_template: form.value.system_template || '',
        user_template: form.value.user_template || '',
        llm_params: form.value.llm_params || {},
      })
      emit('saved', res.data)
    } else {
      const res = await adminApi.tactics.update(form.value.id, {
        phase: form.value.phase,
        role_code: form.value.role_code || '',
        active: !!form.value.active,
        system_template: form.value.system_template || '',
        user_template: form.value.user_template || '',
        llm_params: form.value.llm_params || {},
        if_updated_at: form.value.updated_at || '',
      })
      form.value.updated_at = res.data?.updated_at || form.value.updated_at
      emit('saved', res.data)
    }
  } catch (e) {
    if (isUnauthorizedError(e)) emit('unauthorized')
    else if (e?.response?.status === 409) {
      emit('conflict', getErrorMessage(e, '模板已被更新，请刷新后重试'))
      if (!isCreate.value && form.value.id) await loadDetail(form.value.id)
    } else {
      err.value = getErrorMessage(e, e.message || '保存失败')
    }
  } finally {
    saving.value = false
  }
}

async function softDelete() {
  if (isCreate.value || !form.value.id) return
  const ok = await confirm({
    title: `停用「${form.value.id}」？`,
    body: '停用后新对局不再使用此策略，可随时重新启用。',
    confirmText: '停用', cancelText: '取消', variant: 'danger',
  })
  if (!ok) return
  saving.value = true
  err.value = null
  try {
    const res = await adminApi.tactics.remove(form.value.id, form.value.updated_at || '')
    form.value.active = false
    form.value.updated_at = res.data?.updated_at || form.value.updated_at
    emit('deleted', res.data || form.value)
  } catch (e) {
    if (isUnauthorizedError(e)) emit('unauthorized')
    else if (e?.response?.status === 409) {
      emit('conflict', '策略已被更新，请确认最新状态后重试')
      await loadDetail(form.value.id)
    } else err.value = getErrorMessage(e, '停用失败')
  } finally {
    saving.value = false
  }
}

async function restore() {
  if (isCreate.value || !form.value.id) return
  saving.value = true
  err.value = null
  try {
    const res = await adminApi.tactics.update(form.value.id, {
      active: true, if_updated_at: form.value.updated_at || '',
    })
    form.value.active = res.data?.active !== false
    form.value.updated_at = res.data?.updated_at || form.value.updated_at
    emit('saved', res.data)
  } catch (e) {
    if (isUnauthorizedError(e)) emit('unauthorized')
    else if (e?.response?.status === 409) {
      emit('conflict', '策略已被更新，请确认最新状态后重试')
      await loadDetail(form.value.id)
    } else err.value = getErrorMessage(e, '启用失败')
  } finally {
    saving.value = false
  }
}

async function runPreview() {
  if (isCreate.value) {
    err.value = '请先创建并保存模板，再预览'
    return
  }
  if (variablesError.value) {
    err.value = '变量读取失败，请重试后再预览'
    return
  }
  previewing.value = true
  err.value = null
  previewResult.value = null
  try {
    const mock_context = parseMockContext()
    const payload = { mock_context }
    if (previewModel.value.trim()) payload.model = previewModel.value.trim()
    const res = await adminApi.tactics.preview(form.value.id, payload)
    previewResult.value = res.data
  } catch (e) {
    if (isUnauthorizedError(e)) emit('unauthorized')
    else err.value = getErrorMessage(e, e.message || '预览失败')
  } finally {
    previewing.value = false
  }
}

function setLlmParam(key, raw) {
  const next = { ...(form.value.llm_params || {}) }
  if (raw === '' || raw == null) {
    delete next[key]
  } else if (key === 'temperature') {
    const n = Number(raw)
    if (!Number.isNaN(n)) next[key] = n
  } else if (key === 'max_output_tokens') {
    const n = parseInt(raw, 10)
    if (!Number.isNaN(n)) next[key] = n
  } else {
    next[key] = raw
  }
  form.value.llm_params = next
}
</script>

<template>
  <aside class="drawer" :class="{ 'is-open': open }" :aria-hidden="!open" :inert="!open" aria-label="策略编辑">
    <div class="drawer-head">
      <div class="dh-left">
        <h3 class="dh-title">{{ isCreate ? '新建策略' : '策略详札' }}</h3>
        <p class="dh-sub" v-if="!isCreate">{{ form.id || templateId }}</p>
      </div>
      <button ref="closeBtn" type="button" class="btn btn-ghost btn-sm" @click="emit('close')">合</button>
    </div>

    <div v-if="loading" class="drawer-splash">调 档 中 …</div>
    <div v-else class="drawer-body">
      <div v-if="err" class="drawer-err">✦ {{ err }}</div>

      <div class="field-grid">
        <label class="field" v-if="isCreate">
          <span class="field-k">模板 id</span>
          <input v-model="form.id" class="field-input" placeholder="night.example.action" spellcheck="false" />
        </label>
        <label class="field">
          <span class="field-k">相位 phase</span>
          <select v-model="form.phase" class="field-input">
            <option v-for="p in phaseOptions" :key="p" :value="p">{{ phaseLabel(p) }} · {{ p }}</option>
          </select>
        </label>
        <label class="field">
          <span class="field-k">角色 role_code</span>
          <select v-model="form.role_code" class="field-input">
            <option value="">通用 · *</option>
            <option v-for="r in roleOptions" :key="r" :value="r">{{ roleLabel(r) }} · {{ r }}</option>
          </select>
        </label>
        <label class="field field-row">
          <span class="field-k">启用 active</span>
          <input v-model="form.active" type="checkbox" class="field-check" />
          <span class="field-hint">{{ form.active ? '在役' : '软删/停用' }}</span>
        </label>
        <div class="field" v-if="!isCreate">
          <span class="field-k">updated_at</span>
          <code class="field-code">{{ formatUpdatedAt(form.updated_at) }}</code>
        </div>
      </div>

      <label class="field field-block">
        <span class="field-k">system_template</span>
        <textarea v-model="form.system_template" class="field-area" rows="8" spellcheck="false" />
      </label>
      <label class="field field-block">
        <span class="field-k">user_template</span>
        <textarea v-model="form.user_template" class="field-area" rows="6" spellcheck="false" />
      </label>

      <button type="button" class="btn btn-ghost btn-sm adv-toggle" @click="showAdvanced = !showAdvanced">
        {{ showAdvanced ? '收起 llm_params' : '展开 llm_params' }}
      </button>
      <div v-if="showAdvanced" class="field-grid">
        <label class="field">
          <span class="field-k">temperature</span>
          <input
            class="field-input"
            :value="form.llm_params.temperature ?? ''"
            @input="setLlmParam('temperature', $event.target.value)"
            placeholder="可选"
          />
        </label>
        <label class="field">
          <span class="field-k">max_output_tokens</span>
          <input
            class="field-input"
            :value="form.llm_params.max_output_tokens ?? ''"
            @input="setLlmParam('max_output_tokens', $event.target.value)"
            placeholder="可选"
          />
        </label>
      </div>

      <div class="actions">
        <button type="button" class="btn btn-primary btn-sm" :disabled="saving" @click="save">
          {{ saving ? '落档中…' : (isCreate ? '创建' : '保存') }}
        </button>
        <button
          v-if="!isCreate && form.active"
          type="button"
          class="btn btn-ghost btn-sm is-danger"
          :disabled="saving"
          @click="softDelete"
        >停用</button>
        <button
          v-else-if="!isCreate && !form.active"
          type="button"
          class="btn btn-ghost btn-sm"
          :disabled="saving"
          @click="restore"
        >重新启用</button>
      </div>

      <section v-if="!isCreate" class="block">
        <div class="block-head">
          <h4 class="block-title">变量</h4>
          <span class="block-hint">GET /tactics/variables/{id}</span>
        </div>
        <div v-if="variablesError" class="block-empty">变量读取失败 · {{ variablesError }} <button type="button" class="btn btn-ghost btn-sm" @click="loadVariables(form.id)">重试</button></div>
        <div v-else-if="variables.length" class="var-list">
          <div v-for="v in variables" :key="v.name" class="var-row">
            <code class="var-name">{{ v.name }}</code>
            <span class="var-sample">{{ v.sample }}</span>
          </div>
        </div>
        <div v-else class="block-empty">未解析到 {var} 占位</div>
      </section>

      <section v-if="!isCreate" class="block">
        <div class="block-head">
          <h4 class="block-title">真实预览</h4>
          <span class="block-hint">POST /tactics/{id}/preview</span>
        </div>
        <label class="field field-block">
          <span class="field-k">mock_context JSON</span>
          <textarea v-model="mockJson" class="field-area mono" rows="7" spellcheck="false" />
        </label>
        <label class="field">
          <span class="field-k">model 覆盖（可选）</span>
          <input v-model="previewModel" class="field-input" placeholder="留空则用主渠道可用模型" spellcheck="false" />
        </label>
        <button type="button" class="btn btn-ghost btn-sm" :disabled="previewing || !!variablesError" @click="runPreview">
          {{ previewing ? '推演中…' : '跑预览' }}
        </button>
        <div v-if="previewResult" class="preview">
          <div class="preview-meta">{{ previewResult.model || '—' }} · latency {{ previewResult.latency_ms ?? '—' }} ms</div>
          <div class="preview-k">system</div>
          <pre class="preview-pre">{{ previewResult.system }}</pre>
          <div class="preview-k">user</div>
          <pre class="preview-pre">{{ previewResult.user }}</pre>
          <div class="preview-k">response</div>
          <pre class="preview-pre is-gold">{{ previewResult.response }}</pre>
        </div>
      </section>
    </div>
  </aside>
</template>

<style scoped>
.drawer {
  position: fixed;
  top: 0;
  right: 0;
  width: min(480px, 100vw);
  height: 100vh;
  /* The admin shell header is --z-nav (100); keep the drawer controls above it. */
  z-index: var(--z-modal);
  background:
    linear-gradient(180deg, rgba(255, 255, 255, 0.02) 0%, transparent 8%),
    var(--color-surface-1);
  border-left: 1px solid var(--color-border);
  box-shadow: -24px 0 48px -28px rgba(0, 0, 0, 0.75);
  transform: translateX(104%);
  transition: transform 220ms cubic-bezier(0.22, 1, 0.36, 1);
  pointer-events: none;
  display: flex;
  flex-direction: column;
}
.drawer.is-open {
  transform: translateX(0);
  pointer-events: auto;
}
.drawer-head {
  display: flex;
  align-items: flex-start;
  gap: var(--space-3);
  padding: var(--space-5);
  border-bottom: 1px solid rgba(201, 162, 74, 0.12);
}
.dh-left { flex: 1; min-width: 0; }
.dh-title {
  margin: 0;
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: var(--text-md);
  letter-spacing: var(--tracking-wider);
  color: var(--color-text);
}
.dh-sub {
  margin: 4px 0 0;
  font-family: var(--font-mono);
  font-size: 10px;
  color: var(--color-text-muted);
  word-break: break-all;
}
.drawer-body {
  flex: 1;
  overflow: auto;
  padding: var(--space-5);
  display: flex;
  flex-direction: column;
  gap: var(--space-4);
}
.drawer-splash, .drawer-err {
  padding: var(--space-4);
  font-family: var(--font-serif-cjk);
  color: var(--color-text-muted);
}
.drawer-err { color: var(--color-blood-hover); }
.field-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: var(--space-3);
}
.field { display: flex; flex-direction: column; gap: 6px; min-width: 0; }
.field-block { display: flex; flex-direction: column; gap: 6px; }
.field-row { flex-direction: row; align-items: center; gap: 10px; }
.field-k {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text-muted);
  text-transform: uppercase;
}
.field-input, .field-area {
  width: 100%;
  box-sizing: border-box;
  padding: 8px 10px;
  border-radius: 5px;
  border: 1px solid var(--color-border);
  background: rgba(0, 0, 0, 0.25);
  color: var(--color-text-2);
  font-family: var(--font-mono);
  font-size: 12px;
  outline: none;
}
.field-area {
  font-family: var(--font-sans);
  line-height: 1.5;
  resize: vertical;
  min-height: 96px;
}
.field-area.mono { font-family: var(--font-mono); font-size: 11px; }
.field-input:focus, .field-area:focus {
  border-color: var(--color-gold-dim);
  box-shadow: 0 0 0 1px rgba(201, 162, 74, 0.15);
}
.field-check { accent-color: var(--color-gold); }
.field-hint { font-family: var(--font-mono); font-size: 10px; color: var(--color-text-muted); }
.field-code {
  font-family: var(--font-mono);
  font-size: 11px;
  color: var(--color-gold);
}
.actions { display: flex; flex-wrap: wrap; gap: var(--space-2); }
.btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 7px var(--space-4);
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  border: 1px solid transparent;
  background: transparent;
  color: var(--color-text-2);
  cursor: pointer;
  border-radius: 5px;
}
.btn:disabled { opacity: 0.4; cursor: not-allowed; }
.btn-sm { padding: 6px var(--space-3); font-size: var(--text-xs); }
.btn-ghost {
  border-color: var(--color-border);
  background: linear-gradient(180deg, rgba(255,255,255,0.02), transparent);
}
.btn-ghost:hover:not(:disabled) { color: var(--color-gold); border-color: var(--color-gold-dim); }
.btn-ghost.is-danger:hover:not(:disabled) { color: var(--color-blood-hover); border-color: rgba(139, 30, 26, 0.45); }
.btn-primary {
  color: #1a1408;
  border-color: rgba(201, 162, 74, 0.55);
  background: linear-gradient(180deg, rgba(230, 196, 120, 0.95), rgba(201, 162, 74, 0.88));
}
.btn-primary:hover:not(:disabled) { filter: brightness(1.05); }
.adv-toggle { align-self: flex-start; }
.block {
  border-top: 1px solid rgba(201, 162, 74, 0.1);
  padding-top: var(--space-4);
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
}
.block-head { display: flex; align-items: baseline; gap: var(--space-3); flex-wrap: wrap; }
.block-title {
  margin: 0;
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: var(--text-sm);
  letter-spacing: var(--tracking-wider);
  color: var(--color-text);
}
.block-hint { font-family: var(--font-mono); font-size: 9px; color: var(--color-text-muted); }
.block-empty { font-family: var(--font-mono); font-size: 11px; color: var(--color-text-muted); }
.var-list { display: flex; flex-direction: column; gap: 6px; }
.var-row {
  display: grid;
  grid-template-columns: 110px 1fr;
  gap: 10px;
  padding: 6px 8px;
  background: rgba(0, 0, 0, 0.18);
  border-radius: 4px;
}
.var-name { color: var(--color-gold); font-size: 11px; }
.var-sample {
  font-family: var(--font-sans);
  font-size: 12px;
  color: var(--color-text-2);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.preview { display: flex; flex-direction: column; gap: 8px; }
.preview-meta { font-family: var(--font-mono); font-size: 10px; color: var(--color-text-muted); }
.preview-k {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-gold-dim);
  text-transform: uppercase;
}
.preview-pre {
  margin: 0;
  padding: 10px;
  border-radius: 5px;
  background: rgba(0, 0, 0, 0.28);
  border: 1px solid var(--color-border);
  color: var(--color-text-2);
  font-family: var(--font-mono);
  font-size: 11px;
  line-height: 1.45;
  white-space: pre-wrap;
  word-break: break-word;
  max-height: 180px;
  overflow: auto;
}
.preview-pre.is-gold { color: var(--color-gold); }
@media (max-width: 720px) {
  .drawer { width: 100vw; }
  .field-grid { grid-template-columns: 1fr; }
  .var-row { grid-template-columns: 1fr; }
}
</style>
