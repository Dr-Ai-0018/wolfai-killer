<script setup>
import { ref, computed, onMounted, watch } from 'vue'
import { statsApi } from '@/api'

/* ============ 数据 ============ */

const games   = ref([])
const total   = ref(0)
const page    = ref(1)
const pages   = ref(1)
const PER_PAGE = 12

const loading = ref(true)
const loadError = ref('')

async function fetchPage() {
  loading.value = true
  loadError.value = ''
  try {
    const res = await statsApi.getHistory(page.value, PER_PAGE)
    const d = res.data
    games.value = d.games || []
    total.value = d.total || 0
    pages.value = d.pages || 1
  } catch (e) {
    loadError.value = e?.message || '卷库调取失败'
  } finally {
    loading.value = false
  }
}

onMounted(fetchPage)
watch(page, () => {
  fetchPage()
  window.scrollTo({ top: 0 })
})

/* ============ 展示 helpers ============ */

function fmtTime(iso) {
  if (!iso) return '时 辰 不 详'
  const d = new Date(iso)
  const p = n => String(n).padStart(2, '0')
  return `${d.getFullYear()}·${p(d.getMonth() + 1)}·${p(d.getDate())}  ${p(d.getHours())}:${p(d.getMinutes())}`
}

function wolfWon(g) { return g.winner_camp === '狼人阵营' }

function dotClass(p) {
  const camp = p.camp === '狼人阵营' ? 'is-wolf' : p.camp === '第三方阵营' ? 'is-mid' : 'is-good'
  return [camp, { 'is-dead': !p.alive }]
}
function dotTitle(p) {
  return `座 ${String(p.seat).padStart(2, '0')} · ${p.role} · ${p.alive ? '存活' : '出局'}${p.is_human ? ' · 真人' : ''}`
}

function metaLine(g) {
  const human = g.num_humans ? `真人 ${g.num_humans}` : '纯 AI'
  return `${g.total_players} 人 · 狼 ${g.num_wolves} · ${g.total_rounds} 昼夜 · ${human}`
}

const hasPrev = computed(() => page.value > 1)
const hasNext = computed(() => page.value < pages.value)
</script>

<template>
  <div class="history">

    <!-- ============ 页头 ============ -->
    <header class="page-head">
      <div class="ph-left">
        <div class="chapter-marker">CHAPTER · III · THE ARCHIVE</div>
        <h1 class="page-title">对局归档</h1>
      </div>
      <div class="ph-count" v-if="total">
        <span class="pc-num">{{ total }}</span>
        <span class="pc-lbl">卷 · 已 归 档</span>
      </div>
      <p class="page-lede">
        每一场审判皆有卷宗 ——<br>谁执狼牙,谁守月夜,翻开便知。
      </p>
    </header>

    <!-- ============ 卷库状态带 ============ -->
    <div class="archive-band">
      <span class="ab-count">ARCHIVE · {{ total }} 卷</span>
      <span class="ab-rule"></span>
      <span class="ab-page">卷 {{ page }} / {{ pages }}</span>
    </div>

    <div v-if="loading" class="notice">正在自卷库调取归档 …</div>
    <div v-else-if="loadError" class="notice notice-err">调取失败:{{ loadError }}</div>
    <div v-else-if="!games.length" class="notice">
      卷库空空 —— 尚无归档对局。<router-link to="/setup" class="notice-link">去立第一案 →</router-link>
    </div>

    <!-- ============ 卷宗条目 ============ -->
    <div v-else class="ledger">
      <router-link
        v-for="(g, i) in games"
        :key="g.game_id"
        :to="`/history/${g.game_id}`"
        class="ledger-row"
        :style="{ animationDelay: (i * 40) + 'ms' }"
      >
        <div class="lr-body">
          <div class="lr-main">
            <span class="lr-time">{{ fmtTime(g.end_time) }}</span>
            <span class="lr-id">{{ g.game_id }}</span>
          </div>
          <div class="lr-sub">
            <span class="lr-dots" aria-hidden="true">
              <i
                v-for="p in g.players"
                :key="p.seat"
                class="dot"
                :class="dotClass(p)"
                :title="dotTitle(p)"
              ></i>
            </span>
            <span class="lr-meta">{{ metaLine(g) }}</span>
          </div>
        </div>
        <div class="lr-verdict" :class="wolfWon(g) ? 'is-wolf' : 'is-good'">
          <span class="lv-camp">{{ wolfWon(g) ? '狼阵胜' : '民阵胜' }}</span>
          <span class="lv-latin">{{ wolfWon(g) ? 'WOLVES' : 'VILLAGE' }}</span>
        </div>
        <div class="lr-arrow" aria-hidden="true">→</div>
      </router-link>
    </div>

    <!-- ============ 翻卷 ============ -->
    <div v-if="!loading && !loadError && pages > 1" class="paging">
      <button type="button" class="page-btn" :disabled="!hasPrev" @click="page--">← 上一卷</button>
      <span class="paging-meta">卷 {{ page }} · 共 {{ pages }}</span>
      <button type="button" class="page-btn" :disabled="!hasNext" @click="page++">下一卷 →</button>
    </div>

  </div>
