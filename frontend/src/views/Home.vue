<script setup>
import { ref, onMounted, watch } from 'vue'
import { statsApi } from '@/api'

/* ============ 角色数据(与后端 catalog 对齐的首页展示子集) ============ */

const wolves = [
  { num: '01', char: '狼', name: '狼人',   note: '夜间与同伴共谋一次袭击' },
  { num: '02', char: '王', name: '狼王',   note: '出局时可开枪带走一人' },
  { num: '03', char: '美', name: '狼美人', note: '首夜可魅惑一人 · 共赴黄泉' },
]

const goods = [
  { num: '04', char: '民', name: '村民',   note: '仅有一票之权 · 无夜技' },
  { num: '05', char: '预', name: '预言家', note: '每夜查验一人之阵营' },
  { num: '06', char: '巫', name: '女巫',   note: '解药、毒药 · 各限一次' },
  { num: '07', char: '猎', name: '猎人',   note: '出局时可开枪带走一人' },
  { num: '08', char: '守', name: '守卫',   note: '每夜守护一人免于袭击' },
  { num: '09', char: '狐', name: '狐狸',   note: '试查狼群 · 一错即失能' },
  { num: '10', char: '老', name: '长老',   note: '一命尚可 · 赦免于袭' },
  { num: '11', char: '圣', name: '圣徒',   note: '若遭放逐 · 民阵一败' },
  { num: '12', char: '痴', name: '白痴',   note: '免于放逐 · 但从此哑票' },
  { num: '13', char: '替', name: '替罪羊', note: '平票之日 · 代其受刑' },
]

const neutrals = [
  { num: '14', char: '丘', name: '丘比特', note: '首夜连情 · 共生共死' },
]

const allRoles = [...wolves, ...goods, ...neutrals]

const principles = [
  {
    num: 'I', title: '多模型智能推理',
    body: '每一位智能玩家可绑定不同大模型,思考、发言、投票、开枪皆走推理链;失败即写入 llm_failure 日志,而非静默随机兜底。',
  },
  {
    num: 'II', title: '八种人格倾向',
    body: '从勇敢领袖到佛系摆烂,人格影响发言节奏、投票偏好、技能取舍 —— 而非仅仅换一个名字。你与之博弈的是性情,而非算法。',
  },
  {
    num: 'III', title: '真人混座对局',
    body: '真人可自由选座,与智能玩家同桌博弈;WebSocket 按座位广播,断线自当前相位快照恢复 —— 上帝之权,以密钥授之。',
  },
]

const personalities = [
  { num: 'I',    name: '勇敢领袖', desc: '敢于发言 · 敢带节奏 · 愿拍板做决定' },
  { num: 'II',   name: '胆小细腻', desc: '谨慎观望 · 怕背锅 · 多以跟票为主' },
  { num: 'III',  name: '激进冲锋', desc: '强势发言 · 发起冲票 · 偏爱首战' },
  { num: 'IV',   name: '老谋深算', desc: '藏匿动机 · 图谋长期 · 惯于反打' },
  { num: 'V',    name: '佛系摆烂', desc: '随缘发言 · 不深推 · 少动杀心' },
  { num: 'VI',   name: '理性分析', desc: '善列信息 · 算票型 · 依概率决策' },
  { num: 'VII',  name: '疑心病重', desc: '对多数人保持怀疑 · 难被说服' },
  { num: 'VIII', name: '团结协作', desc: '追随可信任的队友 · 抱团稳票' },
]

/* ============ § 002 主从联动 + 视图切换 ============ */

const roleView = ref('grid')
const LS_KEY = 'moonlit.home.roleView'

const activeRole = ref(allRoles[0])

onMounted(() => {
  try {
    const saved = localStorage.getItem(LS_KEY)
    if (saved === 'grid' || saved === 'list') roleView.value = saved
  } catch (_) {}
})

watch(roleView, (v) => {
  try { localStorage.setItem(LS_KEY, v) } catch (_) {}
})

/* ============ § 003 性情 tab 条 ============ */

const activeTemper = ref(0)

/* ============ § 004 真实统计 ============ */

const stats = ref(null)

