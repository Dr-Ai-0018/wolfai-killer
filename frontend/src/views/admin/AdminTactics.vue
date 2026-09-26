<script setup>
/**
 * 策略司 · P1-F2 产品化工作台
 * 列表/搜索筛选 · phase×role 矩阵 · 详情编辑 · 创建 · 软删除 · 变量 · 真实预览
 * 乐观锁 if_updated_at · 409 刷新提示
 */
import { ref, computed, onMounted, inject } from 'vue'
import { adminApi } from '@/api'
import { getErrorMessage, isUnauthorizedError } from '@/adminRequests'
import TacticsMatrix from '@/components/admin/tactics/TacticsMatrix.vue'
import TacticsEditorDrawer from '@/components/admin/tactics/TacticsEditorDrawer.vue'
import {
  phaseLabel,
  roleLabel,
  formatUpdatedAt,
  sortPhases,
} from '@/components/admin/tactics/tacticsLabels'

const bus = inject('adminBus', null)
const toast = (msg, type = 'info') => bus?.showToast?.(msg, type)

const templates = ref([])
const matrix = ref({})
const loading = ref(true)
const refreshing = ref(false)
const err = ref(null)
const showRaw = ref(false)

const q = ref('')
const filterPhase = ref('all')
const filterRole = ref('all')
const filterActive = ref('all') // all | on | off

const drawerOpen = ref(false)
const drawerMode = ref('edit')
const selectedId = ref('')

async function load({ silent = false } = {}) {
  if (silent) refreshing.value = true
  else loading.value = true
  err.value = null
  try {
    const [listRes, matrixRes] = await Promise.all([
      adminApi.tactics.list(),
      adminApi.tactics.matrix(),
    ])
    templates.value = Array.isArray(listRes.data) ? listRes.data : []
    matrix.value = matrixRes.data?.matrix || {}
  } catch (e) {
    if (isUnauthorizedError(e)) bus?.handleUnauthorized?.()
    err.value = getErrorMessage(e, '策略司 · 调档失败')
    if (silent) toast(err.value, 'error')
  } finally {
    loading.value = false
    refreshing.value = false
  }
}

onMounted(load)

const phaseOptions = computed(() => {
  const set = new Set(templates.value.map((t) => t.phase || 'unknown'))
  return sortPhases([...set])
})

const roleOptions = computed(() => {
  const set = new Set(templates.value.map((t) => t.role_code || '*'))
  return [...set].sort((a, b) => {
    if (a === '*') return -1
    if (b === '*') return 1
    return roleLabel(a).localeCompare(roleLabel(b), 'zh')
  })
})

const filtered = computed(() => {
  const needle = q.value.trim().toLowerCase()
  return templates.value.filter((t) => {
    if (filterPhase.value !== 'all' && (t.phase || 'unknown') !== filterPhase.value) return false
    const role = t.role_code || '*'
    if (filterRole.value !== 'all' && role !== filterRole.value) return false
    if (filterActive.value === 'on' && t.active === false) return false
    if (filterActive.value === 'off' && t.active !== false) return false
    if (!needle) return true
    const hay = `${t.id} ${t.phase} ${t.role_code}`.toLowerCase()
    return hay.includes(needle)
  })
})

const kpi = computed(() => {
  const all = templates.value
  const active = all.filter((t) => t.active !== false).length
  const inactive = all.length - active
  const phases = new Set(all.map((t) => t.phase || 'unknown')).size
  const roles = new Set(all.map((t) => t.role_code || '*')).size
  return { total: all.length, active, inactive, phases, roles, shown: filtered.value.length }
})

function openEdit(id) {
  drawerMode.value = 'edit'
  selectedId.value = id
  drawerOpen.value = true
}

function openCreate() {
  drawerMode.value = 'create'
  selectedId.value = ''
  drawerOpen.value = true
}

function closeDrawer() {
  drawerOpen.value = false
}

async function onSaved(data) {
  toast(drawerMode.value === 'create' ? '策略已创建' : '策略已保存', 'success')
  await load({ silent: true })
  if (data?.id) {
    drawerMode.value = 'edit'
    selectedId.value = data.id
    drawerOpen.value = true
  }
}

async function onDeleted() {
  toast('策略已停用，可随时重新启用', 'success')
  await load({ silent: true })
}

