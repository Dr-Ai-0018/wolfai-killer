<script setup>
/**
 * 性格司 · P1-F3 产品化工作台
 * 列表/搜索筛选 · 详情编辑 · 创建 · 软删除 · 角色×场景发言预览
 * 乐观锁 if_updated_at · 409 刷新提示
 * 边界：不碰 api/index.js · AdminGateway · gateway/ · GamePlay
 */
import { ref, computed, onMounted, inject } from 'vue'
import { adminApi } from '@/api'
import { getErrorMessage, isUnauthorizedError } from '@/adminRequests'
import TemperEditorDrawer from '@/components/admin/tempers/TemperEditorDrawer.vue'

const bus = inject('adminBus', null)
const toast = (msg, type = 'info') => bus?.showToast?.(msg, type)

const tempers = ref([])
const roles = ref([])
const rolesError = ref(null)
const loading = ref(true)
const refreshing = ref(false)
const err = ref(null)
const showRaw = ref(false)

const q = ref('')
const filterActive = ref('all') // all | on | off

const drawerOpen = ref(false)
const drawerMode = ref('edit')
const selectedCode = ref('')

async function load({ silent = false } = {}) {
  if (silent) refreshing.value = true
  else loading.value = true
  err.value = null
  try {
    const tRes = await adminApi.tempers.list()
    tempers.value = Array.isArray(tRes.data) ? tRes.data : []
    try {
      const rRes = await adminApi.roles.list()
      const rawRoles = Array.isArray(rRes.data) ? rRes.data : []
      roles.value = rawRoles
        .map((r) => ({
          code: r.code || r.id || '',
          name: r.name || r.code || '',
          camp: r.camp || '',
        }))
        .filter((r) => r.code)
        .sort((a, b) => String(a.name).localeCompare(String(b.name), 'zh'))
      rolesError.value = null
    } catch (roleError) {
      if (isUnauthorizedError(roleError)) bus?.handleUnauthorized?.()
      roles.value = []
      rolesError.value = getErrorMessage(roleError, '角色目录读取失败')
      toast(`角色目录读取失败 · ${rolesError.value}`, 'error')
    }
  } catch (e) {
    if (isUnauthorizedError(e)) bus?.handleUnauthorized?.()
    err.value = getErrorMessage(e, '性格司 · 调档失败')
    if (silent) toast(err.value, 'error')
  } finally {
    loading.value = false
    refreshing.value = false
  }
}

onMounted(load)

const filtered = computed(() => {
  const needle = q.value.trim().toLowerCase()
  return tempers.value.filter((t) => {
    if (filterActive.value === 'on' && t.active === false) return false
    if (filterActive.value === 'off' && t.active !== false) return false
    if (!needle) return true
    const traits = Array.isArray(t.traits) ? t.traits.join(' ') : ''
    const hay = `${t.code} ${t.name} ${t.description} ${t.speech_style} ${traits}`.toLowerCase()
    return hay.includes(needle)
  })
})

const kpi = computed(() => {
  const all = tempers.value
  const active = all.filter((t) => t.active !== false).length
  const inactive = all.length - active
  const weights = all.filter((t) => t.active !== false).map((t) => Number(t.weight) || 0)
  const weightSum = weights.reduce((s, n) => s + n, 0)
  return {
    total: all.length,
    active,
    inactive,
    weightSum,
    shown: filtered.value.length,
  }
})

function formatUpdatedAt(iso) {
  if (!iso) return '—'
  try {
    const d = new Date(iso)
    if (Number.isNaN(d.getTime())) return iso
    const M = String(d.getMonth() + 1).padStart(2, '0')
    const D = String(d.getDate()).padStart(2, '0')
    const h = String(d.getHours()).padStart(2, '0')
    const m = String(d.getMinutes()).padStart(2, '0')
    return `${M}-${D} ${h}:${m}`
  } catch {
    return iso
  }
}

function traitsPreview(t) {
  const list = Array.isArray(t.traits) ? t.traits : []
  if (!list.length) return '—'
  return list.slice(0, 3).join(' · ') + (list.length > 3 ? ` +${list.length - 3}` : '')
}

function openEdit(code) {
  drawerMode.value = 'edit'
  selectedCode.value = code
  drawerOpen.value = true
}

function openCreate() {
  drawerMode.value = 'create'
  selectedCode.value = ''
  drawerOpen.value = true
}

function closeDrawer() {
  drawerOpen.value = false
}

async function onSaved(data) {
  toast(drawerMode.value === 'create' ? '性格已创建' : '性格已保存', 'success')
  await load({ silent: true })
  if (data?.code) {
    drawerMode.value = 'edit'
    selectedCode.value = data.code
    drawerOpen.value = true
  }
}