onMounted(async () => {
  try {
    const res = await statsApi.getOverview()
    stats.value = res.data
  } catch (_) { /* 后端不在时保持 null,区域显示占位 */ }
})

function fmtPct(x) {
  if (x == null) return '—'
  return (x * 100).toFixed(1)
}
function fmtNum(x) {
  if (x == null) return '—'
  return Number(x).toLocaleString('en-US')
}

/* 注意:activeRole 经 ref() 包成 reactive proxy 后与原对象不同引用,
 * includes/=== 按引用比对会失效 —— 一律按 num 判定。 */
const wolfNums = new Set(wolves.map(r => r.num))
const midNums  = new Set(neutrals.map(r => r.num))
function campOf(r) {
  if (wolfNums.has(r.num)) return 'wolf'
  if (midNums.has(r.num)) return 'mid'
  return 'good'
}
const campText = { wolf: 'WOLF · 狼阵', good: 'GOOD · 民阵', mid: 'MID · 中立' }
</script>

<template>
  <div class="home">

    <!-- ============ Hero ============ -->
    <section class="hero">
      <div class="dossier-strip anim-1">
        <div class="dossier-cell">
          <div class="dossier-label">CHAPTER</div>
          <div class="dossier-value">I · 月夜审判</div>
        </div>
        <div class="dossier-cell">
          <div class="dossier-label">ROLES</div>
          <div class="dossier-value">十四种身份</div>
        </div>
        <div class="dossier-cell">
          <div class="dossier-label">TEMPERS</div>
          <div class="dossier-value">八种性情</div>
        </div>
        <div class="dossier-cell">
          <div class="dossier-label">STATUS</div>
          <div class="dossier-value is-ready">待开局 · READY</div>
        </div>
      </div>

      <div class="hero-body">
        <div class="hero-copy">
          <div class="chapter-marker anim-2">CHAPTER · I · MOONLIT INQUEST</div>
          <h1 class="hero-title anim-3">月夜之审<br><span class="hero-title-accent">谁</span>人为狼</h1>
          <p class="hero-lede anim-4">
            十四种身份,八种性情。自月出至天明,一场无声的审判 ——
            每一句发言、每一次抬手,皆存于卷,以待复盘。
          </p>
          <div class="hero-cta anim-5">
            <router-link to="/setup" class="btn btn-primary">开始对局</router-link>
            <router-link to="/history" class="btn btn-ghost">翻阅归档</router-link>
          </div>
          <div class="scroll-hint anim-6" aria-hidden="true">
            <span class="rule"></span>
            <span class="fleur">✦</span>
            <span>SCROLL BELOW · 卷 页 之 内</span>
          </div>
        </div>

        <!-- 右:黑石浮雕狼头 + 背后血月光晕 -->
        <div class="hero-visual anim-4" aria-hidden="true">
          <div class="moon-glow"></div>
          <img class="wolf-relief" src="/hero-wolf.png" alt="" />
          <div class="visual-caption">
            <span class="vc-left">LUNA SANGUINEA · 血月当空</span>
            <span class="vc-right">◐ WAXING</span>
          </div>
        </div>
      </div>
    </section>

    <!-- ============ § 001 · 此局何以不同(编辑部式,静) ============ -->
    <section class="section">
      <div class="section-head">
        <span class="section-num">§ 001</span>
        <h2 class="section-title">此局何以不同</h2>
        <span class="section-rule"></span>
      </div>
      <div class="principles-flow">
        <p class="principles-intro">
          这不是脚本化的假博弈。每一位智者背后是真实的推理链,
          每一场对局都留有完整卷宗 —— 可复盘,可对质,可归档。
        </p>
        <div class="principle-rows">
          <article v-for="p in principles" :key="p.num" class="p-row">
            <div class="p-numeral">{{ p.num }}</div>
            <div class="p-body">
              <h3 class="p-title">{{ p.title }}</h3>
              <p class="p-text">{{ p.body }}</p>
            </div>
          </article>
        </div>
      </div>
    </section>

    <!-- ============ § 002 · 十四种身份(主角段,主从联动) ============ -->
    <section class="section section-roles">
      <div class="section-head">
        <span class="section-num">§ 002</span>
        <h2 class="section-title">十四种身份</h2>
        <span class="section-rule"></span>
        <div class="view-toggle" role="tablist" aria-label="身份视图">
          <button
            type="button" role="tab"
            :aria-selected="roleView === 'grid'"
            class="view-toggle-btn" :class="{ 'is-active': roleView === 'grid' }"
            @click="roleView = 'grid'"
          >案 台</button>
          <button
            type="button" role="tab"
            :aria-selected="roleView === 'list'"
            class="view-toggle-btn" :class="{ 'is-active': roleView === 'list' }"
            @click="roleView = 'list'"
          >索 引</button>
        </div>
      </div>

      <!-- 案台 · 左大详情 + 右密集格,悬停联动 -->
      <div v-if="roleView === 'grid'" class="role-stage">
        <div class="role-detail" :class="`is-${campOf(activeRole)}`">
          <div class="rd-meta">
            <span class="rd-num">№ {{ activeRole.num }}</span>
            <span class="rd-camp">{{ campText[campOf(activeRole)] }}</span>
          </div>
          <div class="rd-glyph">{{ activeRole.char }}</div>
          <div class="rd-name">{{ activeRole.name }}</div>
          <div class="rd-rule"></div>
          <div class="rd-note-label">夜 之 权 柄</div>
          <p class="rd-note">{{ activeRole.note }}</p>
        </div>

        <div class="role-mini-grid">
          <button
            v-for="r in allRoles"
            :key="r.num"
            type="button"
            class="role-cell"
            :class="[`is-${campOf(r)}`, { 'is-active': activeRole.num === r.num }]"
            @mouseenter="activeRole = r"
            @focus="activeRole = r"
            @click="activeRole = r"
          >
            <span class="cell-num">{{ r.num }}</span>
            <span class="cell-glyph">{{ r.char }}</span>
            <span class="cell-name">{{ r.name }}</span>
          </button>
        </div>
      </div>

      <!-- 索引 · 表格 -->
      <div v-else class="role-index">
        <div class="role-index-head">
          <div>№</div><div>字</div><div>身 份</div><div>阵 营</div><div>夜 之 权 柄</div>
        </div>
        <div v-for="r in allRoles" :key="r.num" class="role-index-row" :class="`is-${campOf(r)}`">
          <div class="ri-num">{{ r.num }}</div>
          <div class="ri-char">{{ r.char }}</div>
          <div class="ri-name">{{ r.name }}</div>
          <div class="ri-camp">{{ campText[campOf(r)] }}</div>
          <div class="ri-note">{{ r.note }}</div>
        </div>
      </div>

      <div class="role-summary">
        <span class="summary-rule"></span>
        <span class="sw">WOLF · {{ wolves.length }}</span>
        <span class="summary-sep">/</span>
        <span>GOOD · {{ goods.length }}</span>
        <span class="summary-sep">/</span>
        <span class="sm">MID · {{ neutrals.length }}</span>
        <span class="summary-rule long"></span>
      </div>
    </section>

    <!-- ============ § 003 · 八种性情(tab 细带,紧) ============ -->
    <section class="section">
      <div class="section-head">
        <span class="section-num">§ 003</span>
        <h2 class="section-title">八种性情</h2>
        <span class="section-rule"></span>
      </div>
      <div class="temper-tabs" role="tablist" aria-label="性情">
        <button
          v-for="(p, i) in personalities"
          :key="p.num"
          type="button" role="tab"
          :aria-selected="activeTemper === i"
          class="temper-tab"
          :class="{ 'is-active': activeTemper === i }"
          @mouseenter="activeTemper = i"
          @focus="activeTemper = i"
          @click="activeTemper = i"
        >
          <span class="tt-num">{{ p.num }}</span>
          <span class="tt-name">{{ p.name }}</span>
        </button>
      </div>
      <div class="temper-display">
        <span class="td-fleur" aria-hidden="true">✦</span>
        <p class="td-desc">
          <span class="td-name">{{ personalities[activeTemper].name }}</span>
          <span class="td-sep">——</span>
          {{ personalities[activeTemper].desc }}
        </p>
      </div>
    </section>

    <!-- ============ § 004 · 至今归档(破容器全宽色带) ============ -->
    <section class="tally-band">
      <div class="tally-inner">
        <div class="section-head tally-head">
          <span class="section-num">§ 004</span>
          <h2 class="section-title">至今归档</h2>
          <span class="section-rule"></span>
          <div class="tally-note" v-if="stats">LIVE · 卷宗实录</div>
        </div>
        <div class="tally-row">
          <div class="tally-cell">
            <div class="tally-label">对 局 归 档</div>
            <div class="tally-value">{{ stats ? fmtNum(stats.total_games) : '—' }}</div>
          </div>
          <div class="tally-cell">
            <div class="tally-label">昼 夜 阶 段</div>
            <div class="tally-value">{{ stats ? fmtNum(stats.total_rounds) : '—' }}</div>
          </div>
          <div class="tally-cell">
            <div class="tally-label">狼 阵 胜 率</div>
            <div class="tally-value is-blood">{{ stats ? fmtPct(stats.wolf_win_rate) : '—' }}<span v-if="stats" class="tally-unit">%</span></div>
          </div>
          <div class="tally-cell">
            <div class="tally-label">民 阵 胜 率</div>
            <div class="tally-value">{{ stats ? fmtPct(stats.good_win_rate) : '—' }}<span v-if="stats" class="tally-unit">%</span></div>
          </div>
        </div>
      </div>
    </section>

    <!-- ============ 终章 · CTA ============ -->
    <section class="closing">
      <div class="closing-fleur" aria-hidden="true">✦</div>
      <h2 class="closing-line">月已升起,<span class="accent">座次</span>未定。</h2>
      <p class="closing-sub">立一场案,看智者们如何自辩。</p>
      <router-link to="/setup" class="btn btn-primary">开始对局</router-link>
    </section>

  </div>
