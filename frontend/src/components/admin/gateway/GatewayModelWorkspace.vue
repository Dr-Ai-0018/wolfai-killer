<script setup>
import { computed, inject, ref, watch } from 'vue'

import { adminApi } from '@/api'
import { getErrorMessage, isUnauthorizedError } from '@/adminRequests'
import { useConfirm } from '@/composables/useConfirm'
import GatewayModelDiscoveryDrawer from './GatewayModelDiscoveryDrawer.vue'

const props = defineProps({
  gateway: { type: Object, required: true },
})

const emit = defineEmits(['updated', 'refresh'])
const bus = inject('adminBus', null)
const toast = (message, type = 'info') => bus?.showToast?.(message, type)
const confirm = useConfirm()

const selectedChannelId = ref('')
const search = ref('')
const manualModel = ref('')
const discoveryOpen = ref(false)
const discoverySnapshot = ref(null)
const discovering = ref(false)
const discoverySaving = ref(false)
const busyModelId = ref(null)
const manualSaving = ref(false)

const channels = computed(() => props.gateway?.channels || props.gateway?.endpoints || [])
const selectedChannel = computed(() => (
  channels.value.find(item => item.id === selectedChannelId.value) || channels.value[0] || null
))
const catalog = computed(() => props.gateway?.model_catalog || { entries: [], published_model_ids: [] })
const registryUpdatedAt = computed(() => catalog.value.updated_at || null)
const catalogEntries = computed(() => (
  (catalog.value.entries || []).filter(item => !item.deleted)
))
const deletedEntries = computed(() => (
  (catalog.value.entries || []).filter(item => item.deleted)
))
const publishedCount = computed(() => catalogEntries.value.filter(item => item.published).length)
const routableCount = computed(() => catalogEntries.value.filter(item => item.routable).length)
const supportedIds = computed(() => (
  props.gateway?.bindings?.[selectedChannelId.value]
  || selectedChannel.value?.supported_model_ids
  || []
))
const selectedSnapshot = computed(() => (
  props.gateway?.discovery_snapshots?.[selectedChannelId.value] || null
))
const normalizedSearch = computed(() => search.value.trim().toLowerCase())
const visibleEntries = computed(() => (
  catalogEntries.value.filter((entry) => {
    if (!normalizedSearch.value) return true
    return [entry.id, entry.label, entry.group]
      .filter(Boolean)
      .some(value => String(value).toLowerCase().includes(normalizedSearch.value))
  })
))

watch(
  channels,
  (rows) => {
    if (!rows.length) {
      selectedChannelId.value = ''
      return
    }
    if (!rows.some(item => item.id === selectedChannelId.value)) {
      selectedChannelId.value = rows[0].id
    }
  },
  { immediate: true },
)

function applyGateway(data) {
  emit('updated', data)
  bus?.refetchConfig?.()
}

async function handleWriteError(error, fallback) {
  if (isUnauthorizedError(error)) {
    bus?.handleUnauthorized?.()
    return
  }
  if (error?.response?.status === 409) {
    // 抽屉仍持有冲突前的勾选，刷新后再次保存会覆盖其他会话的新绑定。
    discoveryOpen.value = false
    discoverySnapshot.value = null
    toast('配置已被其他会话更新 · 正在重新调档', 'error')
    emit('refresh')
    return
  }
  toast(getErrorMessage(error, fallback), 'error')
}

function channelReady(channel) {
  return Boolean(channel?.active && channel?.base_url_configured && channel?.api_key_configured)
}

function channelState(channel) {
  if (!channel?.active) return '停用'
  if (!channel?.base_url_configured) return '缺 URL'
  if (!channel?.api_key_configured) return '缺密钥'
  return '可路由'
}

function isBound(entry, channelId = selectedChannelId.value) {
  return (entry.endpoint_ids || []).includes(channelId)
}

function priorityValue(entry, channelId = selectedChannelId.value) {
  return props.gateway?.priority_overrides?.[entry.id]?.[channelId] ?? ''
}

