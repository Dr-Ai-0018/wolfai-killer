<script setup>
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'

const props = defineProps({
  open: { type: Boolean, default: false },
  channel: { type: Object, default: null },
  snapshot: { type: Object, default: null },
  saving: { type: Boolean, default: false },
})

const emit = defineEmits(['close', 'save'])

const search = ref('')
const activeTab = ref('new')
const selected = ref([])
const publishNew = ref(true)
const expandedGroups = ref([])
const searchInput = ref(null)

const configuredIds = computed(() => (
  Array.isArray(props.snapshot?.configured_model_ids)
    ? props.snapshot.configured_model_ids
    : (props.channel?.supported_model_ids || [])
))
const newIds = computed(() => props.snapshot?.new_model_ids || [])
const existingIds = computed(() => {
  const ids = new Set([
    ...(props.snapshot?.existing_model_ids || []),
    ...configuredIds.value,
  ])
  return [...ids]
})
const missingIds = computed(() => props.snapshot?.missing_upstream_model_ids || [])
const tabIds = computed(() => activeTab.value === 'new' ? newIds.value : existingIds.value)
const normalizedSearch = computed(() => search.value.trim().toLowerCase())

function inferGroup(modelId) {
  const value = String(modelId || '').toLowerCase()
  if (/^(gpt-|o1|o3|o4|codex)/.test(value)) return 'OpenAI'
  if (value.startsWith('claude')) return 'Anthropic'
  if (value.startsWith('gemini')) return 'Google'
  if (value.startsWith('grok')) return 'xAI'
  if (/^deep-?seek/.test(value)) return 'DeepSeek'
  return 'Other'
}

const groupedModels = computed(() => {
  const groups = new Map()
  for (const id of tabIds.value) {
    if (normalizedSearch.value && !String(id).toLowerCase().includes(normalizedSearch.value)) continue
    const group = inferGroup(id)
    if (!groups.has(group)) groups.set(group, [])
    groups.get(group).push(id)
  }
  return [...groups.entries()]
    .map(([name, ids]) => ({ name, ids: ids.sort((a, b) => a.localeCompare(b)) }))
    .sort((a, b) => a.name.localeCompare(b.name))
})

watch(
  () => [props.open, props.snapshot],
  () => {
    if (!props.open) return
    search.value = ''
    activeTab.value = newIds.value.length ? 'new' : 'existing'
    selected.value = [...configuredIds.value]
    publishNew.value = true
    expandedGroups.value = [...new Set([
      ...newIds.value.map(inferGroup),
      ...existingIds.value.map(inferGroup),
    ])]
    nextTick(() => searchInput.value?.focus())
  },
  { immediate: true },
)

function handleKeydown(event) {
  if (event.key === 'Escape' && props.open && !props.saving) emit('close')
}

if (typeof window !== 'undefined') window.addEventListener('keydown', handleKeydown)
onBeforeUnmount(() => window.removeEventListener('keydown', handleKeydown))

function isSelected(id) {
  return selected.value.includes(id)
}

function toggleModel(id) {
  selected.value = isSelected(id)
    ? selected.value.filter(item => item !== id)
    : [...selected.value, id]
}

function isGroupExpanded(name) {
  return expandedGroups.value.includes(name)
}

function toggleGroupOpen(name) {
  expandedGroups.value = isGroupExpanded(name)
    ? expandedGroups.value.filter(item => item !== name)
    : [...expandedGroups.value, name]
}

function groupSelectedCount(ids) {
  return ids.filter(isSelected).length
}

function toggleGroupSelection(ids) {
  const allSelected = ids.every(isSelected)
  const next = new Set(selected.value)
  ids.forEach(id => allSelected ? next.delete(id) : next.add(id))
  selected.value = [...next]
}

function submit() {
  if (!props.snapshot?.success || props.saving) return
  emit('save', {
    modelIds: selected.value,
    publishNew: publishNew.value,
  })
}
</script>

