<script setup>
import { ref, computed, onMounted, inject } from 'vue'
import { adminApi } from '@/api'
import { getErrorMessage, isUnauthorizedError } from '@/adminRequests'

const bus = inject('adminBus', null)
const toast = (msg, type = 'info') => bus?.showToast?.(msg, type)

const rules = ref(null)
const presets = ref([])
const loading = ref(true)
const refreshing = ref(false)
const err = ref(null)
const showRaw = ref(false)

async function load({ silent = false } = {}) {
  if (silent) refreshing.value = true
  else loading.value = true
  err.value = null
  try {
    const [rRes, pRes] = await Promise.all([
      adminApi.rules.get(),
      adminApi.rules.listPresets(),
    ])
    rules.value = rRes.data
    presets.value = Array.isArray(pRes.data) ? pRes.data : []
  } catch (e) {
    if (isUnauthorizedError(e)) bus?.handleUnauthorized?.()
    err.value = getErrorMessage(e, '规则司 · 调档失败')
    if (silent) toast(err.value, 'error')
  } finally {
    loading.value = false
    refreshing.value = false
  }
}

onMounted(load)

/* ============ Derived ============ */

const defaults = computed(() => rules.value?.defaults || {})
const firstNight = computed(() => rules.value?.first_night || {})
const vote = computed(() => rules.value?.vote || {})
const beautyChainCauses = computed(() => rules.value?.beauty_chain_causes || [])
const wolfKingShootCauses = computed(() => rules.value?.wolf_king_shoot_causes || [])
const elderPowersLostCauses = computed(() => rules.value?.elder_powers_lost_causes || [])
const wolfExplode = computed(() => rules.value?.wolf_explode ?? true)
const presetsEditable = computed(() => rules.value?.presets_editable ?? true)
const updatedAt = computed(() => rules.value?.updated_at || null)

const presetsCount = computed(() => presets.value.length)
const builtinCount = computed(() => presets.value.filter(p => p.builtin).length)

/* ============ Format helpers ============ */

