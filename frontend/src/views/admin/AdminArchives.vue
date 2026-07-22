<script setup>
import { ref, computed, onMounted, inject } from 'vue'
import { adminApi } from '@/api'
import { getErrorMessage, isUnauthorizedError } from '@/adminRequests'

const bus = inject('adminBus', null)
const toast = (msg, type = 'info') => bus?.showToast?.(msg, type)

const dashboard = ref(null)
const timeline = ref([])
const loading = ref(true)
const refreshing = ref(false)
const err = ref(null)
const showRaw = ref(false)

async function load({ silent = false } = {}) {
  if (silent) refreshing.value = true
  else loading.value = true
  err.value = null
  try {
    // 双取 · 聚合面板走 archives/dashboard, 近局表走 telemetry/stats/timeline(granularity=game)
    // 后者已在 adminApi.telemetry.stats.timeline 提供 · 不新增后端端点
    const [dashRes, tlRes] = await Promise.all([
      adminApi.archives.dashboard(),
      adminApi.telemetry.stats.timeline({ granularity: 'game', limit: 30 }),
    ])
    dashboard.value = dashRes.data
    timeline.value = Array.isArray(tlRes.data) ? tlRes.data : (tlRes.data?.rows || [])
  } catch (e) {
    if (isUnauthorizedError(e)) bus?.handleUnauthorized?.()
    err.value = getErrorMessage(e, '档案司 · 调档失败')
    if (silent) toast(err.value, 'error')
  } finally {
    loading.value = false
    refreshing.value = false
  }
}

onMounted(load)

/* ============ Derived ============ */

const totalArchives = computed(() => dashboard.value?.total_archives || 0)
const recent7d = computed(() => dashboard.value?.recent_7d || 0)
const avgDurationS = computed(() => dashboard.value?.avg_duration_s || 0)
const camp = computed(() => dashboard.value?.camp_distribution || { wolf_wins: 0, good_wins: 0, other: 0 })
const roleCounts = computed(() => dashboard.value?.role_counts || {})
const modelCounts = computed(() => dashboard.value?.model_counts || {})
const updatedAt = computed(() => dashboard.value?.updated_at || null)

const campTotal = computed(() => (camp.value.wolf_wins || 0) + (camp.value.good_wins || 0) + (camp.value.other || 0))
const wolfPct = computed(() => campTotal.value ? camp.value.wolf_wins / campTotal.value : 0)
const goodPct = computed(() => campTotal.value ? camp.value.good_wins / campTotal.value : 0)
const otherPct = computed(() => campTotal.value ? camp.value.other / campTotal.value : 0)

const roleRanked = computed(() => {
  const entries = Object.entries(roleCounts.value)
  const max = entries.reduce((m, [, v]) => v > m ? v : m, 0)
  return entries
    .sort((a, b) => b[1] - a[1])
    .map(([role, count]) => ({ role, count, pct: max ? count / max : 0 }))
})

const modelRanked = computed(() => {
  const entries = Object.entries(modelCounts.value)
  const max = entries.reduce((m, [, v]) => v > m ? v : m, 0)
  return entries
    .sort((a, b) => b[1] - a[1])
    .map(([model, count]) => ({ model, count, pct: max ? count / max : 0 }))
})

const timelineRows = computed(() => timeline.value || [])

/* ============ Format helpers ============ */

function formatDuration(sec) {
  if (!sec && sec !== 0) return '—'
  const s = Math.round(sec)
  if (s >= 3600) {
    const h = Math.floor(s / 3600)
    const m = Math.floor((s % 3600) / 60)
    return `${h}h ${m}m`
  }
  if (s >= 60) {
    const m = Math.floor(s / 60)
    const rs = s % 60
    return `${m}m ${String(rs).padStart(2, '0')}s`
  }
  return `${s}s`
}

function formatEndedAt(iso) {
  if (!iso) return '—'
  try {
    const d = new Date(iso)
    const y = d.getFullYear()
    const M = String(d.getMonth() + 1).padStart(2, '0')
    const D = String(d.getDate()).padStart(2, '0')
    const h = String(d.getHours()).padStart(2, '0')
    const m = String(d.getMinutes()).padStart(2, '0')
    return `${y}-${M}-${D} ${h}:${m}`
  } catch { return iso }
}

function formatPercent(v) {
  if (v == null) return '—'
  const pct = v * 100
  if (pct >= 99.95) return '100%'
  if (pct < 0.05 && pct > 0) return '<0.1%'
  return `${pct.toFixed(1)}%`
}

function shortGameId(id) {
  if (!id) return '—'
  const parts = String(id).split('_')
  const tail = parts[parts.length - 1]
  return tail && tail.length >= 6 ? tail : String(id).slice(-8)
}

function winnerLabel(camp) {
  if (!camp) return '—'
  if (camp.includes('狼')) return '狼阵'
  if (camp.includes('好')) return '好阵'
  if (camp.includes('中立') || camp.includes('平')) return '中立'
  return camp
}

