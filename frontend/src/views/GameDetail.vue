<script setup>
import { ref, computed, onMounted } from 'vue'
import { statsApi } from '@/api'

const props = defineProps({
  gameId: { type: String, required: true },
})

/* ============ 数据 ============ */

const detail = ref(null)
const loading = ref(true)
const loadError = ref('')

onMounted(async () => {
  try {
    const res = await statsApi.getGameDetail(props.gameId)
    detail.value = res.data
  } catch (e) {
    loadError.value = e?.response?.status === 404 ? '卷库中查无此卷' : (e?.message || '卷宗调取失败')
  } finally {
    loading.value = false
  }
})

/* ============ 展示 helpers ============ */

const ROLE_GLYPH = {
  '狼人': '狼', '狼王': '王', '白狼王': '白', '狼美人': '美',
  '预言家': '预', '女巫': '巫', '守卫': '守', '猎人': '猎', '狐狸': '狐',
  '天使': '天', '替罪羊': '替', '共济会': '共', '圣徒': '圣',
  '丘比特': '丘', '白痴': '痴', '长老': '老', '被诅咒者': '诅',
  '受祝福者': '祝', '村民': '民',
}
function glyphOf(role) { return ROLE_GLYPH[role] || role?.[0] || '·' }

function campClass(p) {
  return p.camp === '狼人阵营' ? 'is-wolf' : p.camp === '第三方阵营' ? 'is-mid' : 'is-good'
}

function fmtTime(iso) {
  if (!iso) return '时 辰 不 详'
  const d = new Date(iso)
  const p = n => String(n).padStart(2, '0')
  return `${d.getFullYear()}·${p(d.getMonth() + 1)}·${p(d.getDate())}  ${p(d.getHours())}:${p(d.getMinutes())}`
}
const pad2 = n => String(n).padStart(2, '0')

const wolfWon = computed(() => detail.value?.winner_camp === '狼人阵营')

const players = computed(() => detail.value?.players || [])

/* ============ 日志时间线 + 筛选 ============ */

const FILTERS = [
  { key: 'all',    label: '全 部' },
  { key: 'speech', label: '发 言' },
  { key: 'vote',   label: '投 票' },
  { key: 'blood',  label: '命 案' },
  { key: 'night',  label: '夜 录' },
  { key: 'fault',  label: '故 障' },
]
const activeFilter = ref('all')

const BLOOD_TYPES = new Set(['death', 'eliminate', 'wolf_king', 'hunter_shot'])
const GOLD_TYPES  = new Set(['end', 'reveal'])
const FAULT_TYPES = new Set(['llm_failure', 'llm_error', 'error'])

/* 后端 logs 仅公开日志,夜间私密行动在 private_logs —— 复盘页两者合并按 seq 归位 */
const logs = computed(() => {
  const d = detail.value
  if (!d) return []
  const pub = d.logs || d.public_logs || []
  const priv = d.private_logs || []
  if (!priv.length) return pub
  return [...pub, ...priv].sort((a, b) => (a.seq ?? 0) - (b.seq ?? 0))
})

const filteredLogs = computed(() => {
  const f = activeFilter.value
  if (f === 'all') return logs.value
  return logs.value.filter(l => {
    // phase 分隔行永远保留,维持时间骨架
    if (l.type === 'phase') return true
    if (f === 'speech') return ['speech', 'last_words'].includes(l.type)
    if (f === 'vote')   return l.type === 'vote'
    if (f === 'blood')  return BLOOD_TYPES.has(l.type)
    if (f === 'night')  return l.is_public === false
    if (f === 'fault')  return FAULT_TYPES.has(l.type)
    return true
  })
})

function rowClass(l) {
  return {
    'is-blood': BLOOD_TYPES.has(l.type),
    'is-gold':  GOLD_TYPES.has(l.type),
    'is-night': l.is_public === false,
    'is-vote':  l.type === 'vote',
    'is-fault': FAULT_TYPES.has(l.type),
  }
}

const TYPE_LABEL = {
  phase: '相位', speech: '发言', last_words: '遗言', vote: '投票', death: '死亡', eliminate: '放逐',
  wolf_action: '狼刀', seer_action: '查验', witch_action: '巫术', guard_action: '守护',
  cupid_action: '连情', fox_action: '狐探', wolf_king: '狼枪', hunter_shot: '猎枪',
  end: '终局', reveal: '揭示',
  llm_failure: '故障', llm_error: '故障', error: '故障',
}
function typeLabel(l) { return TYPE_LABEL[l.type] || l.type }