function formatDuration(sec) {
  if (!sec && sec !== 0) return '—'
  const s = Number(sec)
  if (s >= 60) {
    const m = Math.floor(s / 60)
    const r = s % 60
    return r ? `${m}m ${r}s` : `${m}m`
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

function boolLabel(v) { return v ? '开' : '关' }
function boolTone(v) { return v ? 'is-ok' : 'is-off' }

/* 中文 label 映射, 后端返回英文 enum, 前端把常见值翻成人话 */
const TIE_RESOLUTION_LABELS = {
  scapegoat_or_skip: '有替罪羊则替 · 否则跳过',
  scapegoat: '强制替罪羊',
  skip: '直接跳过',
  revote: '重投',
}

const CAUSE_LABELS = {
  vote: '投票',
  hunter_shot: '猎人射',
  wolf_king_shot: '狼王射',
  wolf_kill: '狼刀',
  poison: '毒药',
  white_wolf_explode: '白狼自爆',
  scapegoat: '替罪羊',
  super_saint: '超级白痴',
}
function causeLabel(code) { return CAUSE_LABELS[code] || code }

/* 角色 code 简称, 用来渲染 preset role_config chip */
const ROLE_LABELS = {
  WOLF: '狼', WOLF_KING: '狼王', WHITE_WOLF: '白狼', WOLF_BEAUTY: '狼美',
  SEER: '预', WITCH: '女', GUARD: '守', HUNTER: '猎',
  CUPID: '丘', ELDER: '长', SCAPEGOAT: '替', ANGEL: '天',
  FOX: '狐', IDIOT: '痴', SUPER_SAINT: '圣',
  WILD_CHILD: '孩', KNIGHT: '骑',
  VILLAGER: '民',
}
function roleShort(code) { return ROLE_LABELS[code] || code }
</script>

<template>
  <div class="rul" v-if="!loading || rules">

    <!-- ============ Page header ============ -->
    <header class="ph">
      <div class="ph-left">
        <h1 class="ph-title">规则司</h1>
        <p class="ph-sub">默认桌型 · 首夜投票 · 死亡链因 · 预设库</p>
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
            <circle cx="7" cy="7" r="2.5"/>
            <path d="M2.5 16c0-2.5 2-4.5 4.5-4.5s4.5 2 4.5 4.5"/>
            <circle cx="13.5" cy="8" r="2"/>
            <path d="M13 12.5c2 0 4 1.4 4 3.5"/>
          </svg>
        </div>
        <div class="kpi-body">
          <div class="kpi-label">默认桌型</div>
          <div class="kpi-value">
            <span class="kpi-num">{{ defaults.total_players ?? '—' }}</span>
            <span class="kpi-unit">人</span>
            <span class="kpi-slash">·</span>
            <span class="kpi-num kpi-num-sm">{{ defaults.num_wolves ?? '—' }}</span>
            <span class="kpi-unit">狼</span>
          </div>
          <div class="kpi-hint">未指定 preset 时默认板子</div>
        </div>
      </div>

      <div class="kpi">
        <div class="kpi-icon" aria-hidden="true">
          <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5"><circle cx="10" cy="10" r="7"/><path d="M10 5v5l3 2"/></svg>
        </div>
        <div class="kpi-body">
          <div class="kpi-label">真人超时</div>
          <div class="kpi-value">
            <span class="kpi-num">{{ formatDuration(defaults.human_action_timeout) }}</span>
          </div>
          <div class="kpi-hint">
            AI 上限 {{ formatDuration(defaults.ai_action_timeout_upper) }}
          </div>
        </div>
      </div>

      <div class="kpi">
        <div class="kpi-icon" aria-hidden="true">
          <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5">
            <rect x="2.5" y="4" width="15" height="3.5" rx="0.5"/>
            <path d="M4 7.5v9h12v-9"/>
            <path d="M8 11h4"/>
          </svg>
        </div>
        <div class="kpi-body">
          <div class="kpi-label">预设库</div>
          <div class="kpi-value">
            <span class="kpi-num">{{ presetsCount }}</span>
            <span class="kpi-unit">条</span>
          </div>
          <div class="kpi-hint">
            内建 {{ builtinCount }}
            <span v-if="presetsCount - builtinCount"> · 自定义 {{ presetsCount - builtinCount }}</span>
          </div>
        </div>
      </div>

      <div class="kpi">
        <div class="kpi-icon" aria-hidden="true">
          <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5">
            <path d="M10 2.5 4 5v5c0 3.6 2.5 6.6 6 7.5 3.5-.9 6-3.9 6-7.5V5l-6-2.5Z"/>
            <path d="m7.5 10 2 2 3.5-4"/>
          </svg>
        </div>
        <div class="kpi-body">
          <div class="kpi-label">全局开关</div>
          <div class="kpi-value kpi-value-switches">
            <span class="kpi-status" :class="boolTone(wolfExplode)">
              <span class="dot" aria-hidden="true"></span>
              狼自爆 · {{ boolLabel(wolfExplode) }}
            </span>
            <span class="kpi-status" :class="boolTone(presetsEditable)">
              <span class="dot" aria-hidden="true"></span>
              预设可编 · {{ boolLabel(presetsEditable) }}
            </span>
          </div>
          <div class="kpi-hint">全局行为总闸</div>
        </div>
      </div>

    </div>

    <!-- ============ § 默认参数 · defaults + first_night + vote ============ -->
    <section class="panel">
      <div class="panel-head">
        <h2 class="panel-title">默认参数</h2>
        <span class="panel-hint">defaults · first_night · vote</span>
      </div>

      <div class="panel-body">
        <div class="param-group">
          <div class="pg-title">桌型 & 超时</div>
          <div class="param-grid">
            <div class="param-cell">
              <span class="param-k">total_players</span>
              <span class="param-v"><code>{{ defaults.total_players ?? '—' }}</code></span>
            </div>
            <div class="param-cell">
              <span class="param-k">num_wolves</span>
              <span class="param-v"><code>{{ defaults.num_wolves ?? '—' }}</code></span>
            </div>
            <div class="param-cell">
              <span class="param-k">human_action_timeout</span>
              <span class="param-v"><code>{{ defaults.human_action_timeout ?? '—' }}<span class="param-unit">s</span></code></span>
            </div>
            <div class="param-cell">
              <span class="param-k">ai_action_timeout_upper</span>
              <span class="param-v"><code>{{ defaults.ai_action_timeout_upper ?? '—' }}<span class="param-unit">s</span></code></span>
            </div>
          </div>
        </div>

        <div class="param-group">
          <div class="pg-title">首夜</div>
          <div class="param-grid">
            <div class="param-cell">
              <span class="param-k">protect_all</span>
              <span class="param-v">
                <span class="st" :class="firstNight.protect_all ? 'st-ok' : 'st-off'">
                  <span class="dot"></span>{{ boolLabel(firstNight.protect_all) }}
                </span>
              </span>
            </div>
            <div class="param-cell">
              <span class="param-k">angel_can_win</span>
              <span class="param-v">
                <span class="st" :class="firstNight.angel_can_win ? 'st-ok' : 'st-off'">
                  <span class="dot"></span>{{ boolLabel(firstNight.angel_can_win) }}
                </span>
              </span>
            </div>
          </div>
        </div>

        <div class="param-group">
          <div class="pg-title">投票</div>
          <div class="param-grid">
            <div class="param-cell">
              <span class="param-k">tie_resolution</span>
              <span class="param-v">
                <code>{{ vote.tie_resolution || '—' }}</code>
                <span class="param-hint" v-if="TIE_RESOLUTION_LABELS[vote.tie_resolution]">
                  {{ TIE_RESOLUTION_LABELS[vote.tie_resolution] }}
                </span>
              </span>
            </div>
            <div class="param-cell">
              <span class="param-k">allow_abstain</span>
              <span class="param-v">
                <span class="st" :class="vote.allow_abstain ? 'st-ok' : 'st-off'">
                  <span class="dot"></span>{{ boolLabel(vote.allow_abstain) }}
                </span>
              </span>
            </div>
            <div class="param-cell">
              <span class="param-k">revote_max_rounds</span>
              <span class="param-v"><code>{{ vote.revote_max_rounds ?? '—' }}<span class="param-unit">轮</span></code></span>
            </div>
          </div>
        </div>
      </div>
    </section>

    <!-- ============ § 死亡链因 · causes ============ -->
    <section class="panel">
      <div class="panel-head">
        <h2 class="panel-title">死亡链因</h2>
        <span class="panel-hint">触发情侣殉葬 / 狼王开枪 / 长老失能的死因白名单</span>
      </div>

      <div class="panel-body causes-body">
        <div class="cause-row">
          <div class="cause-k">
            <span class="cause-label">美人殉葬</span>
            <code class="cause-code">beauty_chain_causes</code>
          </div>
          <div class="cause-chips">
            <span v-for="c in beautyChainCauses" :key="c" class="tag tag-danger cause-chip">
              {{ causeLabel(c) }}
              <code class="cause-chip-code">{{ c }}</code>
            </span>
            <span v-if="!beautyChainCauses.length" class="td-muted">无</span>
          </div>
        </div>

        <div class="cause-row">
          <div class="cause-k">
            <span class="cause-label">狼王开枪</span>
            <code class="cause-code">wolf_king_shoot_causes</code>
          </div>
          <div class="cause-chips">
            <span v-for="c in wolfKingShootCauses" :key="c" class="tag tag-warn cause-chip">
              {{ causeLabel(c) }}
              <code class="cause-chip-code">{{ c }}</code>
            </span>
            <span v-if="!wolfKingShootCauses.length" class="td-muted">无</span>
          </div>
        </div>

        <div class="cause-row">
          <div class="cause-k">
            <span class="cause-label">长老失能</span>
            <code class="cause-code">elder_powers_lost_causes</code>
          </div>
          <div class="cause-chips">
            <span v-for="c in elderPowersLostCauses" :key="c" class="tag tag-gold cause-chip">
              {{ causeLabel(c) }}
              <code class="cause-chip-code">{{ c }}</code>
            </span>
            <span v-if="!elderPowersLostCauses.length" class="td-muted">无</span>
          </div>
        </div>
      </div>
    </section>

    <!-- ============ § 对局预设 · presets ============ -->
    <section class="panel">
      <div class="panel-head">
        <h2 class="panel-title">对局预设</h2>
        <span class="panel-count">
          {{ presetsCount }} 条 · 内建 {{ builtinCount }}
          <span v-if="presetsCount - builtinCount"> · 自定义 {{ presetsCount - builtinCount }}</span>
        </span>
      </div>

      <div class="preset-list" v-if="presetsCount">
        <div v-for="p in presets" :key="p.id" class="preset-card">
          <div class="preset-head">
            <div class="preset-title-block">
              <h3 class="preset-name">{{ p.name }}</h3>
              <code class="preset-id">{{ p.id }}</code>
            </div>
            <div class="preset-tags">
              <span class="tag" :class="p.builtin ? 'tag-gold' : 'tag-warn'">
                {{ p.builtin ? '内建' : '自定' }}
              </span>
              <span class="tag tag-muted">
                {{ p.total_players }}人 · {{ p.num_wolves }}狼
              </span>
            </div>
          </div>
          <p v-if="p.description" class="preset-desc">{{ p.description }}</p>
          <div class="preset-roles">
            <span
              v-for="[code, count] in Object.entries(p.role_config || {})"
              :key="code"
              class="role-chip"
              :title="code">
              <span class="role-glyph">{{ roleShort(code) }}</span>
              <code class="role-count">×{{ count }}</code>
            </span>
          </div>
        </div>
      </div>

      <div v-else class="empty empty-sm">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.2" class="empty-glyph">
          <rect x="4" y="4" width="16" height="16" rx="1"/>
          <path d="M4 9h16M9 4v16"/>
        </svg>
        <div class="empty-title">预设未著</div>
        <div class="empty-hint">尚无对局预设入册。</div>
      </div>
    </section>

    <!-- ============ § 原札 · raw JSON ============ -->
    <section class="panel panel-raw">
      <div class="panel-head">
        <h2 class="panel-title">原札</h2>
        <span class="panel-hint">
          <code>GET</code> <code>/api/admin/rules</code>
          <span class="hint-sep">·</span>
          <code>GET</code> <code>/api/admin/rules/presets</code>
        </span>
        <div class="panel-actions">
          <button class="btn btn-ghost btn-sm" @click="showRaw = !showRaw">
            {{ showRaw ? '合' : '展' }}
          </button>
        </div>
      </div>
      <pre v-if="showRaw" class="raw-json">{{ JSON.stringify({ rules, presets }, null, 2) }}</pre>
    </section>

  </div>

  <div v-else-if="loading" class="rul-splash">
    <div class="splash-glyph" aria-hidden="true">✦</div>
    <div class="splash-title">调 档 中</div>
    <div class="splash-hint">规则司 · 拾取默认参数与预设库</div>
  </div>
  <div v-else-if="err" class="rul-splash rul-splash-err">
    <div class="splash-glyph" aria-hidden="true">!</div>
    <div class="splash-title">调档失败</div>
    <div class="splash-hint">{{ err }}</div>
    <button class="btn btn-ghost btn-sm splash-retry" @click="load()">重试</button>
  </div>
</template>

<style scoped>
.rul { display: flex; flex-direction: column; gap: var(--space-6); min-width: 0; }

/* ============ 出场动画 ============ */
@keyframes fadeInUp {
  from { opacity: 0; transform: translateY(8px); }
  to   { opacity: 1; transform: translateY(0); }
}
@keyframes iconGlow {
  0%, 100% { box-shadow: 0 0 0 rgba(201, 162, 74, 0.0), inset 0 1px 0 rgba(255, 255, 255, 0.03); }
  50%      { box-shadow: 0 0 20px rgba(201, 162, 74, 0.15), inset 0 1px 0 rgba(255, 255, 255, 0.05); }
}
.rul > * { animation: fadeInUp 500ms cubic-bezier(0.22, 1, 0.36, 1) both; }
.rul > *:nth-child(1) { animation-delay: 0ms; }
.rul > *:nth-child(2) { animation-delay: 60ms; }
.rul > *:nth-child(3) { animation-delay: 120ms; }
.rul > *:nth-child(4) { animation-delay: 180ms; }
.rul > *:nth-child(5) { animation-delay: 240ms; }
.rul > *:nth-child(6) { animation-delay: 300ms; }

/* ============ Page header ============ */
.ph { display: flex; align-items: flex-end; gap: var(--space-4); }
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
.kpi-value-switches {
  flex-direction: column;
  align-items: flex-start;
  gap: 3px;
  margin-top: 4px;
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
.kpi-slash { font-family: var(--font-mono); color: var(--color-border-strong); font-size: 18px; line-height: 1; }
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
.kpi-status.is-off { color: var(--color-text-muted); }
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
  background: linear-gradient(180deg, rgba(0, 0, 0, 0.18), transparent);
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
.panel-hint .hint-sep { color: var(--color-border-strong); margin: 0 var(--space-2); }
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

/* ============ 默认参数 · param groups ============ */
.param-group + .param-group { margin-top: var(--space-6); }
.pg-title {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  letter-spacing: var(--tracking-wider);
  color: var(--color-gold);
  margin-bottom: var(--space-3);
  padding-left: var(--space-2);
  position: relative;
}
.pg-title::before {
  content: '';
  position: absolute;
  left: 0; top: 50%;
  transform: translateY(-50%);
  width: 2px;
  height: 12px;
  background: linear-gradient(180deg, rgba(201, 162, 74, 0.5), rgba(201, 162, 74, 0.15));
}
.param-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
  gap: var(--space-3);
}
.param-cell {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: var(--space-3) var(--space-4);
  background: linear-gradient(180deg, rgba(0, 0, 0, 0.22), rgba(0, 0, 0, 0.08));
  border-radius: 5px;
  box-shadow:
    inset 0 1px 3px rgba(0, 0, 0, 0.35),
    inset 0 0 0 1px rgba(255, 255, 255, 0.02);
  transition: box-shadow var(--duration-normal) var(--ease-out);
}
.param-cell:hover {
  box-shadow:
    inset 0 1px 3px rgba(0, 0, 0, 0.4),
    inset 0 0 0 1px rgba(201, 162, 74, 0.15);
}
.param-k {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-md);
  color: var(--color-text-muted);
  text-transform: lowercase;
}
.param-v {
  display: inline-flex;
  align-items: baseline;
  gap: var(--space-2);
  flex-wrap: wrap;
}
.param-v code {
  font-family: var(--font-mono);
  font-size: var(--text-base);
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-gold);
  font-feature-settings: 'tnum' on, 'lnum' on;
}
.param-unit {
  color: var(--color-text-muted);
  font-size: var(--text-xs);
  margin-left: 2px;
}
.param-hint {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-xs);
  color: var(--color-text-muted);
  letter-spacing: var(--tracking-wide);
}