</template>

<style scoped>
.home {
  max-width: var(--page-max);
  margin: 0 auto;
  padding: 0 var(--page-pad-x);
  color: var(--color-text);
  overflow-x: clip; /* 全宽色带用 50vw 负边距破容器,防止细微横向滚动 */
}

/* ============ 入场动画 ============ */
@keyframes fadeUp {
  from { opacity: 0; transform: translateY(14px); }
  to   { opacity: 1; transform: none; }
}
.anim-1, .anim-2, .anim-3, .anim-4, .anim-5, .anim-6 {
  opacity: 0;
  animation: fadeUp var(--duration-slow) var(--ease-out) forwards;
}
.anim-1 { animation-delay: 40ms; }
.anim-2 { animation-delay: 120ms; }
.anim-3 { animation-delay: 200ms; }
.anim-4 { animation-delay: 300ms; }
.anim-5 { animation-delay: 400ms; }
.anim-6 { animation-delay: 520ms; }

/* ============ Hero ============ */
.hero {
  padding: var(--space-12) 0 var(--space-22);
  border-bottom: var(--border-hair) solid var(--color-border);
}

.dossier-strip {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: var(--space-3);
  margin-bottom: var(--space-16);
  font-family: var(--font-mono);
}
.dossier-cell {
  padding: var(--space-4) var(--space-6);
  background: var(--color-surface-2);
  border-left: 2px solid var(--color-border-strong);
}
.dossier-label {
  font-size: 9px;
  letter-spacing: var(--tracking-mono-md);
  color: var(--color-text-muted);
  margin-bottom: var(--space-2);
}
.dossier-value {
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: var(--text-md);
  letter-spacing: var(--tracking-wide);
  color: var(--color-text);
}
.dossier-value.is-ready { color: var(--color-gold); }

