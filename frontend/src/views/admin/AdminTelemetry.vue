<script setup>
import { ref, computed, onMounted, inject } from 'vue'
import { adminApi } from '@/api'
import { getErrorMessage, isUnauthorizedError } from '@/adminRequests'

const bus = inject('adminBus', null)
const toast = (msg, type = 'info') => bus?.showToast?.(msg, type)

const health = ref(null)
const loading = ref(true)
const refreshing = ref(false)
const err = ref(null)
const showRaw = ref(false)

async function load({ silent = false } = {}) {
  if (silent) refreshing.value = true
  else loading.value = true
  err.value = null
  try {
    const res = await adminApi.telemetry.health()
    health.value = res.data
  } catch (e) {
    if (isUnauthorizedError(e)) bus?.handleUnauthorized?.()
    err.value = getErrorMessage(e, '观测司 · 调档失败')
    if (silent) toast(err.value, 'error')
  } finally {
    loading.value = false
    refreshing.value = false
  }
}

onMounted(load)

/* ============ Derived ============ */

const runtime = computed(() => health.value?.llm_runtime || { endpoints: {}, aggregates: [] })

const endpointRows = computed(() => {
  const map = runtime.value?.endpoints || {}
  return Object.entries(map).map(([key, metrics]) => {
    const [id, ...urlParts] = key.split('|')
    const url = urlParts.join('|')
    const acquisitions = metrics.slot_acquisitions || 0
    const outbound = metrics.outbound_requests || 0
    const avgQueue = acquisitions ? (metrics.queue_wait_seconds_total || 0) / acquisitions : 0
    const avgReq = outbound ? (metrics.request_seconds_total || 0) / outbound : 0
    return {
      key,
      id: id || key,
      url,
      state: metrics.state || 'closed',
      consecutive_failures: metrics.consecutive_failures || 0,
      active_requests: metrics.active_requests || 0,
      max_active_requests: metrics.max_active_requests || 0,
      slot_acquisitions: acquisitions,
      outbound_requests: outbound,
      circuit_opened: metrics.circuit_opened || 0,
      circuit_rejected: metrics.circuit_rejected || 0,
      avg_queue_ms: avgQueue * 1000,
      avg_request_ms: avgReq * 1000,
    }
  }).sort((a, b) => a.id.localeCompare(b.id))
})

const aggregateRows = computed(() => {
  return (runtime.value?.aggregates || []).map((row) => ({
    ...row,
    http_statuses: row.http_statuses || {},
  }))
})

const kpi = computed(() => {
  const eps = endpointRows.value
  const aggs = aggregateRows.value
  const attempts = aggs.reduce((s, r) => s + (r.attempts || 0), 0)
  const successes = aggs.reduce((s, r) => s + (r.successes || 0), 0)
  const failures = aggs.reduce((s, r) => s + (r.failures || 0), 0)
  const retries = aggs.reduce((s, r) => s + (r.retries || 0), 0)
  const fallbacks = aggs.reduce((s, r) => s + (r.fallback_switches || 0), 0)
  const opened = eps.reduce((s, r) => s + (r.circuit_opened || 0), 0)
  const rejected = eps.reduce((s, r) => s + (r.circuit_rejected || 0), 0)
  const openNow = eps.filter((r) => r.state === 'open').length
  const halfOpenNow = eps.filter((r) => r.state === 'half_open').length
  return {
    attempts, successes, failures, retries, fallbacks,
    opened, rejected, openNow, halfOpenNow,
    successRate: attempts ? successes / attempts : null,
  }
})

const systemOk = computed(() => !!(health.value?.api_reachable && health.value?.db_writable))

/* ============ Format helpers ============ */

function formatUptime(sec) {
  if (!sec && sec !== 0) return '—'
  const d = Math.floor(sec / 86400)
  const h = Math.floor((sec % 86400) / 3600)
  const m = Math.floor((sec % 3600) / 60)
  if (d) return `${d}d ${h}h ${m}m`
  if (h) return `${h}h ${m}m`
  if (m) return `${m}m`
  return `${sec}s`
}