/* ============ Status pills ============ */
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

/* ============ 死亡链因 · causes ============ */
.causes-body { display: flex; flex-direction: column; gap: var(--space-5); }
.cause-row {
  display: grid;
  grid-template-columns: 200px 1fr;
  align-items: start;
  gap: var(--space-5);
  padding: var(--space-3) 0;
  border-bottom: 1px dashed rgba(201, 162, 74, 0.06);
}
.cause-row:last-child { border-bottom: none; }
.cause-k { display: flex; flex-direction: column; gap: 4px; }
.cause-label {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  letter-spacing: var(--tracking-wider);
  color: var(--color-text);
}
.cause-code {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text-dim);
}
.cause-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
  align-items: center;
}
.cause-chip {
  display: inline-flex;
  align-items: baseline;
  gap: 4px;
}
.cause-chip-code {
  font-family: var(--font-mono);
  font-size: 9px;
  opacity: 0.6;
  letter-spacing: var(--tracking-mono-sm);
}
.td-muted {
  color: var(--color-text-dim);
  font-family: var(--font-mono);
  font-size: 10px;
}

/* ============ 对局预设 · preset cards ============ */
.preset-list {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(320px, 1fr));
  gap: var(--space-4);
  padding: var(--space-5);
}
.preset-card {
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
  padding: var(--space-4);
  background: linear-gradient(180deg, rgba(0, 0, 0, 0.22), rgba(0, 0, 0, 0.08));
  border-radius: 6px;
  box-shadow:
    inset 0 1px 3px rgba(0, 0, 0, 0.35),
    inset 0 0 0 1px rgba(255, 255, 255, 0.02);
  transition: box-shadow var(--duration-normal) var(--ease-out),
              transform var(--duration-normal) var(--ease-out);
}
.preset-card:hover {
  transform: translateY(-2px);
  box-shadow:
    inset 0 1px 3px rgba(0, 0, 0, 0.4),
    inset 0 0 0 1px rgba(201, 162, 74, 0.2),
    0 8px 20px -12px rgba(201, 162, 74, 0.25);
}
.preset-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--space-3);
}
.preset-title-block { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
.preset-name {
  margin: 0;
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: var(--text-md);
  color: var(--color-text);
  letter-spacing: var(--tracking-wider);
}
.preset-id {
  font-family: var(--font-mono);
  font-size: 10px;
  color: var(--color-text-dim);
  letter-spacing: var(--tracking-mono-sm);
}
.preset-tags {
  display: inline-flex;
  gap: 4px;
  flex-shrink: 0;
  flex-wrap: wrap;
  justify-content: flex-end;
}
.preset-desc {
  margin: 0;
  font-family: var(--font-serif-cjk);
  font-size: var(--text-xs);
  color: var(--color-text-2);
  letter-spacing: var(--tracking-wide);
  line-height: var(--leading-relaxed);
}
.preset-roles {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
  padding-top: var(--space-2);
  border-top: 1px dashed rgba(201, 162, 74, 0.08);
}
.role-chip {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  padding: 3px 7px;
  background: linear-gradient(180deg, rgba(201, 162, 74, 0.1), rgba(201, 162, 74, 0.03));
  box-shadow: inset 0 0 0 1px rgba(201, 162, 74, 0.18);
  border-radius: 3px;
  font-family: var(--font-serif-cjk);
  font-size: var(--text-xs);
  color: var(--color-text);
  letter-spacing: var(--tracking-wide);
}
.role-glyph { font-weight: 500; }
.role-count {
  font-family: var(--font-mono);
  font-size: 9px;
  color: var(--color-gold);
  letter-spacing: var(--tracking-mono-sm);
  font-feature-settings: 'tnum' on, 'lnum' on;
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

/* ============ Splash ============ */
.rul-splash {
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
.rul-splash-err .splash-glyph { color: var(--color-blood-hover); }
.splash-retry { margin-top: var(--space-4); }

/* ============ 响应式 ============ */
@media (max-width: 1240px) {
  .ph { flex-direction: column; align-items: flex-start; gap: var(--space-3); }
  .ph-right { align-self: flex-end; }
}
@media (max-width: 1100px) {
  .kpi-row { grid-template-columns: repeat(2, 1fr); }
}
@media (max-width: 900px) {
  .cause-row { grid-template-columns: 1fr; gap: var(--space-2); }
}
@media (max-width: 720px) {
  .kpi-row { grid-template-columns: 1fr; }
  .param-grid { grid-template-columns: 1fr; }
}
</style>