function winnerTone(camp) {
  if (!camp) return 'tag-muted'
  if (camp.includes('狼')) return 'tag-danger'
  if (camp.includes('好')) return 'tag-gold'
  return 'tag-warn'
}

/* dominant camp 主导阵营, 用于 KPI 卡角 */
const dominantCamp = computed(() => {
  if (!campTotal.value) return { label: '—', pct: '—', tone: 'is-muted' }
  const w = camp.value.wolf_wins || 0
  const g = camp.value.good_wins || 0
  const o = camp.value.other || 0
  if (w >= g && w >= o) return { label: '狼阵', pct: formatPercent(wolfPct.value), tone: 'is-blood' }
  if (g >= w && g >= o) return { label: '好阵', pct: formatPercent(goodPct.value), tone: 'is-ok' }
  return { label: '中立', pct: formatPercent(otherPct.value), tone: 'is-warn' }
})

const uniqueRoles = computed(() => Object.keys(roleCounts.value).length)
const uniqueModels = computed(() => Object.keys(modelCounts.value).length)
</script>

<template>
  <div class="arv" v-if="!loading || dashboard">

    <!-- ============ Page header ============ -->
    <header class="ph">
      <div class="ph-left">
        <h1 class="ph-title">档案司</h1>
        <p class="ph-sub">历史对局复盘 · 阵营战报 · 角色 & 模型出场</p>
      </div>
      <div class="ph-right">
        <span v-if="updatedAt" class="ph-meta" :title="updatedAt">
          <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5"><circle cx="10" cy="10" r="7"/><path d="M10 5v5l3 2"/></svg>
          {{ formatEndedAt(updatedAt) }}
        </span>
        <button class="btn btn-ghost btn-sm" :disabled="refreshing" @click="load({ silent: true })">
          <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M4 10a6 6 0 1 1 1.7 4.2M4 15v-3h3"/></svg>
          {{ refreshing ? '调档中…' : '刷新' }}
        </button>
      </div>
    </header>

    <!-- ============ KPI cards ============ -->
    <div class="kpi-row">

      <div class="kpi">
        <div class="kpi-icon" aria-hidden="true">
          <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5">
            <rect x="2.5" y="4" width="15" height="3.5" rx="0.5"/>
            <path d="M4 7.5v9h12v-9"/>
            <path d="M8 11h4"/>
          </svg>
        </div>
        <div class="kpi-body">
          <div class="kpi-label">归档局数</div>
          <div class="kpi-value">
            <span class="kpi-num">{{ totalArchives.toLocaleString() }}</span>
            <span class="kpi-unit">局</span>
          </div>
          <div class="kpi-hint">近 7 日新增 {{ recent7d }} 局</div>
        </div>
      </div>

      <div class="kpi">
        <div class="kpi-icon" aria-hidden="true">
          <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5"><circle cx="10" cy="10" r="7"/><path d="M10 5v5l3 2"/></svg>
        </div>
        <div class="kpi-body">
          <div class="kpi-label">均场时长</div>
          <div class="kpi-value">
            <span class="kpi-num">{{ formatDuration(avgDurationS) }}</span>
          </div>
          <div class="kpi-hint">按有效结束时刻聚合</div>
        </div>
      </div>

      <div class="kpi">
        <div class="kpi-icon" aria-hidden="true">
          <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5">
            <path d="M10 2.5 4 5v5c0 3.6 2.5 6.6 6 7.5 3.5-.9 6-3.9 6-7.5V5l-6-2.5Z"/>
          </svg>
        </div>
        <div class="kpi-body">
          <div class="kpi-label">主导阵营</div>
          <div class="kpi-value">
            <span class="kpi-num">{{ dominantCamp.label }}</span>
            <span class="kpi-status" :class="dominantCamp.tone">
              <span class="dot" aria-hidden="true"></span>
              {{ dominantCamp.pct }}
            </span>
          </div>
          <div class="kpi-hint">
            狼 {{ camp.wolf_wins }} · 好 {{ camp.good_wins }}
            <span v-if="camp.other"> · 其他 {{ camp.other }}</span>
          </div>
        </div>
      </div>

      <div class="kpi">
        <div class="kpi-icon" aria-hidden="true">
          <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5">
            <circle cx="7" cy="7" r="2.5"/>
            <path d="M2.5 16c0-2.5 2-4.5 4.5-4.5s4.5 2 4.5 4.5"/>
            <circle cx="13.5" cy="8" r="2"/>
            <path d="M13 12.5c2 0 4 1.4 4 3.5"/>
          </svg>
        </div>
        <div class="kpi-body">
          <div class="kpi-label">覆盖谱</div>
          <div class="kpi-value">
            <span class="kpi-num">{{ uniqueRoles }}</span>
            <span class="kpi-unit">角色</span>
            <span class="kpi-slash">·</span>
            <span class="kpi-num kpi-num-sm">{{ uniqueModels }}</span>
            <span class="kpi-unit">模型</span>
          </div>
          <div class="kpi-hint">档案中出现过</div>
        </div>
      </div>

    </div>

    <!-- ============ § 战报台 · 阵营胜负 ============ -->
    <section class="panel">
      <div class="panel-head">
        <h2 class="panel-title">战报台</h2>
        <span class="panel-count">共 {{ campTotal }} 局归入胜负</span>
      </div>

      <div class="panel-body" v-if="campTotal">
        <div class="camp-bar">
          <span class="cb-seg cb-wolf" :style="{ flex: camp.wolf_wins || 0 }">
            <span class="cb-num">{{ camp.wolf_wins }}</span>
          </span>
          <span class="cb-seg cb-good" :style="{ flex: camp.good_wins || 0 }">
            <span class="cb-num">{{ camp.good_wins }}</span>
          </span>
          <span class="cb-seg cb-other" v-if="camp.other" :style="{ flex: camp.other || 0 }">
            <span class="cb-num">{{ camp.other }}</span>
          </span>
        </div>
        <div class="camp-legend">
          <span class="cl-item">
            <span class="cl-dot cl-wolf"></span>
            狼阵
            <code class="cl-pct">{{ formatPercent(wolfPct) }}</code>
          </span>
          <span class="cl-item">
            <span class="cl-dot cl-good"></span>
            好阵
            <code class="cl-pct">{{ formatPercent(goodPct) }}</code>
          </span>
          <span class="cl-item" v-if="camp.other">
            <span class="cl-dot cl-other"></span>
            其他
            <code class="cl-pct">{{ formatPercent(otherPct) }}</code>
          </span>
        </div>
      </div>

      <div v-else class="empty empty-sm">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.2" class="empty-glyph">
          <path d="M12 2 L14 8 L20 8 L15 12 L17 18 L12 14 L7 18 L9 12 L4 8 L10 8 Z"/>
        </svg>
        <div class="empty-title">战报未记</div>
        <div class="empty-hint">尚无胜负入册。</div>
      </div>
    </section>

    <!-- ============ § 角色出场谱 & 模型账本 · 并排 ============ -->
    <div class="split-row">

      <section class="panel">
        <div class="panel-head">
          <h2 class="panel-title">角色出场谱</h2>
          <span class="panel-count">{{ uniqueRoles }} 种角色</span>
        </div>
        <div class="rank-list" v-if="roleRanked.length">
          <div v-for="row in roleRanked" :key="row.role" class="rank-row">
            <span class="rank-k">{{ row.role }}</span>
            <span class="rank-bar-wrap">
              <span class="rank-bar" :style="{ width: (row.pct * 100) + '%' }"></span>
            </span>
            <code class="rank-v">{{ row.count }}</code>
          </div>
        </div>
        <div v-else class="empty empty-sm">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.2" class="empty-glyph">
            <circle cx="12" cy="8" r="4"/>
            <path d="M4 20c0-4 4-6 8-6s8 2 8 6"/>
          </svg>
          <div class="empty-title">谱系待著</div>
          <div class="empty-hint">尚无角色入册。</div>
        </div>
      </section>

      <section class="panel">
        <div class="panel-head">
          <h2 class="panel-title">模型账本</h2>
          <span class="panel-count">{{ uniqueModels }} 种模型</span>
        </div>
        <div class="rank-list" v-if="modelRanked.length">
          <div v-for="row in modelRanked" :key="row.model" class="rank-row">
            <code class="rank-k rank-k-mono">{{ row.model }}</code>
            <span class="rank-bar-wrap">
              <span class="rank-bar rank-bar-alt" :style="{ width: (row.pct * 100) + '%' }"></span>
            </span>
            <code class="rank-v">{{ row.count }}</code>
          </div>
        </div>
        <div v-else class="empty empty-sm">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.2" class="empty-glyph">
            <rect x="4" y="6" width="16" height="12" rx="1"/>
            <path d="M8 10h8M8 14h5"/>
          </svg>
          <div class="empty-title">账本尚清</div>
          <div class="empty-hint">尚无模型入册。</div>
        </div>
      </section>

    </div>

    <!-- ============ § 近局案卷 · 30 条 ============ -->
    <section class="panel">
      <div class="panel-head">
        <h2 class="panel-title">近局案卷</h2>
        <span class="panel-count">最近 {{ timelineRows.length }} 局 · 按结束时刻倒序</span>
      </div>
      <div class="tbl-wrap">
        <table class="tbl" v-if="timelineRows.length">
          <thead>
            <tr>
              <th class="th-idx">#</th>
              <th>局号</th>
              <th>结束时刻</th>
              <th class="th-st">胜方</th>
              <th class="th-num">时长</th>
              <th class="th-num">轮</th>
              <th class="th-num">席</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(row, i) in timelineRows" :key="row.game_id">
              <td class="td-idx"><code>{{ String(i + 1).padStart(2, '0') }}</code></td>
              <td class="td-name">
                <code class="ep-id" :title="row.game_id">{{ shortGameId(row.game_id) }}</code>
              </td>
              <td class="td-time">
                <code>{{ formatEndedAt(row.ended_at) }}</code>
              </td>
              <td class="td-st">
                <span class="tag" :class="winnerTone(row.winner)">
                  {{ winnerLabel(row.winner) }}
                </span>
              </td>
              <td class="td-num"><code>{{ formatDuration(row.duration_s) }}</code></td>
              <td class="td-num"><code>{{ row.rounds || '—' }}</code></td>
              <td class="td-num"><code>{{ row.total_players || '—' }}</code></td>
            </tr>
          </tbody>
        </table>

        <div v-else class="empty">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.2" class="empty-glyph">
            <rect x="4" y="4" width="16" height="16" rx="1"/>
            <path d="M4 9h16M9 4v16"/>
          </svg>
          <div class="empty-title">案卷未著</div>
          <div class="empty-hint">近期尚无结束对局 · 首局结算后按结束时刻倒序入册。</div>
        </div>
      </div>
    </section>

    <!-- ============ § 原札 · raw JSON ============ -->
    <section class="panel panel-raw">
      <div class="panel-head">
        <h2 class="panel-title">原札</h2>
        <span class="panel-hint">
          <code>GET</code> <code>/api/admin/archives/dashboard</code>
          <span class="hint-sep">·</span>
          <code>GET</code> <code>/api/admin/stats/timeline?granularity=game</code>
        </span>
        <div class="panel-actions">
          <button class="btn btn-ghost btn-sm" @click="showRaw = !showRaw">
            {{ showRaw ? '合' : '展' }}
          </button>
        </div>
      </div>
      <pre v-if="showRaw" class="raw-json">{{ JSON.stringify({ dashboard, timeline_recent: timelineRows }, null, 2) }}</pre>
    </section>

  </div>

  <div v-else-if="loading" class="arv-splash">
    <div class="splash-glyph" aria-hidden="true">✦</div>
    <div class="splash-title">调 档 中</div>
    <div class="splash-hint">档案司 · 拾取历史对局与聚合心跳</div>
  </div>
  <div v-else-if="err" class="arv-splash arv-splash-err">
    <div class="splash-glyph" aria-hidden="true">!</div>
    <div class="splash-title">调档失败</div>
    <div class="splash-hint">{{ err }}</div>
    <button class="btn btn-ghost btn-sm splash-retry" @click="load()">重试</button>
  </div>