async function onDeleted() {
  toast('性格已停用，可随时重新启用', 'success')
  await load({ silent: true })
}

function onConflict(msg) {
  toast(msg || '性格已被更新，请刷新后重试', 'error')
}

function onUnauthorized() {
  bus?.handleUnauthorized?.()
}
</script>

<template>
  <div class="tmp" :class="{ 'has-drawer': drawerOpen }" v-if="tempers.length || (!loading && !err)">
    <header class="ph">
      <div class="ph-left">
        <h1 class="ph-title">性格司</h1>
        <p class="ph-sub">人格库 · 特质与说话风格 · 角色场景发言预览</p>
      </div>
      <div class="ph-right">
        <button class="btn btn-ghost btn-sm" :disabled="refreshing" @click="load({ silent: true })">
          {{ refreshing ? '调档中…' : '刷新' }}
        </button>
        <button class="btn btn-primary btn-sm" @click="openCreate">新建性格</button>
      </div>
    </header>

    <div v-if="rolesError" class="panel" role="alert">
      角色目录读取失败 · {{ rolesError }}
      <button class="btn btn-ghost btn-sm" :disabled="refreshing" @click="load({ silent: true })">重试</button>
    </div>

    <div class="kpi-row">
      <div class="kpi">
        <div class="kpi-label">在册</div>
        <div class="kpi-value"><span class="kpi-num">{{ kpi.total }}</span><span class="kpi-unit">种</span></div>
        <div class="kpi-hint">筛选后 {{ kpi.shown }}</div>
      </div>
      <div class="kpi">
        <div class="kpi-label">在役</div>
        <div class="kpi-value"><span class="kpi-num">{{ kpi.active }}</span><span class="kpi-unit">开</span></div>
        <div class="kpi-hint">停用 {{ kpi.inactive }}</div>
      </div>
      <div class="kpi">
        <div class="kpi-label">权重合计</div>
        <div class="kpi-value"><span class="kpi-num">{{ kpi.weightSum }}</span></div>
        <div class="kpi-hint">仅统计在役</div>
      </div>
      <div class="kpi">
        <div class="kpi-label">角色册</div>
        <div class="kpi-value"><span class="kpi-num">{{ roles.length }}</span></div>
        <div class="kpi-hint">供预览沙盒选用</div>
      </div>
    </div>

    <section class="panel">
      <div class="panel-head">
        <h2 class="panel-title">性格册</h2>
        <span class="panel-hint"><code>GET</code> <code>/api/admin/tempers</code></span>
      </div>
      <div class="panel-body filters">
        <input
          v-model="q"
          class="f-input"
          type="search"
          placeholder="搜索 code / 名称 / 特质 / 风格…"
          spellcheck="false"
        />
        <select v-model="filterActive" class="f-input f-select">
          <option value="all">全部状态</option>
          <option value="on">仅在役</option>
          <option value="off">仅停用</option>
        </select>
      </div>

      <div class="tbl-wrap">
        <table class="tbl" v-if="filtered.length">
          <thead>
            <tr>
              <th>code</th>
              <th>名称</th>
              <th>特质</th>
              <th>权重</th>
              <th>状态</th>
              <th>更新</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="t in filtered"
              :key="t.code"
              :class="{ 'is-selected': selectedCode === t.code && drawerOpen }"
              @click="openEdit(t.code)"
            >
              <td class="td-code">{{ t.code }}</td>
              <td>
                <div class="td-name">{{ t.name }}</div>
                <div class="td-desc">{{ t.description || '—' }}</div>
              </td>
              <td class="td-traits">{{ traitsPreview(t) }}</td>
              <td class="td-w">{{ t.weight ?? '—' }}</td>
              <td>
                <span class="st" :class="t.active === false ? 'st-off' : 'st-ok'">
                  <i class="dot" />{{ t.active === false ? '停用' : '在役' }}
                </span>
              </td>
              <td class="td-time">{{ formatUpdatedAt(t.updated_at) }}</td>
              <td class="td-act">
                <button type="button" class="btn btn-ghost btn-sm" @click.stop="openEdit(t.code)">详札</button>
              </td>
            </tr>
          </tbody>
        </table>
        <div v-else class="empty">
          <div class="empty-title">无匹配性格</div>
          <div class="empty-hint">调整筛选或新建一条人格。</div>
        </div>
      </div>
    </section>

    <section class="panel panel-raw">
      <div class="panel-head">
        <h2 class="panel-title">原札</h2>
        <span class="panel-hint">tempers list JSON</span>
        <div class="panel-actions">
          <button class="btn btn-ghost btn-sm" @click="showRaw = !showRaw">{{ showRaw ? '合' : '展' }}</button>
        </div>
      </div>
      <pre v-if="showRaw" class="raw-json">{{ JSON.stringify(tempers, null, 2) }}</pre>
    </section>

    <div v-if="drawerOpen" class="veil" @click="closeDrawer" />
    <TemperEditorDrawer
      :open="drawerOpen"
      :mode="drawerMode"
      :code="selectedCode"
      :role-options="roles"
      :role-load-error="rolesError || ''"
      @close="closeDrawer"
      @saved="onSaved"
      @deleted="onDeleted"
      @conflict="onConflict"
      @unauthorized="onUnauthorized"
    />
  </div>

  <div v-else-if="loading" class="tmp-splash">
    <div class="splash-glyph" aria-hidden="true">✦</div>
    <div class="splash-title">调 档 中</div>
    <div class="splash-hint">性格司 · 拾取人格库</div>
  </div>
  <div v-else-if="err" class="tmp-splash tmp-splash-err">
    <div class="splash-glyph" aria-hidden="true">!</div>
    <div class="splash-title">调档失败</div>
    <div class="splash-hint">{{ err }}</div>
    <button class="btn btn-ghost btn-sm splash-retry" @click="load()">重试</button>
  </div>