.hero-body {
  display: grid;
  grid-template-columns: 1.25fr 1fr;
  gap: var(--space-16);
  align-items: center;
}

.chapter-marker {
  font-family: var(--font-mono);
  font-size: var(--text-sm);
  letter-spacing: var(--tracking-mono-xl);
  color: var(--color-gold);
  margin-bottom: var(--space-8);
}

.hero-title {
  font-family: var(--font-serif);
  font-weight: 500;
  font-size: clamp(64px, 8.6vw, var(--text-hero));
  line-height: var(--leading-tight);
  letter-spacing: var(--tracking-wide);
  color: var(--color-text);
  margin-bottom: var(--space-10);
  text-shadow: 0 0 80px rgba(139, 30, 26, 0.25);
}
.hero-title-accent { color: var(--color-blood-hover); }

.hero-lede {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-xl);
  line-height: var(--leading-relaxed);
  color: var(--color-text-2);
  max-width: 600px;
  margin-bottom: var(--space-12);
}

.hero-cta {
  display: flex;
  gap: var(--space-4);
  margin-bottom: var(--space-22);
}
.btn {
  display: inline-flex;
  align-items: center;
  padding: var(--space-4) var(--space-8);
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: var(--text-base);
  letter-spacing: var(--tracking-widest);
  text-decoration: none;
  transition: all var(--duration-normal) var(--ease-out);
}
.btn-primary {
  background: var(--color-blood);
  color: var(--color-text);
  box-shadow: 0 0 0 0 rgba(165, 50, 42, 0);
}
.btn-primary:hover {
  background: var(--color-blood-hover);
  box-shadow: 0 0 28px 2px rgba(165, 50, 42, 0.35);
}
.btn-ghost {
  border: var(--border-hair) solid var(--color-border-strong);
  color: var(--color-text);
  background: var(--color-surface-2);
}
.btn-ghost:hover {
  border-color: var(--color-gold);
  color: var(--color-gold);
  background: var(--color-bg);
}