</template>

<style scoped>
.arv { display: flex; flex-direction: column; gap: var(--space-6); min-width: 0; }

/* ============ 出场动画 ============ */
@keyframes fadeInUp {
  from { opacity: 0; transform: translateY(8px); }
  to   { opacity: 1; transform: translateY(0); }
}
@keyframes iconGlow {
  0%, 100% { box-shadow: 0 0 0 rgba(201, 162, 74, 0.0), inset 0 1px 0 rgba(255, 255, 255, 0.03); }
  50%      { box-shadow: 0 0 20px rgba(201, 162, 74, 0.15), inset 0 1px 0 rgba(255, 255, 255, 0.05); }
}
.arv > * { animation: fadeInUp 500ms cubic-bezier(0.22, 1, 0.36, 1) both; }
.arv > *:nth-child(1) { animation-delay: 0ms; }
.arv > *:nth-child(2) { animation-delay: 60ms; }
.arv > *:nth-child(3) { animation-delay: 120ms; }
.arv > *:nth-child(4) { animation-delay: 180ms; }
.arv > *:nth-child(5) { animation-delay: 240ms; }
.arv > *:nth-child(6) { animation-delay: 300ms; }

/* ============ Page header ============ */
.ph {
  display: flex;
  align-items: flex-end;
  gap: var(--space-4);
}
.ph-left { flex: 1; min-width: 0; }
.ph-title {
  margin: 0 0 var(--space-1);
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
.ph-right { display: inline-flex; align-items: center; gap: var(--space-3); flex-shrink: 0; }
.ph-meta {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text-muted);
}
.ph-meta svg { width: 12px; height: 12px; color: var(--color-gold-dim); }