function formatDisk(mb) {
  if (!mb && mb !== 0) return { num: '—', unit: '' }
  if (mb >= 1024) return { num: (mb / 1024).toFixed(mb >= 10240 ? 0 : 1), unit: 'GiB' }
  return { num: String(mb), unit: 'MiB' }
}

function formatMs(ms) {
  if (!ms && ms !== 0) return '—'
  if (ms >= 10000) return `${(ms / 1000).toFixed(1)}s`
  if (ms >= 1000) return `${(ms / 1000).toFixed(2)}s`
  if (ms >= 100) return `${Math.round(ms)}ms`
  if (ms >= 10) return `${ms.toFixed(1)}ms`
  return `${ms.toFixed(2)}ms`
}

function formatPercent(v) {
  if (v == null) return '—'
  return `${(v * 100).toFixed(v >= 0.999 || v <= 0.001 ? 1 : 1)}%`
}

function formatCheckedAt(iso) {
  if (!iso) return '—'
  try {
    const d = new Date(iso)
    const y = d.getFullYear()
    const M = String(d.getMonth() + 1).padStart(2, '0')
    const D = String(d.getDate()).padStart(2, '0')
    const h = String(d.getHours()).padStart(2, '0')
    const m = String(d.getMinutes()).padStart(2, '0')
    const s = String(d.getSeconds()).padStart(2, '0')
    return `${y}-${M}-${D} ${h}:${m}:${s}`
  } catch { return iso }
}

function shortGameId(id) {
  if (!id) return ''
  const parts = String(id).split('_')
  const tail = parts[parts.length - 1]
  return tail && tail.length >= 6 ? tail : String(id).slice(-8)
}

function circuitLabel(state) {
  return { closed: '通', open: '断', half_open: '试探' }[state] || state
}

function circuitTone(state) {
  return {
    closed: 'st-ok',
    open: 'st-err',
    half_open: 'st-warn',
  }[state] || 'st-off'
}

function successTone(rate) {
  if (rate == null) return 'tag-muted'
  if (rate >= 0.95) return 'tag-gold'
  if (rate >= 0.80) return 'tag-warn'
  return 'tag-danger'
}

function statusChipTone(code) {
  const num = Number(code)
  if (!num) return 'chip-muted'
  if (num >= 500) return 'chip-err'
  if (num >= 400) return 'chip-warn'
  if (num >= 200 && num < 300) return 'chip-ok'
  return 'chip-muted'
}

const disk = computed(() => formatDisk(health.value?.disk_free_mb))
</script>