.scroll-hint {
  display: flex;
  align-items: center;
  gap: var(--space-5);
  color: var(--color-text-muted);
  font-family: var(--font-mono);
  font-size: var(--text-xs);
  letter-spacing: var(--tracking-mono-lg);
}
.scroll-hint .rule { width: 72px; height: 1px; background: var(--color-border-strong); }
.scroll-hint .fleur { color: var(--color-gold); }

/* Hero 右:浮雕 + 血月光晕 */
.hero-visual {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 480px;
}
.moon-glow {
  position: absolute;
  width: 500px;
  height: 500px;
  border-radius: 50%;
  background: radial-gradient(circle,
    rgba(165, 50, 42, 0.28) 0%,
    rgba(139, 30, 26, 0.16) 38%,
    rgba(42, 8, 6, 0.06) 62%,
    transparent 75%);
  filter: blur(2px);
  animation: moonPulse 7s ease-in-out infinite;
}
@keyframes moonPulse {
  0%, 100% { opacity: 0.85; transform: scale(1); }
  50%      { opacity: 1;    transform: scale(1.04); }
}
.wolf-relief {
  position: relative;
  width: 440px;
  height: auto;
  -webkit-mask-image: radial-gradient(ellipse 72% 72% at center, black 55%, transparent 98%);
  mask-image: radial-gradient(ellipse 72% 72% at center, black 55%, transparent 98%);
  filter: contrast(1.04) brightness(0.96);
}
.visual-caption {
  position: absolute;
  bottom: 0;
  left: 0;
  right: 0;
  display: flex;
  justify-content: space-between;
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-lg);
  color: var(--color-text-muted);
}
.visual-caption .vc-right { color: var(--color-gold); }

/* ============ Section 通用 ============ */
.section {
  padding: var(--space-20) 0;
  border-bottom: var(--border-hair) solid var(--color-border);
}
.section-head {
  display: flex;
  align-items: baseline;
  gap: var(--space-8);
  margin-bottom: var(--space-12);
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
  font-size: var(--text-3xl);
  letter-spacing: var(--tracking-wide);
  color: var(--color-text);
}
.section-rule { flex: 1; height: 1px; background: var(--color-border-strong); }