<template>
  <Teleport to="body">
    <transition name="model-drawer">
      <div v-if="open" class="md-shell" role="dialog" aria-modal="true" aria-labelledby="model-drawer-title">
        <button class="md-backdrop" type="button" aria-label="关闭" :disabled="saving" @click="emit('close')" />
        <section class="md-drawer">
          <header class="md-head">
            <div>
              <h2 id="model-drawer-title">获取模型</h2>
              <p>
                来源 · <strong>{{ channel?.label || channel?.id }}</strong>
                <span v-if="channel?.base_url"> · {{ channel.base_url }}</span>
              </p>
            </div>
            <button class="md-close" type="button" aria-label="关闭" :disabled="saving" @click="emit('close')">×</button>
          </header>

          <template v-if="snapshot?.success">
            <div class="md-search">
              <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5">
                <circle cx="8.5" cy="8.5" r="5.5" /><path d="m13 13 4 4" />
              </svg>
              <input ref="searchInput" v-model="search" type="search" placeholder="搜索模型…" autocomplete="off" />
            </div>

            <div class="md-tabs" role="tablist">
              <button
                type="button"
                role="tab"
                :aria-selected="activeTab === 'new'"
                :class="{ 'is-active': activeTab === 'new' }"
                @click="activeTab = 'new'"
              >当前渠道未绑定 ({{ newIds.length }})</button>
              <button
                type="button"
                role="tab"
                :aria-selected="activeTab === 'existing'"
                :class="{ 'is-active': activeTab === 'existing' }"
                @click="activeTab = 'existing'"
              >当前渠道已绑定 ({{ existingIds.length }})</button>
            </div>

            <div class="md-body">
              <div v-if="missingIds.length && activeTab === 'existing'" class="md-warning">
                <strong>上游未列出 {{ missingIds.length }} 个已绑定模型</strong>
                <span>默认继续保留；只有手动取消选择后保存才会解绑。</span>
              </div>

              <div v-if="groupedModels.length" class="md-groups">
                <section v-for="group in groupedModels" :key="group.name" class="md-group">
                  <div class="md-group-head">
                    <button type="button" class="md-group-toggle" @click="toggleGroupOpen(group.name)">
                      <span :class="{ 'is-open': isGroupExpanded(group.name) }">⌄</span>
                      {{ group.name }} ({{ group.ids.length }})
                    </button>
                    <button type="button" class="md-group-count" @click="toggleGroupSelection(group.ids)">
                      {{ groupSelectedCount(group.ids) }} / {{ group.ids.length }} 已选
                    </button>
                  </div>
                  <div v-if="isGroupExpanded(group.name)" class="md-models">
                    <label v-for="id in group.ids" :key="id" class="md-model" :class="{ 'is-selected': isSelected(id) }">
                      <input type="checkbox" :checked="isSelected(id)" @change="toggleModel(id)" />
                      <code>{{ id }}</code>
                      <span v-if="missingIds.includes(id)" class="md-flag">上游未列出</span>
                    </label>
                  </div>
                </section>
              </div>
              <div v-else class="md-empty">没有符合条件的模型。</div>
            </div>

            <div class="md-publish">
              <label>
                <input v-model="publishNew" type="checkbox" />
                首次收录的型号同时发布到游戏模型目录
              </label>
              <span>已有目录型号保持原发布状态；发布与渠道支持可分别调整。</span>
            </div>
          </template>

          <div v-else class="md-failure">
            <span class="md-failure-mark">!</span>
            <h3>上游模型获取失败</h3>
            <p>
              {{ snapshot?.category || 'unknown_error' }}
              <template v-if="snapshot?.status_code"> · HTTP {{ snapshot.status_code }}</template>
            </p>
            <small>失败快照已经安全保存，当前正式模型绑定没有发生变化。</small>
          </div>

          <footer class="md-foot">
            <div class="md-selected">
              已选 <strong>{{ selected.length }}</strong> 个模型
            </div>
            <div class="md-actions">
              <button type="button" class="md-btn md-btn-ghost" :disabled="saving" @click="emit('close')">取消</button>
              <button
                type="button"
                class="md-btn md-btn-primary"
                :disabled="!snapshot?.success || saving"
                @click="submit"
              >{{ saving ? '保存中…' : '保存模型' }}</button>
            </div>
          </footer>
        </section>
      </div>
    </transition>
  </Teleport>