<template>
  <div class="tel" v-if="!loading || health">

    <!-- ============ Page header ============ -->
    <header class="ph">
      <div class="ph-left">
        <h1 class="ph-title">观测司</h1>
        <p class="ph-sub">系统健康 · LLM 韧性 · 请求账房 · 事故回溯</p>
      </div>
      <div class="ph-right">
        <span v-if="health?.checked_at" class="ph-meta" :title="health.checked_at">
          <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5"><circle cx="10" cy="10" r="7"/><path d="M10 5v5l3 2"/></svg>
          {{ formatCheckedAt(health.checked_at) }}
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
          <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M2 12h3l2-6 3 12 2-9 2 4h4"/></svg>
        </div>
        <div class="kpi-body">
          <div class="kpi-label">系统状态</div>
          <div class="kpi-value">
            <span class="kpi-num">{{ systemOk ? '正常' : '离线' }}</span>
            <span class="kpi-status" :class="{ 'is-ok': systemOk, 'is-warn': !systemOk }">
              <span class="dot" aria-hidden="true"></span>
              API {{ health?.api_reachable ? '通' : '断' }} · DB {{ health?.db_writable ? '可写' : '不通' }}
            </span>
          </div>
          <div class="kpi-hint">运行 {{ formatUptime(health?.uptime_seconds) }}</div>
        </div>
      </div>

      <div class="kpi">
        <div class="kpi-icon" aria-hidden="true">
          <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5"><ellipse cx="10" cy="5" rx="6" ry="2"/><path d="M4 5v10c0 1.1 2.7 2 6 2s6-.9 6-2V5"/><path d="M4 10c0 1.1 2.7 2 6 2s6-.9 6-2"/></svg>
        </div>
        <div class="kpi-body">
          <div class="kpi-label">磁盘空闲</div>
          <div class="kpi-value">
            <span class="kpi-num">{{ disk.num }}</span>
            <span class="kpi-unit">{{ disk.unit }}</span>
          </div>
          <div class="kpi-hint">数据卷可用</div>
        </div>
      </div>

      <div class="kpi">
        <div class="kpi-icon" aria-hidden="true">
          <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M3 17V9m4 8V5m4 12v-6m4 6V8"/><path d="M2 17h16"/></svg>
        </div>
        <div class="kpi-body">
          <div class="kpi-label">LLM 请求</div>
          <div class="kpi-value">
            <span class="kpi-num">{{ kpi.attempts.toLocaleString() }}</span>
            <span class="kpi-unit">次尝试</span>
          </div>
          <div class="kpi-hint">
            成功率 {{ formatPercent(kpi.successRate) }}
            <span v-if="kpi.retries"> · 重试 {{ kpi.retries }}</span>
            <span v-if="kpi.fallbacks"> · 备切 {{ kpi.fallbacks }}</span>
          </div>
        </div>
      </div>

      <div class="kpi">
        <div class="kpi-icon" aria-hidden="true">
          <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M10 2 3 6v5c0 3.4 2.8 6.4 7 8 4.2-1.6 7-4.6 7-8V6l-7-4Z"/><path d="M10 8v4M10 15v.01"/></svg>
        </div>
        <div class="kpi-body">
          <div class="kpi-label">熔断动作</div>
          <div class="kpi-value">
            <span class="kpi-num">{{ kpi.opened }}</span>
            <span class="kpi-unit">次触发</span>
          </div>
          <div class="kpi-hint">
            当下 {{ kpi.openNow }} 断
            <span v-if="kpi.halfOpenNow"> · {{ kpi.halfOpenNow }} 试探</span>
            <span v-if="kpi.rejected"> · 拒单 {{ kpi.rejected }}</span>
          </div>
        </div>
      </div>

    </div>

    <!-- ============ § 气象台 · 系统健康 ============ -->
    <section class="panel">
      <div class="panel-head">
        <h2 class="panel-title">气象台</h2>
        <span class="panel-hint">API · DB · 磁盘 · 运行时长 · 采样时刻</span>
      </div>
      <div class="mini-grid">
        <div class="mini-cell">
          <span class="mini-k">API 可达</span>
          <span class="mini-v" :class="{ 'is-off': !health?.api_reachable }">
            {{ health?.api_reachable ? '通' : '断' }}
          </span>
        </div>
        <div class="mini-cell">
          <span class="mini-k">DB 可写</span>
          <span class="mini-v" :class="{ 'is-off': !health?.db_writable }">
            {{ health?.db_writable ? '可写' : '不通' }}
          </span>
        </div>
        <div class="mini-cell">
          <span class="mini-k">磁盘空闲</span>
          <span class="mini-v">{{ disk.num }}<span class="mini-u">{{ disk.unit }}</span></span>
        </div>
        <div class="mini-cell">
          <span class="mini-k">运行时长</span>
          <span class="mini-v">{{ formatUptime(health?.uptime_seconds) }}</span>
        </div>
        <div class="mini-cell mini-cell-wide">
          <span class="mini-k">采样时刻</span>
          <span class="mini-v mini-v-ts">
            <code>{{ formatCheckedAt(health?.checked_at) }}</code>
            <span v-if="health?.checked_at" class="mini-u">·  UTC 对齐后端</span>
          </span>
        </div>
      </div>
    </section>

    <!-- ============ § 端点烽火 · LLM Endpoints ============ -->
    <section class="panel">
      <div class="panel-head">
        <h2 class="panel-title">端点烽火</h2>
        <span class="panel-count">
          {{ endpointRows.length }} 端 · 通 {{ endpointRows.length - kpi.openNow - kpi.halfOpenNow }}
          <span v-if="kpi.openNow"> · 断 {{ kpi.openNow }}</span>
          <span v-if="kpi.halfOpenNow"> · 试探 {{ kpi.halfOpenNow }}</span>
        </span>
      </div>

      <div class="tbl-wrap">
        <table class="tbl" v-if="endpointRows.length">
          <thead>
            <tr>
              <th>端点</th>
              <th class="th-st">熔断</th>
              <th class="th-num">在途</th>
              <th class="th-num">队均</th>
              <th class="th-num">请求均</th>
              <th class="th-num">出站</th>
              <th class="th-num">开熔</th>
              <th class="th-num">拒单</th>
              <th class="th-num">连败</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="ep in endpointRows" :key="ep.key">
              <td class="td-name">
                <div class="td-endpoint">
                  <code class="ep-id">{{ ep.id }}</code>
                  <code v-if="ep.url" class="ep-url" :title="ep.url">{{ ep.url }}</code>
                </div>
              </td>
              <td class="td-st">
                <span class="st" :class="circuitTone(ep.state)">
                  <span class="dot"></span>
                  {{ circuitLabel(ep.state) }}
                </span>
              </td>
              <td class="td-num">
                <code>{{ ep.active_requests }}<span class="td-unit">/{{ ep.max_active_requests || '—' }}</span></code>
              </td>
              <td class="td-num"><code>{{ formatMs(ep.avg_queue_ms) }}</code></td>
              <td class="td-num"><code>{{ formatMs(ep.avg_request_ms) }}</code></td>
              <td class="td-num"><code>{{ ep.outbound_requests }}</code></td>
              <td class="td-num"><code :class="{ 'is-alert': ep.circuit_opened }">{{ ep.circuit_opened }}</code></td>
              <td class="td-num"><code :class="{ 'is-alert': ep.circuit_rejected }">{{ ep.circuit_rejected }}</code></td>
              <td class="td-num"><code :class="{ 'is-alert': ep.consecutive_failures }">{{ ep.consecutive_failures }}</code></td>
            </tr>
          </tbody>
        </table>

        <div v-else class="empty">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.2" class="empty-glyph">
            <path d="M4 20 L10 4 L14 14 L18 8 L20 20 Z"/>
            <path d="M4 20h16"/>
          </svg>
          <div class="empty-title">烽火未起</div>
          <div class="empty-hint">端点尚未被 LLM runtime 点召 · 待首次出站后自动登册。</div>
        </div>
      </div>
    </section>

    <!-- ============ § 请求账房 · Aggregate metrics ============ -->
    <section class="panel">
      <div class="panel-head">
        <h2 class="panel-title">请求账房</h2>
        <span class="panel-count">
          {{ aggregateRows.length }} 组 · {{ kpi.attempts.toLocaleString() }} 试
          <span v-if="kpi.successRate != null"> · 均成 {{ formatPercent(kpi.successRate) }}</span>
        </span>
      </div>

      <div class="tbl-wrap">
        <table class="tbl" v-if="aggregateRows.length">
          <thead>
            <tr>
              <th>端点 · 模型 · 命名空间</th>
              <th class="th-num">尝试</th>
              <th class="th-tag">成功率</th>
              <th class="th-num">成 / 败</th>
              <th class="th-num">重试</th>
              <th class="th-num">备切</th>
              <th class="th-num">拒单</th>
              <th>HTTP 分布</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(row, i) in aggregateRows" :key="row.endpoint_id + '|' + row.model + '|' + row.cache_namespace + '|' + i">
              <td class="td-name">
                <div class="td-agg">
                  <code class="agg-ep">{{ row.endpoint_id }}</code>
                  <span class="agg-slash">·</span>
                  <code class="agg-model">{{ row.model }}</code>
                  <span class="agg-slash">·</span>
                  <code class="agg-ns">{{ row.cache_namespace || '—' }}</code>
                </div>
              </td>
              <td class="td-num"><code>{{ (row.attempts || 0).toLocaleString() }}</code></td>
              <td>
                <span class="tag" :class="successTone(row.success_rate)">
                  {{ formatPercent(row.success_rate) }}
                </span>
              </td>
              <td class="td-num">
                <code class="td-splits">
                  <span class="split-ok">{{ row.successes || 0 }}</span>
                  <span class="split-sep">/</span>
                  <span class="split-err" :class="{ 'is-alert': row.failures }">{{ row.failures || 0 }}</span>
                </code>
              </td>
              <td class="td-num"><code :class="{ 'is-alert': row.retries }">{{ row.retries || 0 }}</code></td>
              <td class="td-num"><code :class="{ 'is-alert': row.fallback_switches }">{{ row.fallback_switches || 0 }}</code></td>
              <td class="td-num"><code :class="{ 'is-alert': row.circuit_rejections }">{{ row.circuit_rejections || 0 }}</code></td>
              <td>
                <div class="chips">
                  <span
                    v-for="(count, code) in row.http_statuses"
                    :key="code"
                    class="chip"
                    :class="statusChipTone(code)">
                    <code class="chip-k">{{ code }}</code>
                    <span class="chip-v">{{ count }}</span>
                  </span>
                  <span v-if="!Object.keys(row.http_statuses).length" class="td-muted">—</span>
                </div>
              </td>
            </tr>
          </tbody>
        </table>

        <div v-else class="empty">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.2" class="empty-glyph">
            <rect x="4" y="4" width="16" height="16" rx="1"/>
            <path d="M4 9h16M9 4v16"/>
          </svg>
          <div class="empty-title">账房尚清</div>
          <div class="empty-hint">尚无 LLM 出币记录 · 首局开场后按端点 / 模型 / 命名空间聚合入账。</div>
        </div>
      </div>
    </section>

    <!-- ============ § 最近事故 · last_error ============ -->
    <section class="panel">
      <div class="panel-head">
        <h2 class="panel-title">最近事故</h2>
        <span class="panel-hint">
          <code>llm_failure</code> 或 <code>error</code> 类日志 · 取最新一条
        </span>
      </div>

      <div class="err-body" v-if="health?.last_error">
        <div class="err-head-row">
          <span class="tag tag-danger">{{ health.last_error.type }}</span>
          <span v-if="health.last_error.seat != null" class="tag tag-muted">座位 {{ health.last_error.seat }}</span>
          <span v-if="health.last_error.game_id" class="err-game" :title="health.last_error.game_id">
            <code>game {{ shortGameId(health.last_error.game_id) }}</code>
          </span>
          <span v-if="health.last_error.timestamp" class="err-time">
            <code>{{ formatCheckedAt(health.last_error.timestamp) }}</code>
          </span>
        </div>
        <p v-if="health.last_error.content" class="err-content">{{ health.last_error.content }}</p>
        <details v-if="health.last_error.meta && Object.keys(health.last_error.meta).length" class="err-meta">
          <summary>元数据 <span class="fh-inline">{{ Object.keys(health.last_error.meta).length }} 键</span></summary>
          <pre class="err-json">{{ JSON.stringify(health.last_error.meta, null, 2) }}</pre>
        </details>
      </div>

      <div v-else class="empty empty-sm">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.2" class="empty-glyph">
          <circle cx="12" cy="12" r="8"/>
          <path d="M8 12l3 3 5-6"/>
        </svg>
        <div class="empty-title">案卷无失</div>
        <div class="empty-hint">近期无 <code>llm_failure</code> / <code>error</code> 日志。</div>
      </div>
    </section>

    <!-- ============ § 原札 · raw JSON ============ -->
    <section class="panel panel-raw">
      <div class="panel-head">
        <h2 class="panel-title">原札</h2>
        <span class="panel-hint">
          <code>GET</code> <code>/api/admin/telemetry/health</code>
        </span>
        <div class="panel-actions">
          <button class="btn btn-ghost btn-sm" @click="showRaw = !showRaw">
            {{ showRaw ? '合' : '展' }}
          </button>
        </div>
      </div>
      <pre v-if="showRaw" class="raw-json">{{ JSON.stringify(health, null, 2) }}</pre>
    </section>

  </div>

  <!-- ============ Loading / Error ============ -->
  <div v-else-if="loading" class="tel-splash">
    <div class="splash-glyph" aria-hidden="true">✦</div>
    <div class="splash-title">调 档 中</div>
    <div class="splash-hint">观测司 · 拾取 LLM runtime 与仓储心跳</div>
  </div>
  <div v-else-if="err" class="tel-splash tel-splash-err">
    <div class="splash-glyph" aria-hidden="true">!</div>
    <div class="splash-title">调档失败</div>
    <div class="splash-hint">{{ err }}</div>
    <button class="btn btn-ghost btn-sm splash-retry" @click="load()">重试</button>
  </div>