function modelChannelPayload(entry, changedChannelId, enabled, priorityOverride = undefined) {
  return channels.value.map((channel) => {
    const currentEnabled = isBound(entry, channel.id)
    const nextEnabled = channel.id === changedChannelId ? enabled : currentEnabled
    const currentOverride = priorityValue(entry, channel.id)
    return {
      channel_id: channel.id,
      enabled: nextEnabled,
      priority_override: channel.id === changedChannelId && priorityOverride !== undefined
        ? priorityOverride
        : (currentOverride === '' ? null : Number(currentOverride)),
    }
  })
}

async function discoverModels() {
  if (!selectedChannel.value || discovering.value) return
  discovering.value = true
  try {
    const res = await adminApi.gateway.discoverModels(selectedChannel.value.id, {
      if_updated_at: registryUpdatedAt.value,
    })
    discoverySnapshot.value = res.data
    discoveryOpen.value = true
    const refreshed = await adminApi.gateway.get()
    applyGateway(refreshed.data)
    if (res.data.success) {
      toast(`已从「${selectedChannel.value.label}」获取 ${res.data.total || 0} 个模型`, 'success')
    } else {
      toast(`获取失败 · ${res.data.category || 'unknown_error'}`, 'error')
    }
  } catch (error) {
    await handleWriteError(error, '获取上游模型失败')
  } finally {
    discovering.value = false
  }
}

async function saveDiscovery({ modelIds, publishNew }) {
  if (!selectedChannel.value || !discoverySnapshot.value?.success) return
  discoverySaving.value = true
  try {
    const res = await adminApi.gateway.updateEndpointModels(selectedChannel.value.id, {
      model_ids: modelIds,
      publish_new: publishNew,
      if_updated_at: registryUpdatedAt.value,
    })
    applyGateway(res.data)
    discoveryOpen.value = false
    toast(`「${selectedChannel.value.label}」模型绑定已保存`, 'success')
  } catch (error) {
    await handleWriteError(error, '保存渠道模型失败')
  } finally {
    discoverySaving.value = false
  }
}

async function addManualModel() {
  const modelId = manualModel.value.trim()
  if (!modelId || !selectedChannel.value || manualSaving.value) return
  if (supportedIds.value.includes(modelId)) {
    toast('该模型已绑定当前渠道', 'info')
    return
  }
  manualSaving.value = true
  try {
    const res = await adminApi.gateway.updateEndpointModels(selectedChannel.value.id, {
      model_ids: [...supportedIds.value, modelId],
      publish_new: true,
      if_updated_at: registryUpdatedAt.value,
    })
    applyGateway(res.data)
    manualModel.value = ''
    toast(`已添录并绑定 ${modelId}`, 'success')
  } catch (error) {
    await handleWriteError(error, '手工添录失败')
  } finally {
    manualSaving.value = false
  }
}

async function replaceSelectedChannelModels(modelIds, successMessage) {
  if (!selectedChannel.value || manualSaving.value) return
  manualSaving.value = true
  try {
    const res = await adminApi.gateway.updateEndpointModels(selectedChannel.value.id, {
      model_ids: modelIds,
      publish_new: false,
      if_updated_at: registryUpdatedAt.value,
    })
    applyGateway(res.data)
    toast(successMessage, 'success')
  } catch (error) {
    await handleWriteError(error, '更新渠道模型失败')
  } finally {
    manualSaving.value = false
  }
}

async function bindPublishedModels() {
  const mergedIds = [...new Set([
    ...supportedIds.value,
    ...(props.gateway.model_catalog?.published_model_ids || []),
  ])]
  if (mergedIds.length === supportedIds.value.length) {
    toast('当前渠道已包含全部已发布模型', 'info')
    return
  }
  await replaceSelectedChannelModels(
    mergedIds,
    '已补入全部已发布模型 · 原有绑定保持不变',
  )
}

async function copySupportedModels() {
  if (!supportedIds.value.length) return
  try {
    await navigator.clipboard.writeText(supportedIds.value.join(', '))
    toast('当前渠道模型编号已复制', 'success')
  } catch {
    toast('复制失败 · 请检查浏览器剪贴板权限', 'error')
  }
}