/* 故障日志压缩:LLMHttpError: HTTP 503: {"error":{"code":"model_not_found",...}} → HTTP 503 · model_not_found */
function compactFault(content) {
  if (!content) return ''
  const http = content.match(/HTTP\s+(\d{3})/i)
  const code = content.match(/"code"\s*:\s*"([^"]+)"/)
  const parts = []
  if (http) parts.push(`HTTP ${http[1]}`)
  if (code) parts.push(code[1])
  return parts.length ? parts.join(' · ') : content.slice(0, 120)
}

function seatCampClass(seat) {
  const p = players.value.find(x => x.seat === seat)
  return p ? campClass(p) : ''
}

const llm = computed(() => detail.value?.llm_usage_summary)
</script>

<template>
  <div class="detail">

    <!-- ============ 页头:主判词右升为 hero,案卷不再重复 ============ -->
    <header class="page-head">
      <div class="ph-left">
        <div class="chapter-marker">
          <router-link to="/history" class="back-link">← 归 档</router-link>
          <span class="cm-sep">·</span>
          <span>CASE FILE</span>
        </div>
        <h1 class="page-title">卷宗复盘</h1>
      </div>
      <div v-if="detail" class="ph-verdict" :class="wolfWon ? 'is-wolf' : 'is-good'">
        <span class="pv-fleur">✦</span>
        <span class="pv-camp">{{ wolfWon ? '狼 阵 胜' : '民 阵 胜' }}</span>
        <span class="pv-latin">{{ wolfWon ? 'VICTORIA LUPORUM' : 'VICTORIA PAGI' }}</span>
        <p class="pv-meta">
          {{ fmtTime(detail.end_time) }} 归档
          <br><span class="pv-id">{{ detail.game_id }}</span>
        </p>
      </div>
    </header>

    <div v-if="loading" class="notice">正在展开卷宗 …</div>
    <div v-else-if="loadError" class="notice notice-err">
      {{ loadError }}<router-link to="/history" class="notice-link">回归档 →</router-link>
    </div>

    <div v-else class="detail-layout">

      <!-- ============ 左:复盘时间线 ============ -->
      <div class="detail-main">
        <div class="section-head">
          <span class="section-num">§ I</span>
          <h2 class="section-title">昼夜实录</h2>
          <span class="section-rule"></span>
          <div class="filter-chips" role="tablist" aria-label="日志筛选">
            <button
              v-for="f in FILTERS"
              :key="f.key"
              type="button" role="tab"
              :aria-selected="activeFilter === f.key"
              class="filter-chip"
              :class="{ 'is-active': activeFilter === f.key }"
              @click="activeFilter = f.key"
            >{{ f.label }}</button>
          </div>
        </div>

        <div v-if="!filteredLogs.length" class="notice">此卷无对应记录。</div>
        <div v-else class="log-flow">
          <template v-for="l in filteredLogs" :key="l.seq">
            <!-- 相位分隔 -->
            <div v-if="l.type === 'phase'" class="log-phase">
              <span class="lp-rule"></span>
              <span class="lp-fleur">✦</span>
              <span class="lp-text">{{ l.content }}</span>
              <span class="lp-fleur">✦</span>
              <span class="lp-rule"></span>
            </div>
            <!-- 普通条目 -->
            <div v-else class="log-row" :class="rowClass(l)">
              <span class="lg-seat" :class="l.seat ? seatCampClass(l.seat) : ''">
                {{ l.seat ? '座 ' + pad2(l.seat) : '—' }}
              </span>
              <p class="lg-content" v-if="FAULT_TYPES.has(l.type)" :title="l.content">
                {{ compactFault(l.content) }}
              </p>
              <p class="lg-content" v-else>{{ l.content }}</p>
              <span class="lg-tags">
                <span v-if="l.is_public === false" class="tag-night">夜</span>
                <span class="lg-type">{{ typeLabel(l) }}</span>
              </span>
            </div>
          </template>
        </div>
      </div>

      <!-- ============ 右:案卷概要(吸顶,判词已升至页头,此处直入档案) ============ -->
      <aside class="detail-side">
        <div class="case-panel">
          <div class="cp-head">
            <span class="cp-head-mark">▬</span>
            <span class="cp-head-cn">档 · 案 卷 概 要</span>
            <span class="cp-head-latin">FASCICULUS</span>
          </div>

          <dl class="cp-rows">
            <div class="cp-row"><dt>座上</dt><dd>{{ detail.total_players }} 人 · 狼 {{ detail.num_wolves }}</dd></div>
            <div class="cp-row"><dt>昼夜</dt><dd>{{ detail.total_rounds }} 轮</dd></div>
            <div class="cp-row"><dt>真人</dt><dd>{{ detail.num_humans ? detail.num_humans + ' 人' : '无 · 纯 AI' }}</dd></div>
            <div class="cp-row"><dt>实录</dt><dd>{{ logs.length }} 条</dd></div>
            <div class="cp-row" v-if="llm && llm.request_count">
              <dt>推理</dt><dd>{{ llm.request_count }} 次调用</dd>
            </div>
          </dl>

          <div class="cp-roster-label">
            <span>座 次 名 册</span>
            <span class="crl-latin">ROSTER</span>
          </div>
          <div class="cp-roster">
            <div
              v-for="p in players"
              :key="p.seat"
              class="roster-row"
              :class="[campClass(p), { 'is-dead': !p.alive }]"
            >
              <span class="rr-seat">{{ pad2(p.seat) }}</span>
              <span class="rr-glyph">{{ glyphOf(p.role) }}</span>
              <span class="rr-role">{{ p.role }}</span>
              <span class="rr-mind">{{ p.is_human ? '真人' : (p.model_name || '智者') }}</span>
              <span class="rr-fate">{{ p.alive ? '存' : '殁' }}</span>
            </div>
          </div>
        </div>
      </aside>

    </div>

  </div>