</template>

<style scoped>
.tmp {
  display: flex;
  flex-direction: column;
  gap: var(--space-6);
  min-width: 0;
}

@keyframes fadeInUp {
  from { opacity: 0; transform: translateY(8px); }
  to { opacity: 1; transform: translateY(0); }
}
.tmp > .ph,
.tmp > .kpi-row,
.tmp > .panel { animation: fadeInUp 480ms cubic-bezier(0.22, 1, 0.36, 1) both; }
.tmp > *:nth-child(1) { animation-delay: 0ms; }
.tmp > *:nth-child(2) { animation-delay: 50ms; }
.tmp > *:nth-child(3) { animation-delay: 100ms; }

.ph { display: flex; align-items: flex-end; gap: var(--space-4); flex-wrap: wrap; }
.ph-left { flex: 1; min-width: 0; }
.ph-title {
  margin: 0 0 var(--space-1);
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: var(--text-xl);
  letter-spacing: var(--tracking-wider);
  color: var(--color-text);
}
.ph-sub {
  margin: 0;
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  color: var(--color-text-muted);
  letter-spacing: var(--tracking-wide);
}
.ph-right { display: inline-flex; gap: var(--space-2); }

.kpi-row {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
  gap: var(--space-4);
}
.kpi {
  padding: var(--space-4) var(--space-5);
  background:
    linear-gradient(180deg, rgba(255, 255, 255, 0.015) 0%, transparent 40%),
    var(--color-surface-1);
  border-radius: 8px;
  box-shadow:
    inset 0 1px 0 rgba(255, 255, 255, 0.03),
    0 10px 30px -18px rgba(0, 0, 0, 0.6);
}
.kpi-label {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-xl);
  color: var(--color-text-muted);
  text-transform: uppercase;
}
.kpi-value {
  display: flex;
  align-items: baseline;
  gap: 6px;
  margin-top: 6px;
}
.kpi-num {
  font-family: var(--font-serif-latin);
  font-size: 26px;
  font-weight: 500;
  color: var(--color-text);
  line-height: 1;
}
.kpi-unit {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-xs);
  color: var(--color-text-muted);
}
.kpi-hint {
  margin-top: 6px;
  font-family: var(--font-mono);
  font-size: 10px;
  color: var(--color-text-muted);
}

.panel {
  position: relative;
  background:
    linear-gradient(180deg, rgba(255, 255, 255, 0.012) 0%, transparent 6%),
    var(--color-surface-1);
  border-radius: 8px;
  overflow: hidden;
  box-shadow:
    inset 0 1px 0 rgba(255, 255, 255, 0.03),
    0 12px 32px -18px rgba(0, 0, 0, 0.55);
}
.panel-head {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  padding: var(--space-4) var(--space-5);
  flex-wrap: wrap;
  border-bottom: 1px solid rgba(201, 162, 74, 0.1);
}
.panel-title {
  margin: 0;
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: var(--text-md);
  letter-spacing: var(--tracking-wider);
  color: var(--color-text);
  padding-left: 14px;
  position: relative;
}
.panel-title::before {
  content: '✦';
  position: absolute;
  left: 0;
  top: 50%;
  transform: translateY(-50%);
  color: var(--color-gold);
  font-size: 10px;
}
.panel-hint {
  font-family: var(--font-mono);
  font-size: 10px;
  color: var(--color-text-muted);
}
.panel-hint code {
  padding: 1px 4px;
  border-radius: 2px;
  background: rgba(201, 162, 74, 0.05);
  color: var(--color-text-2);
}
.panel-actions { margin-left: auto; }
.panel-body { padding: var(--space-4) var(--space-5); }