async function clearSelectedChannelModels() {
  if (!selectedChannel.value || !supportedIds.value.length) return
  const ok = await confirm({
    title: '清空渠道模型绑定?',
    body: `「${selectedChannel.value.label || selectedChannel.value.id}」将暂时不再支持任何模型；模型目录本身不会被删除。`,
    confirmText: '清空绑定',
    cancelText: '取消',
    variant: 'danger',
  })
  if (!ok) return
  await replaceSelectedChannelModels([], '当前渠道模型绑定已清空')
}

async function togglePublished(entry) {
  if (busyModelId.value) return
  busyModelId.value = entry.id
  try {
    const res = await adminApi.gateway.updateModelCatalog({
      models: [{ id: entry.id, enabled: !entry.published }],
      if_updated_at: props.gateway.model_catalog?.updated_at,
    })
    applyGateway(res.data)
    toast(!entry.published ? '模型已发布' : '模型已从游戏目录停用', 'success')
  } catch (error) {
    await handleWriteError(error, '更新发布状态失败')
  } finally {
    busyModelId.value = null
  }
}

async function toggleBinding(entry) {
  if (!selectedChannel.value || busyModelId.value) return
  busyModelId.value = entry.id
  const next = !isBound(entry)
  try {
    const res = await adminApi.gateway.updateModelChannels(entry.id, {
      channels: modelChannelPayload(entry, selectedChannel.value.id, next),
      if_updated_at: registryUpdatedAt.value,
    })
    applyGateway(res.data)
    toast(next ? '渠道支持已启用' : '渠道支持已解除', 'success')
  } catch (error) {
    await handleWriteError(error, '更新渠道绑定失败')
  } finally {
    busyModelId.value = null
  }
}

async function savePriority(entry, rawValue, input) {
  if (!selectedChannel.value || !isBound(entry) || busyModelId.value) return
  const trimmed = String(rawValue ?? '').trim()
  const override = trimmed === '' ? null : Number(trimmed)
  if (override !== null && (!Number.isInteger(override) || override < 0)) {
    input.value = priorityValue(entry)
    toast('优先级覆盖必须是非负整数', 'info')
    return
  }
  const current = priorityValue(entry)
  const normalizedCurrent = current === '' ? null : Number(current)
  if (normalizedCurrent === override) return
  busyModelId.value = entry.id
  try {
    const res = await adminApi.gateway.updateModelChannels(entry.id, {
      channels: modelChannelPayload(entry, selectedChannel.value.id, true, override),
      if_updated_at: registryUpdatedAt.value,
    })
    applyGateway(res.data)
    toast('模型渠道优先级已更新', 'success')
  } catch (error) {
    await handleWriteError(error, '更新优先级失败')
    input.value = priorityValue(entry)
  } finally {
    busyModelId.value = null
  }
}

async function deleteModel(entry) {
  if (busyModelId.value) return
  const ok = await confirm({
    title: '移除模型?',
    body: `「${entry.id}」将停止发布，并从所有渠道解绑。之后可在「已移除模型」中恢复为未发布。`,
    confirmText: '移除',
    cancelText: '取消',
    variant: 'danger',
  })
  if (!ok) return
  busyModelId.value = entry.id
  try {
    const res = await adminApi.gateway.deleteModel(
      entry.id,
      props.gateway.model_catalog?.updated_at,
    )
    applyGateway(res.data)
    toast('模型已移出目录', 'success')
  } catch (error) {
    await handleWriteError(error, '移除模型失败')
  } finally {
    busyModelId.value = null
  }
}

async function restoreModel(entry) {
  if (busyModelId.value) return
  busyModelId.value = entry.id
  try {
    const res = await adminApi.gateway.updateModelCatalog({
      models: [{ id: entry.id, deleted: false, enabled: false }],
      if_updated_at: props.gateway.model_catalog?.updated_at,
    })
    applyGateway(res.data)
    toast('模型已恢复为未发布；请按需重新绑定渠道', 'success')
  } catch (error) {
    await handleWriteError(error, '恢复模型失败')
  } finally {
    busyModelId.value = null
  }
}
</script>