</template>

<style scoped>
.history {
  max-width: var(--page-max);
  margin: 0 auto;
  padding: var(--space-12) var(--page-pad-x) var(--space-25);
}

/* ============ 页头:标题左 · 卷数中 · 引言右 ============ */
.page-head {
  display: flex;
  align-items: flex-end;
  gap: var(--space-10);
  padding: var(--space-4) 0 var(--space-12);
  border-bottom: var(--border-hair) solid var(--color-border);
  margin-bottom: var(--space-10);
}
.ph-left { flex: 1; min-width: 0; }
.chapter-marker {
  font-family: var(--font-mono);
  font-size: var(--text-sm);
  letter-spacing: var(--tracking-mono-xl);
  color: var(--color-gold);
  margin-bottom: var(--space-5);
}
.page-title {
  font-family: var(--font-serif);
  font-weight: 500;
  font-size: var(--text-5xl);
  letter-spacing: var(--tracking-wide);
  color: var(--color-text);
  line-height: 1;
}

/* 卷数章号:大金字数字，把「101」当作页头的第二呼吸点，胜负字失效时它接棒 */
.ph-count {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: var(--space-2);
  padding: 0 var(--space-6);
  flex-shrink: 0;
  position: relative;
}
/* 左侧短分割（发丝短线，非全高 accent bar，仅作块间分隔） */
.ph-count::before {
  content: '';
  position: absolute;
  left: 0;
  top: 20%;
  bottom: 20%;
  width: 1px;
  background: var(--color-border-strong);
}
.pc-num {
  font-family: var(--font-serif-latin);
  font-weight: 400;
  font-size: 88px;
  line-height: 0.85;
  letter-spacing: -0.02em;
  color: var(--color-gold);
}
.pc-lbl {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-lg);
  color: var(--color-text-muted);
}

.page-lede {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-base);
  color: var(--color-text-muted);
  line-height: var(--leading-relaxed);
  text-align: right;
  flex-shrink: 0;
}

/* ============ 卷库状态带 ============ */
.archive-band {
  display: flex;
  align-items: baseline;
  gap: var(--space-6);
  margin-bottom: var(--space-8);
  font-family: var(--font-mono);
  font-size: var(--text-xs);
  letter-spacing: var(--tracking-mono-md);
}
.ab-count { color: var(--color-gold); }
.ab-rule { flex: 1; height: 1px; background: var(--color-border); align-self: center; }
.ab-page { color: var(--color-text-muted); }

.notice {
  padding: var(--space-10);
  color: var(--color-text-2);
  font-family: var(--font-serif-cjk);
  text-align: center;
  border: var(--border-hair) dashed var(--color-border-strong);
}
.notice-err { color: var(--color-blood-hover); }
.notice-link {
  color: var(--color-gold);
  text-decoration: none;
  margin-left: var(--space-3);
}
.notice-link:hover { color: var(--color-blood-hover); }