/* ============ KPI cards ============ */
.kpi-row {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
  gap: var(--space-4);
}
.kpi-row .kpi { animation: fadeInUp 500ms cubic-bezier(0.22, 1, 0.36, 1) both; }
.kpi-row .kpi:nth-child(1) { animation-delay: 80ms; }
.kpi-row .kpi:nth-child(2) { animation-delay: 160ms; }
.kpi-row .kpi:nth-child(3) { animation-delay: 240ms; }
.kpi-row .kpi:nth-child(4) { animation-delay: 320ms; }
.kpi {
  position: relative;
  display: flex;
  gap: var(--space-4);
  padding: var(--space-5);
  background:
    linear-gradient(180deg, rgba(255, 255, 255, 0.015) 0%, transparent 40%),
    var(--color-surface-1);
  border-radius: 8px;
  box-shadow:
    inset 0 1px 0 rgba(255, 255, 255, 0.03),
    0 1px 0 rgba(0, 0, 0, 0.4),
    0 10px 30px -18px rgba(0, 0, 0, 0.6);
  transition: transform var(--duration-normal) cubic-bezier(0.22, 1, 0.36, 1),
              box-shadow var(--duration-normal) cubic-bezier(0.22, 1, 0.36, 1);
  overflow: hidden;
}
.kpi::before {
  content: '';
  position: absolute;
  top: 0; left: 0; right: 0;
  height: 1px;
  background: linear-gradient(90deg, transparent, rgba(201, 162, 74, 0.25), transparent);
  opacity: 0.7;
  transition: opacity var(--duration-normal) var(--ease-out);
}
.kpi:hover {
  transform: translateY(-2px);
  box-shadow:
    inset 0 1px 0 rgba(201, 162, 74, 0.08),
    0 1px 0 rgba(201, 162, 74, 0.06),
    0 18px 40px -18px rgba(0, 0, 0, 0.75),
    0 0 0 1px rgba(201, 162, 74, 0.08);
}
.kpi:hover::before { opacity: 1; }
.kpi:hover .kpi-icon { animation: iconGlow 2.4s ease-in-out infinite; }