.filters {
  display: grid;
  grid-template-columns: minmax(180px, 1fr) minmax(120px, 0.4fr);
  gap: var(--space-3);
}
.f-input {
  width: 100%;
  box-sizing: border-box;
  padding: 8px 10px;
  border-radius: 5px;
  border: 1px solid var(--color-border);
  background: rgba(0, 0, 0, 0.22);
  color: var(--color-text-2);
  font-family: var(--font-mono);
  font-size: 12px;
  outline: none;
}
.f-input:focus { border-color: var(--color-gold-dim); }
.f-select { cursor: pointer; }

.tbl-wrap { overflow: auto; }
.tbl {
  width: 100%;
  border-collapse: collapse;
  font-size: var(--text-sm);
}
.tbl th {
  text-align: left;
  padding: 10px 14px;
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text-muted);
  font-weight: 400;
  border-bottom: 1px solid rgba(201, 162, 74, 0.12);
  white-space: nowrap;
}
.tbl td {
  padding: 12px 14px;
  border-bottom: 1px solid rgba(255, 255, 255, 0.04);
  color: var(--color-text-2);
  vertical-align: top;
}
.tbl tbody tr {
  cursor: pointer;
  transition: background 120ms ease;
}
.tbl tbody tr:hover,
.tbl tbody tr.is-selected {
  background: rgba(201, 162, 74, 0.06);
}
.td-code {
  font-family: var(--font-mono);
  font-size: 12px;
  color: var(--color-gold);
  white-space: nowrap;
}
.td-name {
  font-family: var(--font-serif-cjk);
  color: var(--color-text);
  margin-bottom: 4px;
}
.td-desc {
  font-size: 11px;
  color: var(--color-text-muted);
  line-height: 1.4;
  max-width: 320px;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.td-traits {
  font-family: var(--font-mono);
  font-size: 11px;
  color: var(--color-text-muted);
  max-width: 160px;
}
.td-w {
  font-family: var(--font-mono);
  font-feature-settings: 'tnum' on;
}
.td-time {
  font-family: var(--font-mono);
  font-size: 11px;
  color: var(--color-text-muted);
  white-space: nowrap;
}
.td-act { text-align: right; white-space: nowrap; }
.st {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-family: var(--font-mono);
  font-size: 10px;
}
.st .dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: currentColor;
}
.st-ok { color: var(--color-gold); }
.st-ok .dot { box-shadow: 0 0 8px rgba(201, 162, 74, 0.55); }
.st-off { color: var(--color-text-muted); }

.empty {
  padding: var(--space-8);
  text-align: center;
}
.empty-title {
  font-family: var(--font-serif-cjk);
  color: var(--color-text-2);
  margin-bottom: 6px;
}
.empty-hint {
  font-family: var(--font-mono);
  font-size: 11px;
  color: var(--color-text-muted);
}

.raw-json {
  margin: 0;
  padding: var(--space-5);
  max-height: 360px;
  overflow: auto;
  font-family: var(--font-mono);
  font-size: 11px;
  line-height: 1.45;
  color: var(--color-text-2);
  background: rgba(0, 0, 0, 0.22);
}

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
  white-space: nowrap;
}
.btn:disabled { opacity: 0.4; cursor: not-allowed; }
.btn-sm { padding: 6px var(--space-3); font-size: var(--text-xs); }
.btn-ghost {
  border-color: var(--color-border);
  background: linear-gradient(180deg, rgba(255, 255, 255, 0.02), transparent);
}
.btn-ghost:hover:not(:disabled) {
  color: var(--color-gold);
  border-color: var(--color-gold-dim);
}
.btn-primary {
  color: #1a1408;
  border-color: rgba(201, 162, 74, 0.55);
  background: linear-gradient(180deg, rgba(230, 196, 120, 0.95), rgba(201, 162, 74, 0.88));
}
.btn-primary:hover:not(:disabled) { filter: brightness(1.05); }

.veil {
  position: fixed;
  inset: 0;
  z-index: calc(var(--z-modal) - 1);
  background: rgba(0, 0, 0, 0.35);
}

.tmp-splash {
  min-height: 40vh;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: var(--space-3);
  color: var(--color-text-muted);
}
.splash-glyph { color: var(--color-gold); font-size: 18px; opacity: 0.8; }
.splash-title {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-lg);
  letter-spacing: var(--tracking-widest);
  color: var(--color-text-2);
}
.splash-hint { font-family: var(--font-mono); font-size: 11px; }
.tmp-splash-err .splash-glyph { color: var(--color-blood-hover); }
.splash-retry { margin-top: var(--space-3); }

@media (max-width: 900px) {
  .filters { grid-template-columns: 1fr; }
  .td-desc { max-width: 200px; }
}
</style>