/* ============ 卷宗条目 ============ */
@keyframes rowIn {
  from { opacity: 0; transform: translateY(10px); }
  to   { opacity: 1; transform: none; }
}
.ledger {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
}
.ledger-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 128px 40px;
  align-items: center;
  gap: var(--space-6);
  padding: var(--space-5) var(--space-7);
  background: var(--color-surface-2);
  text-decoration: none;
  opacity: 0;
  animation: rowIn var(--duration-slow) var(--ease-out) forwards;
  transition: background var(--duration-fast) var(--ease-out);
}
.ledger-row:hover { background: var(--color-surface-1); }

.lr-body { min-width: 0; }
.lr-main {
  display: flex;
  align-items: baseline;
  gap: var(--space-6);
  margin-bottom: var(--space-3);
  min-width: 0;
}
.lr-time {
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: var(--text-lg);
  letter-spacing: var(--tracking-wide);
  color: var(--color-text);
  white-space: nowrap;
}
.lr-id {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text-dim);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  min-width: 0;
}
.ledger-row:hover .lr-id { color: var(--color-text-muted); }

.lr-sub {
  display: flex;
  align-items: center;
  gap: var(--space-6);
  min-width: 0;
}
.lr-dots {
  display: inline-flex;
  gap: 4px;
  flex-shrink: 0;
}
.dot {
  width: 9px;
  height: 9px;
}
.dot.is-wolf { background: var(--color-blood); }
.dot.is-good { background: var(--color-text-muted); }
.dot.is-mid  { background: var(--color-gold-dim); }
.dot.is-dead { opacity: 0.28; }

.lr-meta {
  font-family: var(--font-mono);
  font-size: var(--text-xs);
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

/* 判决块 */
.lr-verdict {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 2px;
  padding-right: var(--space-6);
  border-right: var(--border-hair) solid var(--color-border);
}
.lv-camp {
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: var(--text-xl);
  letter-spacing: var(--tracking-wider);
}
.lr-verdict.is-good .lv-camp { color: var(--color-text-2); }
.lr-verdict.is-wolf .lv-camp { color: var(--color-blood-hover); }
.lv-latin {
  font-family: var(--font-mono);
  font-size: 9px;
  letter-spacing: var(--tracking-mono-md);
  color: var(--color-text-muted);
}
.lr-verdict.is-wolf .lv-latin { color: var(--color-blood); }

.lr-arrow {
  font-family: var(--font-serif-latin);
  font-size: var(--text-lg);
  color: var(--color-text-dim);
  text-align: center;
  transition: color var(--duration-fast) var(--ease-out),
              transform var(--duration-fast) var(--ease-out);
}
.ledger-row:hover .lr-arrow {
  color: var(--color-gold);
  transform: translateX(4px);
}

/* ============ 翻卷 ============ */
.paging {
  margin-top: var(--space-10);
  display: flex;
  align-items: center;
  justify-content: center;
  gap: var(--space-10);
}
.page-btn {
  padding: var(--space-3) var(--space-6);
  background: var(--color-surface-2);
  color: var(--color-text-2);
  font-family: var(--font-serif-cjk);
  font-size: var(--text-base);
  letter-spacing: var(--tracking-wider);
  transition: all var(--duration-fast) var(--ease-out);
}
.page-btn:hover:not(:disabled) { background: var(--color-surface-1); color: var(--color-gold); }
.page-btn:disabled { opacity: 0.3; cursor: not-allowed; }
.paging-meta {
  font-family: var(--font-mono);
  font-size: var(--text-xs);
  letter-spacing: var(--tracking-mono-md);
  color: var(--color-text-muted);
}

/* ============ 响应式 ============ */
@media (max-width: 1160px) {
  .page-head { flex-direction: column; align-items: flex-start; gap: var(--space-6); }
  .page-lede { text-align: left; }
  .ph-count { flex-direction: row; align-items: baseline; padding: 0; }
  .ph-count::before { display: none; }
  .pc-num { font-size: 56px; }
}
@media (max-width: 860px) {
  .ledger-row { grid-template-columns: minmax(0, 1fr) auto; }
  .lr-arrow { display: none; }
  .lr-id { display: none; }
}
</style>