.kpi-icon {
  width: 44px;
  height: 44px;
  border-radius: 10px;
  background:
    radial-gradient(circle at 30% 30%, rgba(201, 162, 74, 0.20), rgba(201, 162, 74, 0.05) 60%, transparent),
    linear-gradient(180deg, rgba(201, 162, 74, 0.08), transparent);
  color: var(--color-gold);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  box-shadow:
    inset 0 1px 0 rgba(255, 255, 255, 0.04),
    inset 0 0 0 1px rgba(201, 162, 74, 0.14);
  transition: transform var(--duration-normal) var(--ease-out);
}
.kpi-icon svg {
  width: 20px;
  height: 20px;
  filter: drop-shadow(0 0 6px rgba(201, 162, 74, 0.3));
}
.kpi:hover .kpi-icon { transform: scale(1.05); }

.kpi-body { display: flex; flex-direction: column; gap: 4px; min-width: 0; flex: 1; }
.kpi-label {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-xl);
  color: var(--color-text-muted);
  text-transform: uppercase;
}
.kpi-value {
  display: inline-flex;
  align-items: baseline;
  gap: var(--space-2);
  flex-wrap: wrap;
  margin-top: 2px;
}
.kpi-num {
  font-family: var(--font-serif-latin);
  font-weight: 500;
  font-size: 28px;
  color: var(--color-text);
  line-height: 1;
  letter-spacing: -0.015em;
  font-feature-settings: 'tnum' on, 'lnum' on;
  background: linear-gradient(180deg, var(--color-text) 0%, var(--color-text-2) 100%);
  -webkit-background-clip: text;
  background-clip: text;
  -webkit-text-fill-color: transparent;
}
.kpi-num-sm { font-size: 22px; }
.kpi-slash {
  font-family: var(--font-mono);
  color: var(--color-border-strong);
  font-size: 18px;
  line-height: 1;
}
.kpi-unit {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-xs);
  color: var(--color-text-muted);
  letter-spacing: var(--tracking-wide);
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
.kpi-status.is-ok .dot { box-shadow: 0 0 8px rgba(201, 162, 74, 0.6); }
.kpi-status.is-blood { color: var(--color-blood-hover); }
.kpi-status.is-blood .dot { box-shadow: 0 0 8px rgba(139, 30, 26, 0.6); }
.kpi-status.is-warn { color: #d4a44a; }
.kpi-status.is-warn .dot { box-shadow: 0 0 8px rgba(212, 164, 74, 0.6); }
.kpi-status.is-muted { color: var(--color-text-muted); }
.kpi-status .dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: currentColor;
}
.kpi-hint {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

/* ============ Panel ============ */
.panel {
  position: relative;
  background:
    linear-gradient(180deg, rgba(255, 255, 255, 0.012) 0%, transparent 6%),
    var(--color-surface-1);
  border-radius: 8px;
  overflow: hidden;
  box-shadow:
    inset 0 1px 0 rgba(255, 255, 255, 0.03),
    0 1px 0 rgba(0, 0, 0, 0.4),
    0 12px 32px -18px rgba(0, 0, 0, 0.55);
}
.panel::before {
  content: '';
  position: absolute;
  top: 0; left: 0; right: 0;
  height: 1px;
  background: linear-gradient(90deg,
    transparent,
    rgba(201, 162, 74, 0.35) 20%,
    rgba(201, 162, 74, 0.35) 80%,
    transparent);
  opacity: 0.6;
}
.panel-head {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  padding: var(--space-4) var(--space-5);
  background:
    linear-gradient(180deg, rgba(0, 0, 0, 0.18), transparent);
  position: relative;
  flex-wrap: wrap;
}
.panel-head::after {
  content: '';
  position: absolute;
  left: var(--space-5);
  right: var(--space-5);
  bottom: 0;
  height: 1px;
  background: linear-gradient(90deg,
    rgba(201, 162, 74, 0.15),
    rgba(201, 162, 74, 0.06) 30%,
    transparent);
}
.panel-title {
  margin: 0;
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: var(--text-md);
  letter-spacing: var(--tracking-wider);
  color: var(--color-text);
  position: relative;
  padding-left: 14px;
}
.panel-title::before {
  content: '✦';
  position: absolute;
  left: 0; top: 50%;
  transform: translateY(-50%);
  color: var(--color-gold);
  font-size: 10px;
  opacity: 0.75;
}
.panel-count,
.panel-hint {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text-muted);
}
.panel-hint code {
  font-family: var(--font-mono);
  font-size: 10px;
  color: var(--color-text-2);
  padding: 1px 4px;
  background: rgba(201, 162, 74, 0.05);
  border-radius: 2px;
}
.panel-hint .hint-sep {
  color: var(--color-border-strong);
  margin: 0 var(--space-2);
}
.panel-actions { margin-left: auto; display: inline-flex; gap: var(--space-2); }
.panel-body { padding: var(--space-5); }

