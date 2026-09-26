<script setup>
import { ref, watch, computed, nextTick, onMounted, onBeforeUnmount } from 'vue'
import { adminApi } from '@/api'
import { getErrorMessage, isUnauthorizedError } from '@/adminRequests'
import { useConfirm } from '@/composables/useConfirm'

const props = defineProps({
  open: { type: Boolean, default: false },
  mode: { type: String, default: 'edit' }, // edit | create
  code: { type: String, default: '' },
  roleOptions: { type: Array, default: () => [] },
  roleLoadError: { type: String, default: '' },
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
const traitsText = ref('')
const previewRole = ref('VILLAGER')
const previewScene = ref('白天发言')
const previewResult = ref(null)

const isCreate = computed(() => props.mode === 'create')

const SCENE_PRESETS = ['白天发言', '夜间行动', '投票陈词', '遗言', '自曝压力']

function emptyForm() {
  return {
    code: '',
    name: '',
    description: '',
    traits: [],
    speech_style: '',
    active: true,
    weight: 100,
    updated_at: '',
  }
}

function formatUpdatedAt(iso) {
  if (!iso) return '—'
  try {
    const d = new Date(iso)
    if (Number.isNaN(d.getTime())) return iso
    const y = d.getFullYear()
    const M = String(d.getMonth() + 1).padStart(2, '0')
    const D = String(d.getDate()).padStart(2, '0')
    const h = String(d.getHours()).padStart(2, '0')
    const m = String(d.getMinutes()).padStart(2, '0')
    return `${y}-${M}-${D} ${h}:${m}`
  } catch {
    return iso
  }
}

function parseTraits(text) {
  return String(text || '')
    .split(/[\n,，、]/)
    .map((s) => s.trim())
    .filter(Boolean)
}

function reset() {
  form.value = emptyForm()
  traitsText.value = ''
  previewResult.value = null
  err.value = null
  previewRole.value = 'VILLAGER'
  previewScene.value = '白天发言'
}

function applyTemper(d) {
  form.value = {
    code: d.code || '',
    name: d.name || '',
    description: d.description || '',
    traits: Array.isArray(d.traits) ? [...d.traits] : [],
    speech_style: d.speech_style || '',
    active: d.active !== false,
    weight: Number.isFinite(Number(d.weight)) ? Number(d.weight) : 100,
    updated_at: d.updated_at || '',
  }
  traitsText.value = (form.value.traits || []).join('、')
  previewResult.value = null
}

async function loadDetail(code) {
  if (!code) return
  loading.value = true
  err.value = null
  try {
    // list 已有全量字段；无独立 get，用 list 定位
    const res = await adminApi.tempers.list()
    const list = Array.isArray(res.data) ? res.data : []
    const hit = list.find((item) => item.code === code)
    if (!hit) throw new Error('性格不存在')
    applyTemper(hit)
  } catch (e) {
    if (isUnauthorizedError(e)) emit('unauthorized')
    err.value = getErrorMessage(e, e.message || '读取性格失败')
  } finally {
    loading.value = false
  }
}

watch(
  () => [props.open, props.mode, props.code],
  ([open, mode, code]) => {
    if (!open) return
    if (mode === 'create') {
      reset()
    } else if (code) {
      loadDetail(code)
    }
  },
  { immediate: true },
)

async function save() {
  saving.value = true
  err.value = null
  try {
    const traits = parseTraits(traitsText.value)
    const weight = Number(form.value.weight)
    if (!Number.isFinite(weight) || weight < 0) throw new Error('weight 必须是非负数字')

    if (isCreate.value) {
      const code = String(form.value.code || '').trim()
      const name = String(form.value.name || '').trim()
      if (!code) throw new Error('性格 code 不能为空')
      if (!name) throw new Error('性格名称不能为空')
      const res = await adminApi.tempers.create({
        code,
        name,
        description: form.value.description || '',
        traits,
        speech_style: form.value.speech_style || '',
        active: !!form.value.active,
        weight,
      })
      emit('saved', res.data)
    } else {
      const res = await adminApi.tempers.update(form.value.code, {
        name: form.value.name || '',
        description: form.value.description || '',
        traits,
        speech_style: form.value.speech_style || '',
        active: !!form.value.active,
        weight,
        if_updated_at: form.value.updated_at || '',
      })
      applyTemper(res.data || {})
      emit('saved', res.data)
    }
  } catch (e) {
    if (isUnauthorizedError(e)) emit('unauthorized')
    else if (e?.response?.status === 409) {
      emit('conflict', getErrorMessage(e, '性格已被更新，请刷新后重试'))
      if (!isCreate.value && form.value.code) await loadDetail(form.value.code)
    } else {
      err.value = getErrorMessage(e, e.message || '保存失败')
    }
  } finally {
    saving.value = false
  }
}

async function softDelete() {
  if (isCreate.value || !form.value.code) return
  const ok = await confirm({
    title: `停用「${form.value.name || form.value.code}」？`,
    body: '停用后新对局不再抽取此性格，可随时重新启用。',
    confirmText: '停用', cancelText: '取消', variant: 'danger',
  })
  if (!ok) return
  saving.value = true
  err.value = null
  try {
    const res = await adminApi.tempers.remove(form.value.code, form.value.updated_at || '')
    applyTemper(res.data || { ...form.value, active: false })
    emit('deleted', res.data || form.value)
  } catch (e) {
    if (isUnauthorizedError(e)) emit('unauthorized')
    else if (e?.response?.status === 409) {
      emit('conflict', '性格已被更新，请确认最新状态后重试')
      await loadDetail(form.value.code)
    } else err.value = getErrorMessage(e, '停用失败')
  } finally {
    saving.value = false
  }
}

async function restore() {
  if (isCreate.value || !form.value.code) return
  saving.value = true
  err.value = null
  try {
    const res = await adminApi.tempers.update(form.value.code, {
      active: true, if_updated_at: form.value.updated_at || '',
    })
    applyTemper(res.data || {})
    emit('saved', res.data)
  } catch (e) {
    if (isUnauthorizedError(e)) emit('unauthorized')
    else if (e?.response?.status === 409) {
      emit('conflict', '性格已被更新，请确认最新状态后重试')
      await loadDetail(form.value.code)
    } else err.value = getErrorMessage(e, '启用失败')
  } finally {
    saving.value = false
  }
}

async function runPreview() {
  if (isCreate.value) {
    err.value = '请先创建并保存性格，再预览'
    return
  }
  if (!previewRole.value) {
    err.value = '请选择预览角色'
    return
  }
  if (props.roleLoadError) {
    err.value = '角色目录读取失败，请重试后再预览'
    return
  }
  if (!props.roleOptions.length) {
    err.value = '角色目录为空，暂时无法预览'
    return
  }
  previewing.value = true
  err.value = null
  previewResult.value = null
  try {
    const res = await adminApi.tempers.preview(form.value.code, {
      role_code: previewRole.value,
      scene: previewScene.value || '白天发言',
    })
    previewResult.value = res.data
  } catch (e) {
    if (isUnauthorizedError(e)) emit('unauthorized')
    else err.value = getErrorMessage(e, '预览失败')
  } finally {
    previewing.value = false
  }
}

function roleLabel(opt) {
  if (!opt) return ''
  if (typeof opt === 'string') return opt
  return `${opt.name || opt.code}${opt.code ? ` · ${opt.code}` : ''}`
}
</script>

<template>
  <aside class="drawer" :class="{ 'is-open': open }" :aria-hidden="!open" :inert="!open" aria-label="性格编辑">
    <div class="drawer-head">
      <div class="dh-left">
        <h3 class="dh-title">{{ isCreate ? '新建性格' : '性格详札' }}</h3>
        <p class="dh-sub" v-if="!isCreate">{{ form.code || code }}</p>
      </div>
      <button ref="closeBtn" type="button" class="btn btn-ghost btn-sm" @click="emit('close')">合</button>
    </div>

    <div v-if="loading" class="drawer-splash">调 档 中 …</div>
    <div v-else class="drawer-body">
      <div v-if="err" class="drawer-err">✦ {{ err }}</div>

      <div class="field-grid">
        <label class="field" v-if="isCreate">
          <span class="field-k">code</span>
          <input v-model="form.code" class="field-input" placeholder="rational_analyst" spellcheck="false" />
        </label>
        <label class="field">
          <span class="field-k">名称</span>
          <input v-model="form.name" class="field-input" placeholder="理性分析型" />
        </label>
        <label class="field">
          <span class="field-k">权重 weight</span>
          <input v-model.number="form.weight" class="field-input" type="number" min="0" step="1" />
        </label>
        <label class="field field-row">
          <span class="field-k">启用</span>
          <input v-model="form.active" type="checkbox" class="field-check" />
          <span class="field-hint">{{ form.active ? '在役' : '停用' }}</span>
        </label>
        <div class="field" v-if="!isCreate">
          <span class="field-k">updated_at</span>
          <code class="field-code">{{ formatUpdatedAt(form.updated_at) }}</code>
        </div>
      </div>

      <label class="field field-block">
        <span class="field-k">简介 description</span>
        <textarea v-model="form.description" class="field-area" rows="4" />
      </label>
      <label class="field field-block">
        <span class="field-k">特质 traits（顿号 / 逗号 / 换行分隔）</span>
        <textarea v-model="traitsText" class="field-area" rows="3" placeholder="主动、果断、乐观" />
      </label>
      <label class="field field-block">
        <span class="field-k">说话风格 speech_style</span>
        <textarea v-model="form.speech_style" class="field-area" rows="3" />
      </label>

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
          <h4 class="block-title">发言预览沙盒</h4>
          <span class="block-hint">POST /tempers/{code}/preview</span>
        </div>
        <div v-if="roleLoadError" class="drawer-err">角色目录读取失败 · {{ roleLoadError }}</div>
        <div class="field-grid">
          <label class="field">
            <span class="field-k">角色 role_code</span>
            <select v-model="previewRole" class="field-input">
              <option
                v-for="r in roleOptions"
                :key="r.code || r"
                :value="r.code || r"
              >{{ roleLabel(r) }}</option>
            </select>
          </label>
          <label class="field">
            <span class="field-k">场景 scene</span>
            <input v-model="previewScene" class="field-input" list="temper-scenes" />
            <datalist id="temper-scenes">
              <option v-for="s in SCENE_PRESETS" :key="s" :value="s" />
            </datalist>
          </label>
        </div>
        <button type="button" class="btn btn-ghost btn-sm" :disabled="previewing || !!roleLoadError || !roleOptions.length" @click="runPreview">
          {{ previewing ? '推演中…' : '跑预览' }}
        </button>
        <div v-if="previewResult" class="preview">
          <div class="preview-meta">
            model {{ previewResult.model || '—' }}
            · in {{ previewResult.usage?.input_tokens ?? '—' }}
            · out {{ previewResult.usage?.output_tokens ?? '—' }}
          </div>
          <div class="preview-k">sample</div>
          <pre class="preview-pre is-gold">{{ previewResult.sample }}</pre>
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
  width: min(460px, 100vw);
  height: 100vh;
  z-index: var(--z-modal);
  background:
    linear-gradient(180deg, rgba(255, 255, 255, 0.02) 0%, transparent 8%),
    var(--color-surface-1);
  border-left: 1px solid var(--color-border);
  box-shadow: -24px 0 48px -28px rgba(0, 0, 0, 0.75);
  transform: translateX(104%);
  transition: transform 220ms cubic-bezier(0.22, 1, 0.36, 1);
  display: flex;
  flex-direction: column;
  pointer-events: none;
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
  min-height: 72px;
}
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
.btn-ghost.is-danger:hover:not(:disabled) {
  color: var(--color-blood-hover);
  border-color: rgba(139, 30, 26, 0.45);
}
.btn-primary {
  color: #1a1408;
  border-color: rgba(201, 162, 74, 0.55);
  background: linear-gradient(180deg, rgba(230, 196, 120, 0.95), rgba(201, 162, 74, 0.88));
}
.btn-primary:hover:not(:disabled) { filter: brightness(1.05); }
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
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  line-height: 1.55;
  white-space: pre-wrap;
  word-break: break-word;
}
.preview-pre.is-gold { color: var(--color-gold); }
@media (max-width: 720px) {
  .drawer { width: 100vw; }
  .field-grid { grid-template-columns: 1fr; }
}
</style>