/* ============ § 001 · 编辑部式条目:左引言 + 右条目流 ============ */
.principles-flow {
  display: grid;
  grid-template-columns: 340px minmax(0, 1fr);
  gap: var(--space-16);
  align-items: start;
}
.principles-intro {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-lg);
  line-height: var(--leading-loose);
  color: var(--color-text-2);
  padding-top: var(--space-5);
  border-top: 2px solid var(--color-gold);
}
.principle-rows { display: flex; flex-direction: column; }
.p-row {
  display: grid;
  grid-template-columns: 88px minmax(0, 1fr);
  gap: var(--space-6);
  padding: var(--space-7) 0;
  border-top: var(--border-hair) solid var(--color-border-strong);
}
.p-row:first-child { border-top-color: var(--color-border); }
.p-numeral {
  font-family: var(--font-serif-latin);
  font-weight: 500;
  font-size: var(--text-4xl);
  line-height: 0.9;
  color: var(--color-gold);
}
.p-title {
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: var(--text-xl);
  color: var(--color-text);
  letter-spacing: var(--tracking-wide);
  margin-bottom: var(--space-3);
}
.p-text {
  font-family: var(--font-sans);
  font-size: var(--text-md);
  line-height: var(--leading-loose);
  color: var(--color-text-2);
  max-width: 640px;
}

/* ============ § 002 · 主从联动 ============ */
.view-toggle {
  display: flex;
  border: var(--border-hair) solid var(--color-border-strong);
}
.view-toggle-btn {
  padding: 8px 18px;
  color: var(--color-text-muted);
  font-family: var(--font-serif-cjk);
  font-size: var(--text-base);
  letter-spacing: var(--tracking-wider);
  border-right: var(--border-hair) solid var(--color-border-strong);
  transition: all var(--duration-fast) var(--ease-out);
}
.view-toggle-btn:last-child { border-right: none; }
.view-toggle-btn:hover { color: var(--color-text-2); }
.view-toggle-btn.is-active { color: var(--color-text); background: var(--color-surface-2); }

.role-stage {
  display: grid;
  grid-template-columns: 340px minmax(0, 1fr);
  gap: var(--space-3);
  align-items: stretch;
}

/* 左:大详情面板 */
.role-detail {
  background: var(--color-surface-2);
  border-left: 2px solid var(--color-border-strong);
  padding: var(--space-8) var(--space-8) var(--space-9);
  display: flex;
  flex-direction: column;
}
.role-detail.is-wolf { border-left-color: var(--color-blood-hover); }
.role-detail.is-good { border-left-color: var(--color-text-2); }
.role-detail.is-mid  { border-left-color: var(--color-gold); }
.rd-meta {
  display: flex;
  justify-content: space-between;
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-md);
  color: var(--color-text-muted);
  margin-bottom: var(--space-8);
}
.role-detail.is-wolf .rd-camp { color: var(--color-faction-wolf); }
.role-detail.is-good .rd-camp { color: var(--color-text-2); }
.role-detail.is-mid  .rd-camp { color: var(--color-faction-mid); }
.rd-glyph {
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: 128px;
  line-height: 1;
  margin-bottom: var(--space-6);
}
.role-detail.is-wolf .rd-glyph { color: var(--color-faction-wolf); text-shadow: 0 0 48px rgba(165,50,42,0.4); }
.role-detail.is-good .rd-glyph { color: var(--color-faction-good); text-shadow: 0 0 48px rgba(232,220,203,0.12); }
.role-detail.is-mid  .rd-glyph { color: var(--color-faction-mid);  text-shadow: 0 0 48px rgba(201,162,74,0.35); }
.rd-name {
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: var(--text-3xl);
  color: var(--color-text);
  letter-spacing: var(--tracking-wider);
  margin-bottom: var(--space-6);
}
.rd-rule {
  width: 56px;
  height: 1px;
  background: var(--color-border-strong);
  margin-bottom: var(--space-6);
}
.rd-note-label {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-lg);
  color: var(--color-gold);
  margin-bottom: var(--space-3);
}
.rd-note {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-lg);
  line-height: var(--leading-relaxed);
  color: var(--color-text-2);
  margin-top: auto;
}