/* ============ Buttons ============ */
.btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 7px var(--space-4);
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  letter-spacing: var(--tracking-wide);
  border: 1px solid transparent;
  background: transparent;
  color: var(--color-text-2);
  cursor: pointer;
  border-radius: 5px;
  transition: transform var(--duration-fast) var(--ease-out),
              box-shadow var(--duration-fast) var(--ease-out),
              background var(--duration-fast) var(--ease-out),
              border-color var(--duration-fast) var(--ease-out),
              color var(--duration-fast) var(--ease-out);
  white-space: nowrap;
}
.btn svg { width: 14px; height: 14px; }
.btn:disabled { opacity: 0.4; cursor: not-allowed; }
.btn-sm { padding: 6px var(--space-3); font-size: var(--text-xs); border-radius: 4px; }
.btn-ghost {
  background: linear-gradient(180deg, rgba(255, 255, 255, 0.02), transparent);
  color: var(--color-text-2);
  border-color: var(--color-border);
  box-shadow:
    inset 0 1px 0 rgba(255, 255, 255, 0.02),
    0 1px 2px rgba(0, 0, 0, 0.2);
}
.btn-ghost:hover:not(:disabled) {
  color: var(--color-gold);
  border-color: var(--color-gold-dim);
  background: linear-gradient(180deg, rgba(201, 162, 74, 0.08), rgba(201, 162, 74, 0.02));
  transform: translateY(-1px);
  box-shadow:
    inset 0 1px 0 rgba(201, 162, 74, 0.08),
    0 4px 10px -4px rgba(201, 162, 74, 0.25);
}

/* ============ 战报台 · 阵营 stacked bar ============ */
.camp-bar {
  display: flex;
  height: 16px;
  border-radius: 3px;
  overflow: hidden;
  background: linear-gradient(180deg, rgba(0, 0, 0, 0.28), rgba(0, 0, 0, 0.1));
  box-shadow:
    inset 0 1px 3px rgba(0, 0, 0, 0.4),
    inset 0 0 0 1px rgba(255, 255, 255, 0.02);
}
.cb-seg {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: center;
  min-width: 0;
  transition: filter var(--duration-fast) var(--ease-out);
}
.cb-seg:hover { filter: brightness(1.15); }
.cb-wolf {
  background: linear-gradient(180deg,
    rgba(165, 50, 42, 0.85),
    rgba(139, 30, 26, 0.7));
  box-shadow: inset 0 0 0 1px rgba(165, 50, 42, 0.35);
}
.cb-good {
  background: linear-gradient(180deg,
    rgba(201, 162, 74, 0.75),
    rgba(154, 125, 58, 0.55));
  box-shadow: inset 0 0 0 1px rgba(201, 162, 74, 0.4);
}
.cb-other {
  background: linear-gradient(180deg,
    rgba(125, 138, 156, 0.7),
    rgba(74, 83, 100, 0.5));
  box-shadow: inset 0 0 0 1px rgba(125, 138, 156, 0.35);
}
.cb-num {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-sm);
  color: rgba(255, 255, 255, 0.92);
  text-shadow: 0 1px 2px rgba(0, 0, 0, 0.5);
  font-feature-settings: 'tnum' on, 'lnum' on;
}
.camp-legend {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-5);
  margin-top: var(--space-4);
}
.cl-item {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-family: var(--font-serif-cjk);
  font-size: var(--text-xs);
  letter-spacing: var(--tracking-wide);
  color: var(--color-text-2);
}
.cl-dot {
  width: 10px;
  height: 10px;
  border-radius: 2px;
}
.cl-wolf { background: rgba(165, 50, 42, 0.75); box-shadow: inset 0 0 0 1px rgba(165, 50, 42, 0.4); }
.cl-good { background: rgba(201, 162, 74, 0.7); box-shadow: inset 0 0 0 1px rgba(201, 162, 74, 0.4); }
.cl-other { background: rgba(125, 138, 156, 0.65); box-shadow: inset 0 0 0 1px rgba(125, 138, 156, 0.4); }
.cl-pct {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-gold);
  font-feature-settings: 'tnum' on, 'lnum' on;
  margin-left: 2px;
}