function onConflict(msg) {
  toast(msg || '模板已被更新，请刷新后重试', 'error')
}

function onUnauthorized() {
  bus?.handleUnauthorized?.()
}
</script>

<template>
  <div class="tac" :class="{ 'has-drawer': drawerOpen }" v-if="!loading || templates.length">
    <header class="ph">
      <div class="ph-left">
        <h1 class="ph-title">策略司</h1>
        <p class="ph-sub">Prompt 模板库 · phase×role 矩阵 · 变量与真实预览</p>
      </div>
      <div class="ph-right">
        <button class="btn btn-ghost btn-sm" :disabled="refreshing" @click="load({ silent: true })">
          {{ refreshing ? '调档中…' : '刷新' }}
        </button>
        <button class="btn btn-primary btn-sm" @click="openCreate">新建策略</button>
      </div>
    </header>

    <div class="kpi-row">
      <div class="kpi">
        <div class="kpi-label">在册</div>
        <div class="kpi-value"><span class="kpi-num">{{ kpi.total }}</span><span class="kpi-unit">条</span></div>
        <div class="kpi-hint">筛选后 {{ kpi.shown }}</div>
      </div>
      <div class="kpi">
        <div class="kpi-label">在役</div>
        <div class="kpi-value"><span class="kpi-num">{{ kpi.active }}</span><span class="kpi-unit">开</span></div>
        <div class="kpi-hint">停用 {{ kpi.inactive }}</div>
      </div>
      <div class="kpi">
        <div class="kpi-label">相位覆盖</div>
        <div class="kpi-value"><span class="kpi-num">{{ kpi.phases }}</span></div>
        <div class="kpi-hint">first_night / night / day …</div>
      </div>
      <div class="kpi">
        <div class="kpi-label">角色覆盖</div>
        <div class="kpi-value"><span class="kpi-num">{{ kpi.roles }}</span></div>
        <div class="kpi-hint">含通用 *</div>
      </div>
    </div>

    <!-- 筛选 -->
    <section class="panel">
      <div class="panel-head">
        <h2 class="panel-title">策略册</h2>
        <span class="panel-hint"><code>GET</code> <code>/api/admin/tactics</code></span>
      </div>
      <div class="panel-body filters">
        <input
          v-model="q"
          class="f-input"
          type="search"
          placeholder="搜索 id / phase / role…"
          spellcheck="false"
        />
        <select v-model="filterPhase" class="f-input f-select">
          <option value="all">全部相位</option>
          <option v-for="p in phaseOptions" :key="p" :value="p">{{ phaseLabel(p) }} · {{ p }}</option>
        </select>
        <select v-model="filterRole" class="f-input f-select">
          <option value="all">全部角色</option>
          <option v-for="r in roleOptions" :key="r" :value="r">{{ roleLabel(r) }} · {{ r }}</option>
        </select>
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
              <th>id</th>
              <th>相位</th>
              <th>角色</th>
              <th>状态</th>
              <th>更新</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="t in filtered"
              :key="t.id"
              :class="{ 'is-selected': selectedId === t.id && drawerOpen }"
              @click="openEdit(t.id)"
            >
              <td class="td-id">{{ t.id }}</td>
              <td>
                <span class="tag">{{ phaseLabel(t.phase) }}</span>
                <span class="tag-sub">{{ t.phase || '—' }}</span>
              </td>
              <td>
                <span class="tag">{{ roleLabel(t.role_code) }}</span>
                <span class="tag-sub">{{ t.role_code || '*' }}</span>
              </td>
              <td>
                <span class="st" :class="t.active === false ? 'st-off' : 'st-ok'">
                  <i class="dot" />{{ t.active === false ? '停用' : '在役' }}
                </span>
              </td>
              <td class="td-time">{{ formatUpdatedAt(t.updated_at) }}</td>
              <td class="td-act">
                <button type="button" class="btn btn-ghost btn-sm" @click.stop="openEdit(t.id)">详札</button>
              </td>
            </tr>
          </tbody>
        </table>
        <div v-else class="empty">
          <div class="empty-title">无匹配策略</div>
          <div class="empty-hint">调整筛选或新建一条模板。</div>
        </div>
      </div>
    </section>

    <!-- 矩阵 -->
    <section class="panel">
      <div class="panel-head">
        <h2 class="panel-title">相位 × 角色矩阵</h2>
        <span class="panel-hint"><code>GET</code> <code>/api/admin/tactics/matrix</code></span>
      </div>
      <TacticsMatrix :matrix="matrix" :selected-id="selectedId" @select="openEdit" />
    </section>

    <!-- 原札 -->
    <section class="panel panel-raw">
      <div class="panel-head">
        <h2 class="panel-title">原札</h2>
        <span class="panel-hint">list + matrix 原始 JSON</span>
        <div class="panel-actions">
          <button class="btn btn-ghost btn-sm" @click="showRaw = !showRaw">{{ showRaw ? '合' : '展' }}</button>
        </div>
      </div>
      <pre v-if="showRaw" class="raw-json">{{ JSON.stringify({ templates, matrix }, null, 2) }}</pre>
    </section>

    <div v-if="drawerOpen" class="veil" @click="closeDrawer" />
    <TacticsEditorDrawer
      :open="drawerOpen"
      :mode="drawerMode"
      :template-id="selectedId"
      @close="closeDrawer"
      @saved="onSaved"
      @deleted="onDeleted"
      @conflict="onConflict"
      @unauthorized="onUnauthorized"
    />
  </div>

  <div v-else-if="loading" class="tac-splash">
    <div class="splash-glyph" aria-hidden="true">✦</div>
    <div class="splash-title">调 档 中</div>
    <div class="splash-hint">策略司 · 拾取 Prompt 模板库</div>
  </div>
  <div v-else-if="err" class="tac-splash tac-splash-err">
    <div class="splash-glyph" aria-hidden="true">!</div>
    <div class="splash-title">调档失败</div>
    <div class="splash-hint">{{ err }}</div>
    <button class="btn btn-ghost btn-sm splash-retry" @click="load()">重试</button>
  </div>