/* 右:密集格 7×2 */
.role-mini-grid {
  display: grid;
  grid-template-columns: repeat(7, 1fr);
  grid-auto-rows: 1fr;
  gap: var(--space-3);
}
.role-cell {
  background: var(--color-surface-2);
  border-bottom: 2px solid transparent;
  padding: var(--space-5) var(--space-2) var(--space-4);
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: var(--space-2);
  transition: background var(--duration-fast) var(--ease-out),
              border-color var(--duration-fast) var(--ease-out);
}
.role-cell:hover { background: var(--color-surface-1); }
.role-cell.is-active { background: var(--color-surface-1); }
.role-cell.is-active.is-wolf { border-bottom-color: var(--color-blood-hover); }
.role-cell.is-active.is-good { border-bottom-color: var(--color-text-2); }
.role-cell.is-active.is-mid  { border-bottom-color: var(--color-gold); }
.cell-num {
  font-family: var(--font-mono);
  font-size: 9px;
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text-muted);
}
.cell-glyph {
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: 34px;
  line-height: 1.1;
}
.role-cell.is-wolf .cell-glyph { color: var(--color-faction-wolf); }
.role-cell.is-good .cell-glyph { color: var(--color-faction-good); }
.role-cell.is-mid  .cell-glyph { color: var(--color-faction-mid); }
.cell-name {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  color: var(--color-text-2);
  letter-spacing: var(--tracking-wide);
}
.role-cell.is-active .cell-name { color: var(--color-text); }

/* 索引表 */
.role-index-head {
  display: grid;
  grid-template-columns: 64px 88px 1fr 160px 2fr;
  padding: var(--space-4) var(--space-6);
  border-top: var(--border-hair) solid var(--color-gold);
  border-bottom: var(--border-hair) solid var(--color-border-strong);
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-md);
  color: var(--color-gold);
}
.role-index-row {
  display: grid;
  grid-template-columns: 64px 88px 1fr 160px 2fr;
  padding: var(--space-5) var(--space-6);
  align-items: center;
  background: transparent;
  transition: background var(--duration-fast) var(--ease-out);
}
.role-index-row:nth-child(even) { background: var(--color-surface-3); }
.role-index-row:hover { background: var(--color-surface-2); }
.ri-num {
  font-family: var(--font-mono);
  font-size: var(--text-sm);
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text-muted);
}
.ri-char {
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: 32px;
  line-height: 1;
}
.role-index-row.is-wolf .ri-char { color: var(--color-faction-wolf); }
.role-index-row.is-good .ri-char { color: var(--color-text); }
.role-index-row.is-mid  .ri-char { color: var(--color-faction-mid); }
.ri-name {
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: var(--text-lg);
  color: var(--color-text);
  letter-spacing: var(--tracking-wide);
}
.ri-camp {
  font-family: var(--font-mono);
  font-size: 11px;
  letter-spacing: var(--tracking-mono-md);
}
.role-index-row.is-wolf .ri-camp { color: var(--color-faction-wolf); }
.role-index-row.is-good .ri-camp { color: var(--color-text-2); }
.role-index-row.is-mid  .ri-camp { color: var(--color-faction-mid); }
.ri-note {
  font-family: var(--font-sans);
  font-size: var(--text-base);
  color: var(--color-text-2);
}

.role-summary {
  margin-top: var(--space-8);
  display: flex;
  align-items: center;
  gap: var(--space-4);
  color: var(--color-text-muted);
  font-family: var(--font-mono);
  font-size: var(--text-xs);
  letter-spacing: var(--tracking-mono-md);
}
.role-summary .summary-rule { width: 80px; height: 1px; background: var(--color-border-strong); }
.role-summary .summary-rule.long { flex: 1; }
.role-summary .summary-sep { color: var(--color-gold); }
.role-summary .sw { color: var(--color-faction-wolf); }
.role-summary .sm { color: var(--color-faction-mid); }

/* ============ § 003 · 性情 tab 细带 ============ */
.temper-tabs {
  display: grid;
  grid-template-columns: repeat(8, 1fr);
  border-top: var(--border-hair) solid var(--color-border-strong);
  border-bottom: var(--border-hair) solid var(--color-border-strong);
}
.temper-tab {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: var(--space-2);
  padding: var(--space-6) var(--space-2) var(--space-5);
  border-bottom: 2px solid transparent;
  margin-bottom: -1px; /* 压住容器下边线,激活色条与外框重合 */
  transition: background var(--duration-fast) var(--ease-out),
              border-color var(--duration-fast) var(--ease-out);
}
.temper-tab:hover { background: var(--color-surface-3); }
.temper-tab.is-active {
  background: var(--color-surface-2);
  border-bottom-color: var(--color-gold);
}
.tt-num {
  font-family: var(--font-serif-latin);
  font-weight: 500;
  font-size: var(--text-lg);
  line-height: 1;
  color: var(--color-text-muted);
}
.temper-tab.is-active .tt-num { color: var(--color-gold); }
.tt-name {
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: var(--text-base);
  letter-spacing: var(--tracking-wide);
  color: var(--color-text-2);
}
.temper-tab.is-active .tt-name { color: var(--color-text); }