</template>

<style scoped>
.detail {
  max-width: var(--page-max);
  margin: 0 auto;
  padding: var(--space-12) var(--page-pad-x) var(--space-25);
}

/* ============ 页头 ============ */
.page-head {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: var(--space-10);
  padding: var(--space-4) 0 var(--space-12);
  border-bottom: var(--border-hair) solid var(--color-border);
  margin-bottom: var(--space-12);
}
.chapter-marker {
  font-family: var(--font-mono);
  font-size: var(--text-sm);
  letter-spacing: var(--tracking-mono-xl);
  color: var(--color-gold);
  margin-bottom: var(--space-5);
  display: flex;
  align-items: baseline;
  gap: var(--space-4);
}
.back-link {
  color: var(--color-text-muted);
  text-decoration: none;
  transition: color var(--duration-fast) var(--ease-out);
}
.back-link:hover { color: var(--color-gold); }
.cm-sep { color: var(--color-border-strong); }
.page-title {
  font-family: var(--font-serif);
  font-weight: 500;
  font-size: var(--text-5xl);
  letter-spacing: var(--tracking-wide);
  color: var(--color-text);
  line-height: 1;
}
.page-lede {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-base);
  color: var(--color-text-muted);
  line-height: var(--leading-relaxed);
  text-align: right;
  flex-shrink: 0;
}
.lede-id {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text-dim);
}

/* 页头判词 hero：胜负字从案卷升至页头，与标题左右对峙 */
.ph-verdict {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: var(--space-2);
  flex-shrink: 0;
  padding-left: var(--space-8);
  position: relative;
}
.ph-verdict::before {
  content: '';
  position: absolute;
  left: 0;
  top: 15%;
  bottom: 15%;
  width: 1px;
  background: var(--color-border-strong);
}
.pv-fleur {
  font-size: 10px;
  color: var(--color-gold);
  margin-bottom: -4px;
}
.ph-verdict.is-wolf .pv-fleur { color: var(--color-blood-hover); }
.pv-camp {
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: var(--text-4xl);
  letter-spacing: var(--tracking-widest);
  color: var(--color-text);
  line-height: 1;
}
.ph-verdict.is-wolf .pv-camp { color: var(--color-blood-hover); }
.pv-latin {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-lg);
  color: var(--color-gold-dim);
}
.ph-verdict.is-wolf .pv-latin { color: var(--color-blood); }
.pv-meta {
  margin-top: var(--space-3);
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  color: var(--color-text-muted);
  line-height: var(--leading-relaxed);
  text-align: right;
}
.pv-id {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text-dim);
}