<template>
  <section class="mw-panel">
    <header class="mw-head">
      <div>
        <div class="mw-eyebrow">MODEL × CHANNEL</div>
        <h2>模型目录与渠道路由</h2>
        <p>发布决定开局是否可选；支持决定渠道是否接收该模型；可路由要求至少一条活动渠道同时满足。</p>
      </div>
      <div class="mw-counts">
        <span><b>{{ publishedCount }}</b> 已发布</span>
        <span><b>{{ routableCount }}</b> 可路由</span>
        <span><b>{{ channels.length }}</b> 条渠道</span>
      </div>
    </header>

    <div class="mw-workspace">
      <aside class="mw-channels" aria-label="渠道列表">
        <div class="mw-side-label">渠道名册</div>
        <button
          v-for="(channel, channelIndex) in channels"
          :key="channel.id"
          type="button"
          class="mw-channel"
          :class="{ 'is-active': channel.id === selectedChannelId }"
          :aria-pressed="channel.id === selectedChannelId"
          @click="selectedChannelId = channel.id"
        >
          <span class="mw-channel-index">{{ String(channelIndex + 1).padStart(2, '0') }}</span>
          <span class="mw-channel-main">
            <strong>{{ channel.label || channel.id }}</strong>
            <small>{{ channel.kind === 'primary' ? '主渠道' : '备用渠道' }} · {{ channel.model_count || 0 }} 模型</small>
          </span>
          <span class="mw-channel-state" :class="{ 'is-ready': channelReady(channel) }">{{ channelState(channel) }}</span>
        </button>
      </aside>

      <div v-if="selectedChannel" class="mw-main">
        <div class="mw-channel-head">
          <div>
            <span class="mw-channel-kind">{{ selectedChannel.kind === 'primary' ? 'PRIMARY' : 'FALLBACK' }}</span>
            <h3>{{ selectedChannel.label || selectedChannel.id }}</h3>
            <p :title="selectedChannel.base_url">{{ selectedChannel.base_url || '未配置接口地址' }}</p>
          </div>
          <div class="mw-sync">
            <span>最近发现</span>
            <strong>{{ selectedSnapshot?.fetched_at ? new Date(selectedSnapshot.fetched_at).toLocaleString() : '尚未获取' }}</strong>
            <small v-if="selectedSnapshot">{{ selectedSnapshot.success ? `${selectedSnapshot.total} 个 · 成功` : `失败 · ${selectedSnapshot.category}` }}</small>
          </div>
        </div>

        <div class="mw-supported">
          <div class="mw-supported-head">
            <span>当前渠道支持</span>
            <b>{{ supportedIds.length }}</b>
            <div class="mw-quick">
              <button type="button" :disabled="manualSaving" @click="bindPublishedModels">填入已发布</button>
              <button type="button" :disabled="!supportedIds.length" @click="copySupportedModels">全部复制</button>
              <button type="button" class="is-danger" :disabled="!supportedIds.length || manualSaving" @click="clearSelectedChannelModels">清空绑定</button>
            </div>
          </div>
          <div v-if="supportedIds.length" class="mw-chip-line">
            <code v-for="id in supportedIds" :key="id">{{ id }}</code>
          </div>
          <div v-else class="mw-supported-empty">尚未绑定模型；该渠道不会参与任何模型请求。</div>
        </div>

        <div class="mw-actions">
          <div class="mw-manual">
            <input
              v-model="manualModel"
              type="text"
              placeholder="手工添录模型编号"
              autocomplete="off"
              @keyup.enter="addManualModel"
            />
            <button type="button" :disabled="!manualModel.trim() || manualSaving" @click="addManualModel">
              {{ manualSaving ? '添录中…' : '添录并绑定' }}
            </button>
          </div>
          <button type="button" class="mw-discover" :disabled="discovering" @click="discoverModels">
            {{ discovering ? '正在获取上游目录…' : '从上游获取' }}
          </button>
        </div>

        <div class="mw-list-tools">
          <label>
            <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5">
              <circle cx="8.5" cy="8.5" r="5.5" /><path d="m13 13 4 4" />
            </svg>
            <input v-model="search" type="search" placeholder="筛选目录模型…" />
          </label>
          <div class="mw-legend">
            <span><i class="is-published"></i>已发布</span>
            <span><i class="is-supported"></i>本渠道支持</span>
            <span><i class="is-routable"></i>可路由</span>
          </div>
        </div>

        <div class="mw-model-list">
          <div class="mw-model-head">
            <span>模型</span><span>发布</span><span>渠道支持</span><span>优先级覆盖</span><span>路由</span><span></span>
          </div>
          <div v-for="entry in visibleEntries" :key="entry.id" class="mw-model-row">
            <div class="mw-model-name">
              <code>{{ entry.id }}</code>
              <span>{{ entry.group || 'Other' }}<template v-if="entry.label && entry.label !== entry.id"> · {{ entry.label }}</template></span>
            </div>
            <button
              type="button"
              class="mw-state-button"
              :class="{ 'is-on': entry.published }"
              :aria-pressed="entry.published"
              :disabled="busyModelId === entry.id"
              @click="togglePublished(entry)"
            >{{ entry.published ? '已发布' : '未发布' }}</button>
            <button
              type="button"
              class="mw-state-button"
              :class="{ 'is-on': isBound(entry) }"
              :aria-pressed="isBound(entry)"
              :disabled="busyModelId === entry.id"
              @click="toggleBinding(entry)"
            >{{ isBound(entry) ? '支持' : '不支持' }}</button>
            <label class="mw-priority">
              <input
                type="number"
                step="1"
                min="0"
                :value="priorityValue(entry)"
                :disabled="!isBound(entry) || busyModelId === entry.id"
                placeholder="沿用渠道"
                @change="savePriority(entry, $event.target.value, $event.target)"
              />
            </label>
            <span class="mw-route" :class="{ 'is-ok': entry.routable }">
              <i></i>{{ entry.routable ? `${entry.active_endpoint_ids?.length || 0} 路` : '不可路由' }}
            </span>
            <button
              type="button"
              class="mw-delete"
              title="移除模型"
              :disabled="busyModelId === entry.id"
              @click="deleteModel(entry)"
            >×</button>
          </div>
          <div v-if="!visibleEntries.length" class="mw-empty">没有符合条件的目录模型。</div>
        </div>
        <details v-if="deletedEntries.length" class="mw-archive">
          <summary>已移除模型 <b>{{ deletedEntries.length }}</b></summary>
          <p>恢复后保持未发布；渠道绑定和优先级需重新设置。</p>
          <div v-for="entry in deletedEntries" :key="entry.id" class="mw-archive-row">
            <code>{{ entry.id }}</code>
            <button type="button" :disabled="Boolean(busyModelId)" @click="restoreModel(entry)">
              {{ busyModelId === entry.id ? '恢复中…' : '恢复到目录' }}
            </button>
          </div>
        </details>
      </div>
      <div v-else class="mw-no-channels">
        <span>✦</span>
        <strong>暂无可管理渠道</strong>
        <p>先在上方保存主接口或新增备用渠道，再维护模型绑定。</p>
      </div>
    </div>

    <GatewayModelDiscoveryDrawer
      :open="discoveryOpen"
      :channel="selectedChannel"
      :snapshot="discoverySnapshot"
      :saving="discoverySaving"
      @close="discoveryOpen = false"
      @save="saveDiscovery"
    />
  </section>