</template>

<style scoped>
.tel { display: flex; flex-direction: column; gap: var(--space-6); min-width: 0; }

/* ============ 出场动画 · panels/kpis 交错 fade-in ============ */
@keyframes fadeInUp {
  from { opacity: 0; transform: translateY(8px); }
  to   { opacity: 1; transform: translateY(0); }
}
@keyframes iconGlow {
  0%, 100% { box-shadow: 0 0 0 rgba(201, 162, 74, 0.0), inset 0 1px 0 rgba(255, 255, 255, 0.03); }
  50%      { box-shadow: 0 0 20px rgba(201, 162, 74, 0.15), inset 0 1px 0 rgba(255, 255, 255, 0.05); }
}
.tel > * { animation: fadeInUp 500ms cubic-bezier(0.22, 1, 0.36, 1) both; }
.tel > *:nth-child(1) { animation-delay: 0ms; }
.tel > *:nth-child(2) { animation-delay: 60ms; }
.tel > *:nth-child(3) { animation-delay: 120ms; }
.tel > *:nth-child(4) { animation-delay: 180ms; }
.tel > *:nth-child(5) { animation-delay: 240ms; }
.tel > *:nth-child(6) { animation-delay: 300ms; }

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
  top: 0;
  left: 0;
  right: 0;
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
.kpi-status.is-warn { color: var(--color-blood-hover); }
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
  top: 0;
  left: 0;
  right: 0;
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
  left: 0;
  top: 50%;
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
.panel-actions { margin-left: auto; display: inline-flex; gap: var(--space-2); }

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
.btn svg { width: 14px; height: 14px; transition: transform var(--duration-fast) var(--ease-out); }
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