</template>

<style scoped>
.md-shell { position: fixed; inset: 0; z-index: var(--z-modal); display: flex; justify-content: flex-end; }
.md-backdrop { position: absolute; inset: 0; border: 0; background: rgba(3, 4, 7, 0.76); backdrop-filter: blur(5px); }
.md-drawer {
  position: relative; z-index: 1; width: min(680px, 92vw); height: 100%;
  display: flex; flex-direction: column; color: var(--color-text);
  background: linear-gradient(180deg, rgba(201, 162, 74, 0.035), transparent 18%), var(--color-bg-deep);
  border-left: var(--border-hair) solid var(--color-border-strong);
  box-shadow: -24px 0 64px rgba(0, 0, 0, 0.45);
}
.md-head { display: flex; gap: var(--space-5); padding: var(--space-6); border-bottom: var(--border-hair) solid var(--color-border); }
.md-head > div { min-width: 0; }
.md-head h2 { margin: 0; font: 500 var(--text-xl)/1.2 var(--font-serif-cjk); letter-spacing: var(--tracking-wider); }
.md-head p { margin: var(--space-2) 0 0; color: var(--color-text-muted); font: var(--text-xs) var(--font-mono); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.md-head strong { color: var(--color-gold); font-weight: 500; }
.md-close { margin-left: auto; align-self: flex-start; border: 0; background: transparent; color: var(--color-text-muted); font-size: 28px; line-height: 1; cursor: pointer; }
.md-close:hover { color: var(--color-gold); }
.md-search { margin: var(--space-5) var(--space-6) var(--space-4); display: flex; align-items: center; gap: var(--space-3); padding: 0 var(--space-4); border: 1px solid var(--color-border); border-radius: var(--radius-2); background: rgba(0, 0, 0, 0.18); }
.md-search:focus-within { border-color: var(--color-gold-dim); box-shadow: 0 0 0 3px rgba(201, 162, 74, 0.08); }
.md-search svg { width: 18px; color: var(--color-text-muted); }
.md-search input { width: 100%; padding: 12px 0; border: 0; outline: 0; background: transparent; color: var(--color-text); font: var(--text-sm) var(--font-serif-cjk); }
.md-tabs { margin: 0 var(--space-6) var(--space-4); display: grid; grid-template-columns: 1fr 1fr; padding: var(--space-1); border-radius: var(--radius-2); background: rgba(255, 255, 255, 0.035); }
.md-tabs button { padding: var(--space-2); border: 0; border-radius: var(--radius-2); background: transparent; color: var(--color-text-muted); font: var(--text-sm) var(--font-serif-cjk); cursor: pointer; }
.md-tabs button.is-active { color: var(--color-bg); background: var(--color-gold); box-shadow: 0 5px 18px rgba(0, 0, 0, 0.28); }
.md-body { flex: 1; min-height: 0; overflow-y: auto; padding: 0 var(--space-6) var(--space-5); }
.md-warning { display: flex; flex-direction: column; gap: var(--space-1); margin-bottom: var(--space-4); padding: var(--space-3) var(--space-4); background: rgba(139, 30, 26, 0.10); box-shadow: inset 0 -2px 0 var(--color-blood-hover); color: var(--color-text-2); font-size: var(--text-xs); }
.md-warning strong { color: var(--color-blood-hover); font-weight: 500; }
.md-group { border-bottom: var(--border-hair) solid var(--color-border); }
.md-group-head { display: flex; align-items: center; gap: var(--space-3); min-height: 54px; }
.md-group-toggle, .md-group-count { border: 0; background: transparent; cursor: pointer; }
.md-group-toggle { display: flex; align-items: center; gap: var(--space-3); color: var(--color-text); font: var(--text-md) var(--font-serif-cjk); }
.md-group-toggle span { display: inline-block; color: var(--color-gold); transform: rotate(-90deg); transition: transform 160ms ease; }
.md-group-toggle span.is-open { transform: rotate(0); }
.md-group-count { margin-left: auto; color: var(--color-text-muted); font: var(--text-xs) var(--font-mono); }
.md-models { display: grid; grid-template-columns: 1fr 1fr; padding: 0 0 var(--space-3) 30px; }
.md-model { display: grid; grid-template-columns: 16px minmax(0, 1fr) auto; align-items: center; gap: var(--space-3); min-height: 40px; padding: 5px var(--space-2); color: var(--color-text-2); cursor: pointer; }
.md-model:hover, .md-model.is-selected { background: rgba(201, 162, 74, 0.05); }
.md-model input, .md-publish input { accent-color: var(--color-gold); }
.md-model code { overflow: hidden; text-overflow: ellipsis; font: var(--text-xs) var(--font-mono); }
.md-flag { color: var(--color-blood-hover); font: 9px var(--font-mono); }
.md-empty { padding: var(--space-10) 0; text-align: center; color: var(--color-text-muted); }
.md-publish { padding: var(--space-4) var(--space-6); border-top: var(--border-hair) solid var(--color-border); background: rgba(255, 255, 255, 0.018); }
.md-publish label { display: flex; align-items: center; gap: var(--space-2); color: var(--color-text-2); font-size: var(--text-sm); }
.md-publish span { display: block; margin: 5px 0 0 22px; color: var(--color-text-dim); font-size: 10px; }
.md-failure { flex: 1; display: flex; flex-direction: column; align-items: center; justify-content: center; padding: var(--space-8); text-align: center; }
.md-failure-mark { display: grid; place-items: center; width: 50px; height: 50px; border: 1px solid var(--color-blood); border-radius: 50%; color: var(--color-blood-hover); font: 28px var(--font-serif-latin); }
.md-failure h3 { margin: var(--space-4) 0 var(--space-2); font: 500 var(--text-lg) var(--font-serif-cjk); }
.md-failure p { margin: 0; color: var(--color-blood-hover); font-family: var(--font-mono); }
.md-failure small { margin-top: var(--space-4); color: var(--color-text-muted); }
.md-foot { display: flex; align-items: center; gap: var(--space-4); padding: var(--space-4) var(--space-6); border-top: var(--border-hair) solid var(--color-border-strong); background: var(--color-surface-1); }
.md-selected { color: var(--color-text-muted); font-size: var(--text-sm); }
.md-selected strong { color: var(--color-gold); font: 500 20px var(--font-serif-latin); }
.md-actions { margin-left: auto; display: flex; gap: var(--space-2); }
.md-btn { min-height: 38px; padding: 0 var(--space-5); border-radius: var(--radius-2); font: var(--text-sm) var(--font-serif-cjk); cursor: pointer; }
.md-btn:disabled { opacity: .45; cursor: not-allowed; }
.md-btn-ghost { border: 1px solid var(--color-border); background: transparent; color: var(--color-text-2); }
.md-btn-primary { border: 1px solid var(--color-gold); background: var(--color-gold); color: var(--color-bg); }
.model-drawer-enter-active, .model-drawer-leave-active { transition: opacity 180ms ease; }
.model-drawer-enter-active .md-drawer, .model-drawer-leave-active .md-drawer { transition: transform 240ms cubic-bezier(.22, 1, .36, 1); }
.model-drawer-enter-from, .model-drawer-leave-to { opacity: 0; }
.model-drawer-enter-from .md-drawer, .model-drawer-leave-to .md-drawer { transform: translateX(36px); }
@media (max-width: 640px) {
  .md-drawer { width: 100vw; }
  .md-head, .md-body, .md-foot { padding-left: var(--space-4); padding-right: var(--space-4); }
  .md-search, .md-tabs { margin-left: var(--space-4); margin-right: var(--space-4); }
  .md-models { grid-template-columns: 1fr; padding-left: 18px; }
  .md-foot { align-items: stretch; }
  .md-selected { display: none; }
  .md-actions { width: 100%; }
  .md-btn { flex: 1; min-height: 44px; }
}
@media (prefers-reduced-motion: reduce) {
  .model-drawer-enter-active, .model-drawer-leave-active,
  .model-drawer-enter-active .md-drawer, .model-drawer-leave-active .md-drawer { transition: none; }
}
</style>