</template>

<style scoped>
.mw-panel {
  container-type: inline-size; overflow: hidden; border-radius: var(--radius-2);
  background: linear-gradient(180deg, rgba(201, 162, 74, 0.025), transparent 16%), var(--color-surface-1);
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.03), 0 12px 32px -18px rgba(0, 0, 0, 0.55);
}
.mw-head { display: flex; align-items: flex-end; gap: var(--space-6); padding: var(--space-5); border-bottom: var(--border-hair) solid var(--color-border); }
.mw-head > div:first-child { min-width: 0; }
.mw-eyebrow { color: var(--color-gold); font: 10px var(--font-mono); letter-spacing: var(--tracking-mono-xl); }
.mw-head h2 { margin: 5px 0; color: var(--color-text); font: 500 var(--text-lg) var(--font-serif-cjk); letter-spacing: var(--tracking-wider); }
.mw-head p { margin: 0; max-width: 720px; color: var(--color-text-muted); font: var(--text-xs)/1.7 var(--font-serif-cjk); }
.mw-counts { margin-left: auto; display: flex; gap: var(--space-5); flex-shrink: 0; }
.mw-counts span { display: flex; flex-direction: column; align-items: flex-end; color: var(--color-text-muted); font: 10px var(--font-mono); }
.mw-counts b { color: var(--color-text); font: 500 22px var(--font-serif-latin); }
.mw-workspace { display: grid; grid-template-columns: 250px minmax(0, 1fr); min-height: 580px; }
.mw-channels { padding: var(--space-4) 0; border-right: var(--border-hair) solid var(--color-border); background: rgba(0, 0, 0, 0.12); }
.mw-side-label { padding: 0 var(--space-4) var(--space-3); color: var(--color-text-dim); font: 10px var(--font-mono); letter-spacing: var(--tracking-mono-xl); }
.mw-channel { width: 100%; display: grid; grid-template-columns: 30px minmax(0, 1fr) auto; align-items: center; gap: var(--space-2); padding: var(--space-3) var(--space-4); border: 0; background: transparent; color: var(--color-text-2); text-align: left; cursor: pointer; transition: background var(--duration-fast) var(--ease-out), box-shadow var(--duration-fast) var(--ease-out); }
.mw-channel:hover { background: rgba(201, 162, 74, 0.04); }
.mw-channel.is-active { background: linear-gradient(180deg, rgba(201, 162, 74, 0.08), rgba(201, 162, 74, 0.025)); box-shadow: var(--mat-edge-gold-hover); }
.mw-channel-index { color: var(--color-gold-dim); font: 10px var(--font-mono); }
.mw-channel-main { min-width: 0; display: flex; flex-direction: column; gap: 3px; }
.mw-channel-main strong { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: var(--color-text); font: 500 var(--text-sm) var(--font-serif-cjk); }
.mw-channel-main small { color: var(--color-text-muted); font: 9px var(--font-mono); }
.mw-channel-state { color: var(--color-blood-hover); font: 9px var(--font-mono); }
.mw-channel-state.is-ready { color: var(--color-gold); }
.mw-main { min-width: 0; padding: var(--space-5); }
.mw-channel-head { display: flex; gap: var(--space-5); padding-bottom: var(--space-4); border-bottom: var(--border-hair) solid var(--color-border); }
.mw-channel-kind { color: var(--color-gold); font: 9px var(--font-mono); letter-spacing: var(--tracking-mono-xl); }
.mw-channel-head h3 { margin: 5px 0 4px; color: var(--color-text); font: 500 var(--text-lg) var(--font-serif-cjk); }
.mw-channel-head p { max-width: 620px; margin: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: var(--color-text-muted); font: 10px var(--font-mono); }
.mw-sync { margin-left: auto; display: flex; flex-direction: column; align-items: flex-end; gap: 3px; color: var(--color-text-dim); font: 9px var(--font-mono); }
.mw-sync strong { color: var(--color-text-2); font-weight: 400; }
.mw-sync small { color: var(--color-gold); }
.mw-supported { margin-top: var(--space-4); padding: var(--space-4); background: rgba(0, 0, 0, 0.16); box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.025); }
.mw-supported-head { display: flex; align-items: center; gap: var(--space-2); margin-bottom: var(--space-3); color: var(--color-text-muted); font: 10px var(--font-mono); letter-spacing: var(--tracking-mono-md); }
.mw-supported-head b { color: var(--color-gold); font: 500 18px var(--font-serif-latin); }
.mw-quick { margin-left: auto; display: flex; gap: var(--space-2); }
.mw-quick button { padding: 4px 8px; border: 0; background: transparent; color: var(--color-text-muted); font: 9px var(--font-serif-cjk); cursor: pointer; }
.mw-quick button:hover { color: var(--color-gold); }
.mw-quick button.is-danger:hover { color: var(--color-blood-hover); }
.mw-quick button:disabled { opacity: .35; cursor: not-allowed; }
.mw-chip-line { display: flex; flex-wrap: wrap; gap: 6px; max-height: 92px; overflow-y: auto; }
.mw-chip-line code { padding: 4px 8px; color: var(--color-text-2); background: rgba(201, 162, 74, 0.06); box-shadow: inset 0 0 0 1px rgba(201, 162, 74, 0.12); font: 10px var(--font-mono); }
.mw-supported-empty { color: var(--color-text-dim); font-size: var(--text-xs); }
.mw-actions { display: flex; gap: var(--space-3); margin-top: var(--space-4); }
.mw-manual { flex: 1; display: flex; }
.mw-manual input, .mw-list-tools input, .mw-priority input { border: 1px solid var(--color-border); outline: 0; background: rgba(0, 0, 0, 0.18); color: var(--color-text); font-family: var(--font-mono); }
.mw-manual input { flex: 1; min-width: 0; padding: var(--space-3); border-radius: var(--radius-2) 0 0 var(--radius-2); }
.mw-manual button, .mw-discover { padding: 0 var(--space-4); border: 1px solid var(--color-border); color: var(--color-text-2); background: rgba(255, 255, 255, 0.02); font: var(--text-xs) var(--font-serif-cjk); cursor: pointer; }
.mw-manual button { border-left: 0; border-radius: 0 var(--radius-2) var(--radius-2) 0; }
.mw-discover { border-color: var(--color-gold-dim); border-radius: var(--radius-2); color: var(--color-bg); background: var(--color-gold); }
.mw-actions button:disabled { opacity: .45; cursor: not-allowed; }
.mw-list-tools { display: flex; align-items: center; gap: var(--space-4); margin-top: var(--space-5); padding-bottom: var(--space-3); }
.mw-list-tools label { flex: 1; display: flex; align-items: center; gap: var(--space-2); }
.mw-list-tools svg { width: 16px; color: var(--color-text-muted); }
.mw-list-tools input { width: 100%; padding: var(--space-2) var(--space-3); border-radius: var(--radius-2); }
.mw-legend { display: flex; gap: var(--space-3); color: var(--color-text-dim); font: 9px var(--font-mono); }
.mw-legend span { display: inline-flex; align-items: center; gap: 5px; }
.mw-legend i { width: 6px; height: 6px; border-radius: 50%; }
.mw-legend .is-published { background: var(--color-text-2); }
.mw-legend .is-supported { background: var(--color-gold); }
.mw-legend .is-routable { background: var(--color-gold); box-shadow: 0 0 7px var(--color-gold); }
.mw-model-list { border-top: var(--border-hair) solid var(--color-border); }
.mw-model-head, .mw-model-row { display: grid; grid-template-columns: minmax(170px, 1.5fr) 84px 94px 120px 90px 28px; align-items: center; gap: var(--space-3); }
.mw-model-head { min-height: 38px; color: var(--color-text-dim); font: 9px var(--font-mono); letter-spacing: var(--tracking-mono-md); }
.mw-model-row { position: relative; min-height: 58px; border-top: 1px dashed rgba(201, 162, 74, 0.07); }
.mw-model-row:hover { background: linear-gradient(90deg, rgba(201, 162, 74, 0.025), transparent); }
.mw-model-name { min-width: 0; display: flex; flex-direction: column; gap: 3px; }
.mw-model-name code { overflow: hidden; text-overflow: ellipsis; color: var(--color-text); font: var(--text-xs) var(--font-mono); }
.mw-model-name span { color: var(--color-text-dim); font: 9px var(--font-mono); }
.mw-state-button { justify-self: start; min-width: 68px; padding: var(--space-1) var(--space-2); border: 1px solid var(--color-border); border-radius: var(--radius-2); background: transparent; color: var(--color-text-muted); font: 9px var(--font-mono); cursor: pointer; }
.mw-state-button.is-on { border-color: rgba(201, 162, 74, 0.28); color: var(--color-gold); background: rgba(201, 162, 74, 0.07); }
.mw-state-button:disabled { opacity: .4; }
.mw-priority input { width: 100%; padding: var(--space-2); border-radius: var(--radius-2); font-size: 10px; }
.mw-priority input:disabled { opacity: .35; }
.mw-route { display: inline-flex; align-items: center; gap: 6px; color: var(--color-blood-hover); font: 9px var(--font-mono); }
.mw-route i { width: 6px; height: 6px; border-radius: 50%; background: currentColor; }
.mw-route.is-ok { color: var(--color-gold); }
.mw-route.is-ok i { box-shadow: 0 0 7px currentColor; }
.mw-delete { border: 0; background: transparent; color: var(--color-text-dim); font-size: 20px; cursor: pointer; }
.mw-delete:hover { color: var(--color-blood-hover); }
.mw-empty { padding: var(--space-8); text-align: center; color: var(--color-text-muted); }
.mw-archive { margin-top: var(--space-5); border-top: var(--border-hair) solid var(--color-border); color: var(--color-text-muted); }
.mw-archive summary { padding: var(--space-3) 0; color: var(--color-text-2); font: var(--text-xs) var(--font-serif-cjk); cursor: pointer; }
.mw-archive summary b { margin-left: var(--space-2); color: var(--color-gold); font: 11px var(--font-mono); }
.mw-archive p { margin: 0 0 var(--space-2); font: var(--text-xs)/1.6 var(--font-serif-cjk); }
.mw-archive-row { display: flex; align-items: center; justify-content: space-between; gap: var(--space-3); min-height: 40px; border-top: 1px dashed rgba(201, 162, 74, 0.07); }
.mw-archive-row code { min-width: 0; overflow: hidden; text-overflow: ellipsis; color: var(--color-text-2); font: var(--text-xs) var(--font-mono); }
.mw-archive-row button { flex-shrink: 0; padding: var(--space-2) var(--space-3); border: 1px solid var(--color-border); border-radius: var(--radius-2); background: transparent; color: var(--color-gold); font: var(--text-xs) var(--font-serif-cjk); cursor: pointer; }
.mw-archive-row button:disabled { opacity: .4; cursor: not-allowed; }
.mw-no-channels { min-height: 360px; display: grid; place-content: center; justify-items: center; gap: var(--space-2); padding: var(--space-8); text-align: center; color: var(--color-text-muted); }
.mw-no-channels span { color: var(--color-gold); font-size: var(--text-lg); }
.mw-no-channels strong { color: var(--color-text); font: 500 var(--text-md) var(--font-serif-cjk); }
.mw-no-channels p { margin: 0; max-width: 360px; font-size: var(--text-xs); }
@container (max-width: 920px) {
  .mw-head { align-items: flex-start; }
  .mw-counts { gap: var(--space-3); }
  .mw-workspace { display: block; min-height: 0; }
  .mw-channels { display: flex; overflow-x: auto; padding: var(--space-2); border-right: 0; border-bottom: var(--border-hair) solid var(--color-border); }
  .mw-side-label { display: none; }
  .mw-channel { flex: 0 0 210px; }
  .mw-main { padding: var(--space-4); }
  .mw-channel-head { align-items: flex-start; }
  .mw-sync { display: none; }
}
@container (max-width: 720px) {
  .mw-head { flex-direction: column; }
  .mw-counts { width: 100%; margin-left: 0; justify-content: space-between; }
  .mw-counts span { align-items: flex-start; }
  .mw-model-head { display: none; }
  .mw-supported-head { align-items: flex-start; flex-wrap: wrap; }
  .mw-quick { width: 100%; margin-left: 0; overflow-x: auto; }
  .mw-quick button { white-space: nowrap; }
  .mw-actions { flex-direction: column; }
  .mw-discover { min-height: 42px; }
  .mw-list-tools { align-items: stretch; flex-direction: column; }
  .mw-legend { flex-wrap: wrap; }
  .mw-model-row { grid-template-columns: 1fr 1fr; gap: var(--space-2); padding: var(--space-3) 0; }
  .mw-model-name { grid-column: 1 / -1; }
  .mw-state-button { width: 100%; }
  .mw-priority { grid-column: 1 / 2; }
  .mw-route { justify-self: start; }
  .mw-delete { position: absolute; right: var(--space-4); margin-top: -44px; }
}
@media (prefers-reduced-motion: reduce) {
  .mw-channel, .mw-model-row { transition: none; }
}
</style>