/* ============ Mini grid · 系统健康 ============ */
.mini-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
  gap: var(--space-4);
  padding: var(--space-5);
}
.mini-cell-wide { grid-column: span 2; min-width: 0; }
.mini-cell {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: var(--space-4);
  background: linear-gradient(180deg, rgba(0, 0, 0, 0.22), rgba(0, 0, 0, 0.08));
  border-radius: 6px;
  box-shadow:
    inset 0 1px 3px rgba(0, 0, 0, 0.4),
    inset 0 0 0 1px rgba(255, 255, 255, 0.02);
  transition: box-shadow var(--duration-normal) var(--ease-out);
}
.mini-cell:hover {
  box-shadow:
    inset 0 1px 3px rgba(0, 0, 0, 0.4),
    inset 0 0 0 1px rgba(201, 162, 74, 0.15);
}
.mini-k {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-xl);
  color: var(--color-text-muted);
  text-transform: uppercase;
}
.mini-v {
  font-family: var(--font-serif-latin);
  font-weight: 500;
  font-size: 22px;
  color: var(--color-gold);
  display: inline-flex;
  align-items: baseline;
  gap: 4px;
  letter-spacing: -0.01em;
  font-feature-settings: 'tnum' on, 'lnum' on;
  text-shadow: 0 0 12px rgba(201, 162, 74, 0.2);
}
.mini-v.is-off { color: var(--color-blood-hover); text-shadow: 0 0 12px rgba(139, 30, 26, 0.2); }
.mini-v-ts {
  font-family: var(--font-mono);
  font-size: var(--text-sm);
  letter-spacing: var(--tracking-mono-sm);
  text-shadow: none;
}
.mini-v-ts code { color: var(--color-gold); }
.mini-u {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-xs);
  color: var(--color-text-muted);
  font-weight: normal;
  text-shadow: none;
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
  left: 0;
  right: 0;
  bottom: 0;
  height: 1px;
  background: linear-gradient(90deg,
    transparent,
    rgba(201, 162, 74, 0.14) 12%,
    rgba(201, 162, 74, 0.14) 88%,
    transparent);
}
.tbl thead th.th-num { text-align: right; }
.tbl thead th.th-st { width: 88px; }
.tbl thead th.th-tag { width: 96px; }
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