/* ============ Split row · 并排两 panel ============ */
.split-row {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(320px, 1fr));
  gap: var(--space-4);
}

/* ============ Rank list · 横条榜 ============ */
.rank-list {
  display: flex;
  flex-direction: column;
  padding: var(--space-3) 0;
}
.rank-row {
  display: grid;
  grid-template-columns: minmax(90px, 130px) 1fr auto;
  align-items: center;
  gap: var(--space-3);
  padding: 6px var(--space-5);
  transition: background var(--duration-fast) var(--ease-out);
}
.rank-row:hover {
  background: linear-gradient(90deg,
    rgba(201, 162, 74, 0.04),
    rgba(201, 162, 74, 0.08) 50%,
    transparent);
}
.rank-k {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  letter-spacing: var(--tracking-wide);
  color: var(--color-text);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.rank-k-mono {
  font-family: var(--font-mono);
  font-size: var(--text-xs);
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text-2);
}
.rank-bar-wrap {
  height: 8px;
  background: linear-gradient(180deg, rgba(0, 0, 0, 0.3), rgba(0, 0, 0, 0.1));
  border-radius: 2px;
  overflow: hidden;
  box-shadow:
    inset 0 1px 2px rgba(0, 0, 0, 0.35),
    inset 0 0 0 1px rgba(255, 255, 255, 0.02);
}
.rank-bar {
  display: block;
  height: 100%;
  background: linear-gradient(90deg,
    rgba(201, 162, 74, 0.75),
    rgba(201, 162, 74, 0.35));
  box-shadow:
    inset 0 1px 0 rgba(255, 255, 255, 0.1),
    0 0 8px rgba(201, 162, 74, 0.2);
  transition: width var(--duration-slow) var(--ease-out);
}
.rank-bar-alt {
  background: linear-gradient(90deg,
    rgba(125, 138, 156, 0.7),
    rgba(74, 83, 100, 0.35));
  box-shadow:
    inset 0 1px 0 rgba(255, 255, 255, 0.08),
    0 0 8px rgba(125, 138, 156, 0.15);
}
.rank-v {
  font-family: var(--font-mono);
  font-size: var(--text-xs);
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-gold);
  font-feature-settings: 'tnum' on, 'lnum' on;
  min-width: 32px;
  text-align: right;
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
  padding: 10px var(--space-4);
  text-align: left;
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-xl);
  color: var(--color-text-muted);
  text-transform: uppercase;
  background: linear-gradient(180deg, rgba(0, 0, 0, 0.28), rgba(0, 0, 0, 0.1));
  white-space: nowrap;
  position: relative;
}
.tbl thead th::after {
  content: '';
  position: absolute;
  left: 0; right: 0; bottom: 0;
  height: 1px;
  background: linear-gradient(90deg,
    transparent,
    rgba(201, 162, 74, 0.14) 12%,
    rgba(201, 162, 74, 0.14) 88%,
    transparent);
}
.tbl thead th.th-num { text-align: right; }
.tbl thead th.th-idx { width: 44px; text-align: right; }
.tbl thead th.th-st { width: 88px; }
.tbl tbody td {
  padding: 12px var(--space-4);
  border-bottom: 1px dashed rgba(201, 162, 74, 0.06);
  color: var(--color-text);
  vertical-align: middle;
}
.tbl tbody tr {
  transition: background var(--duration-normal) var(--ease-out),
              box-shadow var(--duration-normal) var(--ease-out);
}
.tbl tbody tr:hover {
  background: linear-gradient(90deg,
    rgba(201, 162, 74, 0.03),
    rgba(201, 162, 74, 0.06) 50%,
    rgba(201, 162, 74, 0.02));
  box-shadow:
    inset 0 1px 0 rgba(201, 162, 74, 0.1),
    inset 0 -1px 0 rgba(201, 162, 74, 0.05);
}
.tbl tbody tr:last-child td { border-bottom: none; }
.td-idx { text-align: right; }
.td-idx code { color: var(--color-gold); font-family: var(--font-mono); font-size: var(--text-xs); }
.td-num { text-align: right; }
.td-num code {
  font-family: var(--font-mono);
  font-size: var(--text-xs);
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-gold);
  font-feature-settings: 'tnum' on, 'lnum' on;
}
.td-name code.ep-id {
  font-family: var(--font-mono);
  font-size: var(--text-xs);
  color: var(--color-text);
  letter-spacing: var(--tracking-mono-sm);
}
.td-time code {
  font-family: var(--font-mono);
  font-size: var(--text-xs);
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text-muted);
}