.notice {
  padding: var(--space-10);
  color: var(--color-text-2);
  font-family: var(--font-serif-cjk);
  text-align: center;
  border: var(--border-hair) dashed var(--color-border-strong);
}
.notice-err { color: var(--color-blood-hover); }
.notice-link { color: var(--color-gold); text-decoration: none; margin-left: var(--space-3); }
.notice-link:hover { color: var(--color-blood-hover); }

/* ============ 双栏(侧栏列随行拉伸,sticky 才有行程) ============ */
.detail-layout {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 316px;
  gap: var(--space-14);
}
.detail-main { min-width: 0; }

.section-head {
  display: flex;
  align-items: baseline;
  gap: var(--space-6);
  margin-bottom: var(--space-8);
}
.section-num {
  font-family: var(--font-mono);
  font-size: var(--text-sm);
  letter-spacing: var(--tracking-mono-xl);
  color: var(--color-gold);
}
.section-title {
  font-family: var(--font-serif);
  font-weight: 500;
  font-size: var(--text-2xl);
  color: var(--color-text);
  letter-spacing: var(--tracking-wide);
}
.section-rule { flex: 1; height: 1px; background: var(--color-border-strong); }

/* 筛选 chips */
.filter-chips { display: flex; gap: var(--space-2); }
.filter-chip {
  padding: var(--space-2) var(--space-4);
  background: var(--color-surface-2);
  color: var(--color-text-muted);
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  letter-spacing: var(--tracking-wider);
  border-bottom: 2px solid transparent;
  transition: all var(--duration-fast) var(--ease-out);
}
.filter-chip:hover { background: var(--color-surface-1); color: var(--color-text-2); }
.filter-chip.is-active {
  background: var(--color-surface-1);
  border-bottom-color: var(--color-gold);
  color: var(--color-gold);
}

/* ============ 日志时间线 ============ */
.log-flow { display: flex; flex-direction: column; }

.log-phase {
  display: flex;
  align-items: center;
  gap: var(--space-4);
  padding: var(--space-8) 0 var(--space-5);
}
.lp-rule { flex: 1; height: 1px; background: var(--color-border-strong); }
.lp-fleur { color: var(--color-gold); font-size: 9px; }
.lp-text {
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: var(--text-md);
  letter-spacing: var(--tracking-widest);
  color: var(--color-gold);
}

.log-row {
  display: grid;
  grid-template-columns: 64px minmax(0, 1fr) auto;
  align-items: baseline;
  gap: var(--space-5);
  padding: var(--space-3) var(--space-4);
  transition: background var(--duration-fast) var(--ease-out);
}
.log-row:nth-child(even) { background: var(--color-surface-3); }
.log-row:hover { background: var(--color-surface-2); }

.lg-seat {
  font-family: var(--font-mono);
  font-size: var(--text-xs);
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text-muted);
  white-space: nowrap;
}
.lg-seat.is-wolf { color: var(--color-blood-hover); }
.lg-seat.is-mid  { color: var(--color-gold); }
.lg-seat.is-good { color: var(--color-text-2); }

.lg-content {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-md);
  line-height: var(--leading-relaxed);
  color: var(--color-text-2);
}
.log-row.is-blood .lg-content { color: var(--color-blood-hover); }
.log-row.is-gold  .lg-content { color: var(--color-gold); }
.log-row.is-vote  .lg-content {
  font-family: var(--font-mono);
  font-size: var(--text-sm);
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text-muted);
}
/* 夜行动私密日志：月光冷灰，把黑板打开一点 */
.log-row.is-night .lg-content { color: var(--color-moonlight); }
.log-row.is-night .tag-night {
  color: var(--color-moonlight);
  border-color: var(--color-moonlight-dim);
}
/* 故障行：压缩成单行 mono，hover 展开 */
.log-row.is-fault .lg-content {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text-dim);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  cursor: help;
}
.log-row.is-fault .lg-type { color: var(--color-blood-hover); }

.lg-tags { display: inline-flex; align-items: baseline; gap: var(--space-2); }
.tag-night {
  font-family: var(--font-serif-cjk);
  font-size: 10px;
  color: var(--color-gold-dim);
  border: var(--border-hair) solid var(--color-gold-dim);
  padding: 0 4px;
}
.lg-type {
  font-family: var(--font-mono);
  font-size: 9px;
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text-dim);
}
.log-row.is-blood .lg-type { color: var(--color-blood); }
.log-row.is-gold  .lg-type { color: var(--color-gold-dim); }