.td-num { text-align: right; }
.td-num code {
  font-family: var(--font-mono);
  font-size: var(--text-xs);
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-gold);
  font-feature-settings: 'tnum' on, 'lnum' on;
}
.td-num code.is-alert {
  color: var(--color-blood-hover);
}
.td-unit {
  color: var(--color-text-muted);
  margin-left: 2px;
  font-weight: normal;
}
.td-muted { color: var(--color-text-dim); font-family: var(--font-mono); font-size: 10px; }

.td-splits { display: inline-flex; align-items: baseline; gap: 4px; }
.split-ok { color: var(--color-gold); }
.split-sep { color: var(--color-border-strong); }
.split-err { color: var(--color-text-muted); }
.split-err.is-alert { color: var(--color-blood-hover); }

/* endpoint cell */
.td-endpoint { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
.ep-id {
  font-family: var(--font-mono);
  font-size: var(--text-xs);
  color: var(--color-text);
  letter-spacing: var(--tracking-mono-sm);
}
.ep-url {
  font-family: var(--font-mono);
  font-size: 10px;
  color: var(--color-text-dim);
  letter-spacing: var(--tracking-mono-sm);
  max-width: 340px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

/* aggregate cell */
.td-agg {
  display: inline-flex;
  align-items: baseline;
  gap: 6px;
  flex-wrap: wrap;
}
.td-agg code {
  font-family: var(--font-mono);
  font-size: var(--text-xs);
  letter-spacing: var(--tracking-mono-sm);
}
.agg-ep { color: var(--color-text-2); }
.agg-model { color: var(--color-text); }
.agg-ns { color: var(--color-text-muted); }
.agg-slash { color: var(--color-border-strong); font-family: var(--font-mono); font-size: 10px; }

/* ============ Status pills · st-ok / st-err / st-warn / st-off ============ */
@keyframes dotPulse {
  0%, 100% { box-shadow: 0 0 0 0 currentColor; opacity: 1; }
  50%      { box-shadow: 0 0 0 3px transparent; opacity: 0.55; }
}
.st {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 3px 10px;
  border-radius: 100px;
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-sm);
  white-space: nowrap;
  transition: box-shadow var(--duration-normal) var(--ease-out);
}
.st .dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: currentColor;
  box-shadow: 0 0 6px currentColor;
}
.st-ok {
  color: var(--color-gold);
  background: linear-gradient(180deg, rgba(201, 162, 74, 0.14), rgba(201, 162, 74, 0.06));
  box-shadow: inset 0 0 0 1px rgba(201, 162, 74, 0.25);
}
.st-ok .dot { animation: dotPulse 2s ease-in-out infinite; }
.st-warn {
  color: #d4a44a;
  background: linear-gradient(180deg, rgba(212, 164, 74, 0.14), rgba(212, 164, 74, 0.06));
  box-shadow: inset 0 0 0 1px rgba(212, 164, 74, 0.3);
}
.st-warn .dot { animation: dotPulse 1.4s ease-in-out infinite; }
.st-err {
  color: var(--color-blood-hover);
  background: linear-gradient(180deg, rgba(139, 30, 26, 0.18), rgba(139, 30, 26, 0.08));
  box-shadow: inset 0 0 0 1px rgba(139, 30, 26, 0.4);
}
.st-err .dot { animation: dotPulse 1s ease-in-out infinite; }
.st-off {
  color: var(--color-text-muted);
  background: rgba(255, 255, 255, 0.02);
  box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.06);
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