</template>

<style scoped>
.tac {
  display: flex;
  flex-direction: column;
  gap: var(--space-6);
  min-width: 0;
}
.tac.has-drawer { padding-right: min(24px, 2vw); }

@keyframes fadeInUp {
  from { opacity: 0; transform: translateY(8px); }
  to { opacity: 1; transform: translateY(0); }
}
.tac > .ph,
.tac > .kpi-row,
.tac > .panel { animation: fadeInUp 480ms cubic-bezier(0.22, 1, 0.36, 1) both; }
.tac > *:nth-child(1) { animation-delay: 0ms; }
.tac > *:nth-child(2) { animation-delay: 50ms; }
.tac > *:nth-child(3) { animation-delay: 100ms; }
.tac > *:nth-child(4) { animation-delay: 150ms; }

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
  grid-template-columns: minmax(160px, 1.4fr) repeat(3, minmax(110px, 0.8fr));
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
  padding: 11px 14px;
  border-bottom: 1px solid rgba(255, 255, 255, 0.04);
  color: var(--color-text-2);
  vertical-align: middle;
}
.tbl tbody tr {
  cursor: pointer;
  transition: background 120ms ease;
}
.tbl tbody tr:hover,
.tbl tbody tr.is-selected {
  background: rgba(201, 162, 74, 0.06);
}
.td-id {
  font-family: var(--font-mono);
  font-size: 12px;
  color: var(--color-gold);
  word-break: break-all;
}
.td-time {
  font-family: var(--font-mono);
  font-size: 11px;
  color: var(--color-text-muted);
  white-space: nowrap;
}
.td-act { text-align: right; white-space: nowrap; }
.tag {
  display: inline-block;
  font-family: var(--font-serif-cjk);
  font-size: 12px;
  color: var(--color-text);
  margin-right: 6px;
}
.tag-sub {
  font-family: var(--font-mono);
  font-size: 10px;
  color: var(--color-text-muted);
}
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
  /* Block the admin shell navigation while the editor has unsaved changes. */
  z-index: calc(var(--z-modal) - 1);
  background: rgba(0, 0, 0, 0.35);
}

.tac-splash {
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
.tac-splash-err .splash-glyph { color: var(--color-blood-hover); }
.splash-retry { margin-top: var(--space-3); }

@media (max-width: 900px) {
  .filters { grid-template-columns: 1fr 1fr; }
}
@media (max-width: 720px) {
  .filters { grid-template-columns: 1fr; }
  .kpi-row { grid-template-columns: 1fr 1fr; }
}
</style>