/* ============ Tag pills ============ */
.tag {
  display: inline-flex;
  align-items: center;
  padding: 3px 8px;
  border-radius: 4px;
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-sm);
}
.tag-gold {
  color: var(--color-gold);
  background: linear-gradient(180deg, rgba(201, 162, 74, 0.14), rgba(201, 162, 74, 0.06));
  box-shadow: inset 0 0 0 1px rgba(201, 162, 74, 0.22);
}
.tag-warn {
  color: #d4a44a;
  background: linear-gradient(180deg, rgba(212, 164, 74, 0.14), rgba(212, 164, 74, 0.06));
  box-shadow: inset 0 0 0 1px rgba(212, 164, 74, 0.28);
}
.tag-danger {
  color: var(--color-blood-hover);
  background: linear-gradient(180deg, rgba(139, 30, 26, 0.18), rgba(139, 30, 26, 0.08));
  box-shadow: inset 0 0 0 1px rgba(139, 30, 26, 0.35);
}
.tag-muted {
  color: var(--color-text-muted);
  background: rgba(255, 255, 255, 0.03);
  box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.05);
}

/* ============ Empty state ============ */
@keyframes emptyFloat {
  0%, 100% { transform: translateY(0); }
  50%      { transform: translateY(-4px); }
}
.empty {
  padding: var(--space-12) var(--space-6);
  text-align: center;
  color: var(--color-text-muted);
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: var(--space-2);
  position: relative;
  overflow: hidden;
}
.empty-sm { padding: var(--space-8) var(--space-6); }
.empty::before {
  content: '';
  position: absolute;
  top: 50%; left: 50%;
  width: 320px;
  height: 320px;
  transform: translate(-50%, -50%);
  background: radial-gradient(circle, rgba(201, 162, 74, 0.04) 0%, transparent 60%);
  pointer-events: none;
}
.empty-glyph {
  width: 44px;
  height: 44px;
  color: var(--color-gold-dim);
  margin-bottom: var(--space-2);
  animation: emptyFloat 4s ease-in-out infinite;
  filter: drop-shadow(0 4px 12px rgba(201, 162, 74, 0.15));
  position: relative;
}
.empty-title {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-md);
  color: var(--color-text-2);
  letter-spacing: var(--tracking-widest);
  position: relative;
}
.empty-hint {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-xs);
  color: var(--color-text-muted);
  letter-spacing: var(--tracking-wide);
  max-width: 360px;
  line-height: var(--leading-relaxed);
  position: relative;
}

/* ============ 原札 · raw JSON ============ */
.raw-json {
  margin: 0;
  padding: var(--space-4) var(--space-5);
  background: var(--color-bg-deep);
  font-family: var(--font-mono);
  font-size: 11px;
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text-2);
  line-height: var(--leading-normal);
  overflow-x: auto;
  max-height: 480px;
  overflow-y: auto;
  box-shadow: inset 0 1px 3px rgba(0, 0, 0, 0.4);
}

/* ============ Splash · loading / error ============ */
.arv-splash {
  padding: var(--space-16) var(--space-6);
  text-align: center;
  color: var(--color-text-muted);
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: var(--space-2);
}
.splash-glyph {
  font-family: var(--font-serif-cjk);
  font-size: 40px;
  color: var(--color-gold);
  opacity: 0.7;
  line-height: 1;
  margin-bottom: var(--space-3);
  animation: emptyFloat 3s ease-in-out infinite;
}
.splash-title {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-lg);
  color: var(--color-text);
  letter-spacing: var(--tracking-widest);
}
.splash-hint {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  color: var(--color-text-muted);
  letter-spacing: var(--tracking-wide);
}
.arv-splash-err .splash-glyph { color: var(--color-blood-hover); }
.splash-retry { margin-top: var(--space-4); }

/* ============ 响应式 ============ */
@media (max-width: 1240px) {
  .ph { flex-direction: column; align-items: flex-start; gap: var(--space-3); }
  .ph-right { align-self: flex-end; }
}
@media (max-width: 1100px) {
  .kpi-row { grid-template-columns: repeat(2, 1fr); }
}
@media (max-width: 720px) {
  .kpi-row { grid-template-columns: 1fr; }
  .rank-row { grid-template-columns: 1fr auto; }
  .rank-bar-wrap { grid-column: 1 / -1; }
}
</style>