/* ============ HTTP status chips ============ */
.chips {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  align-items: center;
}
.chip {
  display: inline-flex;
  align-items: baseline;
  gap: 4px;
  padding: 2px 6px;
  border-radius: 3px;
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-sm);
  line-height: 1.4;
}
.chip-k { font-weight: 600; }
.chip-v { color: currentColor; opacity: 0.75; }
.chip-ok {
  color: var(--color-gold);
  background: linear-gradient(180deg, rgba(201, 162, 74, 0.12), rgba(201, 162, 74, 0.04));
  box-shadow: inset 0 0 0 1px rgba(201, 162, 74, 0.2);
}
.chip-warn {
  color: #d4a44a;
  background: linear-gradient(180deg, rgba(212, 164, 74, 0.12), rgba(212, 164, 74, 0.04));
  box-shadow: inset 0 0 0 1px rgba(212, 164, 74, 0.24);
}
.chip-err {
  color: var(--color-blood-hover);
  background: linear-gradient(180deg, rgba(139, 30, 26, 0.16), rgba(139, 30, 26, 0.05));
  box-shadow: inset 0 0 0 1px rgba(139, 30, 26, 0.35);
}
.chip-muted {
  color: var(--color-text-muted);
  background: rgba(255, 255, 255, 0.03);
  box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.05);
}