/* ============ 案卷概要 ============ */
.detail-side { min-width: 0; }
.case-panel {
  position: sticky;
  top: 96px;
  background: var(--color-surface-2);
  border-top: 2px solid var(--color-gold);
  padding: var(--space-6) var(--space-6) var(--space-7);
  display: flex;
  flex-direction: column;
  gap: var(--space-6);
  overflow: hidden;
}
.case-panel::before {
  content: '';
  position: absolute; inset: 0;
  pointer-events: none;
  background-image: var(--mat-paper);
  opacity: 0.45;
  z-index: 0;
}
.case-panel::after {
  content: '';
  position: absolute;
  top: 2px; left: 0; right: 0;
  height: 32%;
  pointer-events: none;
  background-image: var(--mat-glass-top);
  z-index: 0;
}
.case-panel > * { position: relative; z-index: 1; }

/* 案卷首行标签：判词已升页头，此处只保留"档案"标签，避免与页头重复 */
.cp-head {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  padding: var(--space-4) 0 var(--space-5);
  border-bottom: var(--border-hair) solid var(--color-border);
}
.cp-head-mark {
  color: var(--color-gold);
  font-size: 12px;
  letter-spacing: -0.1em;
}
.cp-head-cn {
  flex: 1;
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: var(--text-base);
  color: var(--color-text);
  letter-spacing: var(--tracking-widest);
}
.cp-head-latin {
  font-family: var(--font-mono);
  font-size: 9px;
  letter-spacing: var(--tracking-mono-lg);
  color: var(--color-text-muted);
}

.cp-rows { display: flex; flex-direction: column; }
.cp-row {
  display: grid;
  grid-template-columns: 56px 1fr;
  gap: var(--space-4);
  padding: var(--space-3) 0;
  border-top: var(--border-hair) solid var(--color-border);
}
.cp-row:first-child { border-top: none; }
.cp-row dt {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-md);
  color: var(--color-text-muted);
  padding-top: 2px;
}
.cp-row dd {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  color: var(--color-text-2);
  letter-spacing: var(--tracking-wide);
}

/* 座次名册 */
.cp-roster-label {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  padding-top: var(--space-2);
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: var(--text-base);
  color: var(--color-text);
  letter-spacing: var(--tracking-wider);
}
.crl-latin {
  font-family: var(--font-mono);
  font-size: 9px;
  letter-spacing: var(--tracking-mono-md);
  color: var(--color-gold);
}
.cp-roster { display: flex; flex-direction: column; }
.roster-row {
  display: grid;
  grid-template-columns: 26px 24px 1fr auto 18px;
  align-items: baseline;
  gap: var(--space-3);
  padding: var(--space-2) 0;
  border-top: var(--border-hair) solid var(--color-border);
}
.rr-seat {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text-muted);
}
.rr-glyph {
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: var(--text-lg);
  line-height: 1;
}
.roster-row.is-wolf .rr-glyph { color: var(--color-faction-wolf); }
.roster-row.is-good .rr-glyph { color: var(--color-text); }
.roster-row.is-mid  .rr-glyph { color: var(--color-faction-mid); }
.rr-role {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  color: var(--color-text-2);
  letter-spacing: var(--tracking-wide);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.rr-mind {
  font-family: var(--font-mono);
  font-size: 9px;
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  max-width: 88px;
}
.rr-fate {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  color: var(--color-text-2);
  text-align: right;
}
.roster-row.is-dead .rr-fate { color: var(--color-blood-hover); }
.roster-row.is-dead .rr-role,
.roster-row.is-dead .rr-mind { opacity: 0.55; }

/* ============ 响应式 ============ */
@media (max-width: 1160px) {
  .detail-layout { grid-template-columns: 1fr; }
  .case-panel { position: static; }
  .page-head { flex-direction: column; align-items: flex-start; gap: var(--space-6); }
  .page-lede { text-align: left; }
  .section-head { flex-wrap: wrap; }
  .ph-verdict { align-items: flex-start; padding-left: 0; }
  .ph-verdict::before { display: none; }
  .pv-meta { text-align: left; }
  .pv-camp { font-size: var(--text-3xl); }
}
</style>