.temper-display {
  display: flex;
  align-items: baseline;
  gap: var(--space-5);
  padding: var(--space-8) var(--space-2) 0;
}
.td-fleur { color: var(--color-gold); font-size: var(--text-sm); }
.td-desc {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-xl);
  line-height: var(--leading-relaxed);
  color: var(--color-text-2);
  letter-spacing: var(--tracking-wide);
}
.td-name { color: var(--color-text); font-weight: 500; }
.td-sep { color: var(--color-gold); margin: 0 var(--space-2); }

/* ============ § 004 · 全宽色带 ============ */
.tally-band {
  margin: 0 calc(50% - 50vw);
  background: var(--color-surface-3);
  border-top: var(--border-hair) solid var(--color-border-strong);
  border-bottom: var(--border-hair) solid var(--color-border-strong);
  position: relative;
  overflow: hidden;
}
.tally-band::before {
  content: '';
  position: absolute;
  inset: 0;
  pointer-events: none;
  background: radial-gradient(ellipse 55% 120% at 82% 50%,
    rgba(139, 30, 26, 0.12) 0%, transparent 65%);
}
.tally-inner {
  max-width: var(--page-max);
  margin: 0 auto;
  padding: var(--space-18) var(--page-pad-x);
  position: relative;
}
.tally-head { margin-bottom: var(--space-14); }
.tally-note {
  font-family: var(--font-mono);
  font-size: var(--text-xs);
  letter-spacing: var(--tracking-mono-md);
  color: var(--color-gold);
}
.tally-row {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
}
.tally-cell {
  padding: 0 var(--space-10);
  border-left: var(--border-hair) solid var(--color-border-strong);
}
.tally-cell:first-child { border-left: none; padding-left: 0; }
.tally-label {
  font-family: var(--font-mono);
  font-size: var(--text-xs);
  letter-spacing: var(--tracking-mono-lg);
  color: var(--color-gold);
  margin-bottom: var(--space-6);
}
.tally-value {
  font-family: var(--font-serif-latin);
  font-weight: 500;
  font-size: 92px;
  line-height: 1;
  color: var(--color-text);
}
.tally-value.is-blood { color: var(--color-faction-wolf); text-shadow: 0 0 42px rgba(165,50,42,0.3); }
.tally-unit { font-size: 40px; }

/* ============ 终章 CTA ============ */
.closing {
  padding: var(--space-24) 0 var(--space-22);
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
  gap: var(--space-6);
}
.closing-fleur { color: var(--color-gold); font-size: var(--text-lg); }
.closing-line {
  font-family: var(--font-serif);
  font-weight: 500;
  font-size: var(--text-4xl);
  letter-spacing: var(--tracking-wider);
  color: var(--color-text);
}
.closing-line .accent { color: var(--color-blood-hover); }
.closing-sub {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-lg);
  color: var(--color-text-muted);
  letter-spacing: var(--tracking-wide);
  margin-bottom: var(--space-4);
}

/* ============ 响应式 ============ */
@media (max-width: 1160px) {
  .hero-body { grid-template-columns: 1fr; }
  .hero-visual { min-height: 380px; }
  .principles-flow { grid-template-columns: 1fr; gap: var(--space-8); }
  .role-stage { grid-template-columns: 1fr; }
  .role-mini-grid { grid-template-columns: repeat(7, 1fr); }
  .temper-tabs { grid-template-columns: repeat(4, 1fr); }
  .tally-row { grid-template-columns: repeat(2, 1fr); row-gap: var(--space-12); }
  .tally-cell:nth-child(3) { border-left: none; padding-left: 0; }
}
</style>