/* ============ 事故簿 · last_error body ============ */
.err-body {
  padding: var(--space-5);
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
}
.err-head-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-2);
}
.err-game code, .err-time code {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text-muted);
  padding: 2px 6px;
  background: rgba(201, 162, 74, 0.04);
  border-radius: 3px;
}
.err-time { margin-left: auto; }
.err-time code { color: var(--color-gold-dim); }
.err-content {
  margin: 0;
  padding: var(--space-3) var(--space-4);
  background: linear-gradient(180deg, rgba(139, 30, 26, 0.06), rgba(139, 30, 26, 0.015));
  box-shadow: inset 0 0 0 1px rgba(139, 30, 26, 0.18);
  border-radius: 4px;
  font-family: var(--font-mono);
  font-size: var(--text-xs);
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text);
  line-height: var(--leading-relaxed);
  word-break: break-word;
  white-space: pre-wrap;
}
.err-meta summary {
  cursor: pointer;
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-md);
  color: var(--color-text-muted);
  text-transform: uppercase;
  padding: 4px 0;
  user-select: none;
}
.err-meta summary:hover { color: var(--color-gold); }
.err-meta summary::marker { color: var(--color-gold-dim); }
.err-meta .fh-inline {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-xs);
  color: var(--color-text-dim);
  letter-spacing: var(--tracking-wide);
  text-transform: none;
  margin-left: 6px;
}
.err-json {
  margin: var(--space-2) 0 0;
  padding: var(--space-3);
  background: var(--color-bg-deep);
  border-radius: 4px;
  font-family: var(--font-mono);
  font-size: 11px;
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text-2);
  overflow-x: auto;
  line-height: var(--leading-normal);
  box-shadow: inset 0 1px 3px rgba(0, 0, 0, 0.4);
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
  top: 50%;
  left: 50%;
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
.empty-hint code {
  font-family: var(--font-mono);
  font-size: 10px;
  color: var(--color-gold-dim);
  padding: 1px 4px;
  background: rgba(201, 162, 74, 0.06);
  border-radius: 2px;
}

/* ============ 原札 · raw JSON ============ */
.panel-raw .panel-hint code {
  font-family: var(--font-mono);
  font-size: 10px;
  color: var(--color-gold-dim);
  padding: 1px 4px;
  background: rgba(201, 162, 74, 0.05);
  border-radius: 2px;
}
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
.tel-splash {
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
.tel-splash-err .splash-glyph { color: var(--color-blood-hover); }
.splash-retry { margin-top: var(--space-4); }

/* ============ 响应式 ============ */
@media (max-width: 1240px) {
  .ph { flex-direction: column; align-items: flex-start; gap: var(--space-3); }
  .ph-right { align-self: flex-end; }
}
@media (max-width: 1100px) {
  .kpi-row { grid-template-columns: repeat(2, 1fr); }
  .mini-cell-wide { grid-column: span 1; }
  .ep-url { max-width: 220px; }
}
@media (max-width: 720px) {
  .kpi-row { grid-template-columns: 1fr; }
  .mini-grid { grid-template-columns: 1fr; }
}
</style>
