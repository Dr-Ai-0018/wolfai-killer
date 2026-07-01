<script setup>
import { ref, onMounted, watch } from 'vue'

/* ============ 数据 ============
 * 后端 catalog.py 定义了 20 种角色,首页仅展示当前板子上启用的 14 种。
 * 后续接 configApi.getRoles() 从后端拉,先内联。
 */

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

/* ============ 交互 ============ */

// § 002 视图切换 —— 宫格 / 索引
const roleView = ref('grid')   // 'grid' | 'list'
const LS_KEY = 'moonlit.home.roleView'

onMounted(() => {
  try {
    const saved = localStorage.getItem(LS_KEY)
    if (saved === 'grid' || saved === 'list') roleView.value = saved
  } catch (_) { /* localStorage 不可用则用默认 */ }
})

watch(roleView, (v) => {
  try { localStorage.setItem(LS_KEY, v) } catch (_) {}
})

/* ============ 案卷首部数据 ============ */

const dossierMeta = [
  { key: 'chapter', label: 'CHAPTER',  value: 'I · MOONLIT INQUEST' },
  { key: 'roles',   label: 'TABLE',    value: '十四位 · IN CASE' },
  { key: 'tempers', label: 'TEMPERS',  value: '八种 · TEMPERAMENTS' },
  { key: 'status',  label: 'STATUS',   value: '待开局 · READY' },
]
</script>

<template>
  <div class="home">

    <!-- ============ Hero ============ -->
    <section class="hero">
      <!-- 案卷首部元数据条:CHAPTER / TABLE / TEMPERS / STATUS -->
      <div class="dossier-strip">
        <div v-for="item in dossierMeta" :key="item.key" class="dossier-cell">
          <div class="dossier-label">{{ item.label }}</div>
          <div class="dossier-value">{{ item.value }}</div>
        </div>
      </div>

      <div class="hero-body">
        <!-- 左:主标 + 副标 + CTA -->
        <div class="hero-copy">
          <div class="chapter-marker">CHAPTER · I · MOONLIT INQUEST</div>
          <h1 class="hero-title">月夜之审<br><span class="hero-title-accent">谁</span>人为狼</h1>
          <p class="hero-lede">
            十四种身份,八种性情。自月出至天明,一场无声的审判 ——
            每一句发言、每一次抬手,皆存于卷,以待复盘。
          </p>
          <div class="hero-cta">
            <router-link to="/setup" class="btn btn-primary">开始对局</router-link>
            <router-link to="/history" class="btn btn-ghost">阅览角色</router-link>
          </div>
          <div class="scroll-hint" aria-hidden="true">
            <span class="rule"></span>
            <span class="fleur">✦</span>
            <span>SCROLL BELOW · 卷 页 之 内</span>
          </div>
        </div>

        <!-- 右:血月圆盘(纯 CSS)+ 四角天象标记 -->
        <div class="hero-moon-frame" aria-hidden="true">
          <div class="moon-corner tl">I · LUNA SANGUINEA</div>
          <div class="moon-corner tr">◐ WAXING</div>
          <div class="blood-moon"></div>
          <div class="moon-corner bl">DECL · 42° 21′ 06″</div>
          <div class="moon-corner br">RA · 21H 12M</div>
        </div>
      </div>
    </section>

    <!-- ============ § 001 · 此局何以不同 ============ -->
    <section class="section">
      <div class="section-head">
        <span class="section-num">§ 001</span>
        <h2 class="section-title">此局何以不同</h2>
        <span class="section-rule"></span>
      </div>
      <div class="principles">
        <article class="principle">
          <div class="principle-numeral">I</div>
          <h3 class="principle-title">多模型智能推理</h3>
          <p class="principle-body">
            每一位智能玩家可绑定不同大模型,思考、发言、投票、开枪皆走推理链;
            失败即写入 <code>llm_failure</code> 日志,而非静默随机兜底。
          </p>
        </article>
        <article class="principle">
          <div class="principle-numeral">II</div>
          <h3 class="principle-title">八种人格倾向</h3>
          <p class="principle-body">
            从勇敢领袖到佛系摆烂,人格影响发言节奏、投票偏好、技能取舍 ——
            而非仅仅换一个名字。你与之博弈的是性情,而非算法。
          </p>
        </article>
        <article class="principle">
          <div class="principle-numeral">III</div>
          <h3 class="principle-title">真人混座对局</h3>
          <p class="principle-body">
            真人可自由选座,与智能玩家同桌博弈;WebSocket 按座位广播,
            断线自当前相位快照恢复 —— 上帝之权,以密钥授之。
          </p>
        </article>
      </div>
    </section>

    <!-- ============ § 002 · 十四种身份 ============ -->
    <section class="section">
      <div class="section-head">
        <span class="section-num">§ 002</span>
        <h2 class="section-title">十四种身份</h2>
        <span class="section-rule"></span>
        <div class="view-toggle" role="tablist" aria-label="身份视图">
          <button
            type="button"
            role="tab"
            :aria-selected="roleView === 'grid'"
            class="view-toggle-btn"
            :class="{ 'is-active': roleView === 'grid' }"
            @click="roleView = 'grid'"
          >宫格</button>
          <button
            type="button"
            role="tab"
            :aria-selected="roleView === 'list'"
            class="view-toggle-btn"
            :class="{ 'is-active': roleView === 'list' }"
            @click="roleView = 'list'"
          >索引</button>
        </div>
      </div>

      <!-- 宫格视图(1A · 7 列 × 2 行) -->
      <div v-if="roleView === 'grid'" class="role-grid">
        <div
          v-for="r in allRoles"
          :key="r.num"
          class="role-card"
          :class="{
            'is-wolf': wolves.includes(r),
            'is-good': goods.includes(r),
            'is-mid':  neutrals.includes(r),
          }"
        >
          <div class="role-num">{{ r.num }}</div>
          <div class="role-glyph">{{ r.char }}</div>
          <div class="role-name">{{ r.name }}</div>
          <div class="role-camp">
            <template v-if="wolves.includes(r)">WOLF · 狼阵</template>
            <template v-else-if="goods.includes(r)">GOOD · 民阵</template>
            <template v-else>MID · 中立</template>
          </div>
          <div class="role-note">{{ r.note }}</div>
        </div>
      </div>

      <!-- 索引视图(1B · 表格) -->
      <div v-else class="role-index">
        <div class="role-index-head">
          <div>№</div>
          <div>字</div>
          <div>身 份</div>
          <div>阵 营</div>
          <div>夜 之 权 柄</div>
        </div>
        <div
          v-for="r in allRoles"
          :key="r.num"
          class="role-index-row"
          :class="{
            'is-wolf': wolves.includes(r),
            'is-good': goods.includes(r),
            'is-mid':  neutrals.includes(r),
          }"
        >
          <div class="ri-num">{{ r.num }}</div>
          <div class="ri-char">{{ r.char }}</div>
          <div class="ri-name">{{ r.name }}</div>
          <div class="ri-camp">
            <template v-if="wolves.includes(r)">WOLF · 狼阵</template>
            <template v-else-if="goods.includes(r)">GOOD · 民阵</template>
            <template v-else>MID · 中立</template>
          </div>
          <div class="ri-note">{{ r.note }}</div>
        </div>
      </div>

      <div class="role-summary">
        <span class="summary-rule"></span>
        <span>WOLF · {{ wolves.length }}</span>
        <span class="summary-sep">/</span>
        <span>GOOD · {{ goods.length }}</span>
        <span class="summary-sep">/</span>
        <span>MID · {{ neutrals.length }}</span>
        <span class="summary-rule long"></span>
      </div>
    </section>

    <!-- ============ § 003 · 八种性情 ============ -->
    <section class="section">
      <div class="section-head">
        <span class="section-num">§ 003</span>
        <h2 class="section-title">八种性情</h2>
        <span class="section-rule"></span>
      </div>
      <div class="temper-grid">
        <article v-for="p in personalities" :key="p.num" class="temper-card">
          <div class="temper-num">{{ p.num }}</div>
          <h3 class="temper-name">{{ p.name }}</h3>
          <p class="temper-desc">{{ p.desc }}</p>
        </article>
      </div>
    </section>

    <!-- ============ § 004 · 至今归档 ============ -->
    <section class="section section-tally">
      <div class="section-head">
        <span class="section-num">§ 004</span>
        <h2 class="section-title">至今归档</h2>
        <span class="section-rule"></span>
      </div>
      <div class="tally-grid">
        <div class="tally-cell">
          <div class="tally-label">对 局 归 档</div>
          <div class="tally-value">328</div>
        </div>
        <div class="tally-cell">
          <div class="tally-label">昼 夜 阶 段</div>
          <div class="tally-value">1,472</div>
        </div>
        <div class="tally-cell">
          <div class="tally-label">狼 阵 胜 率</div>
          <div class="tally-value is-blood">47.2<span class="tally-unit">%</span></div>
        </div>
        <div class="tally-cell">
          <div class="tally-label">民 阵 胜 率</div>
          <div class="tally-value">52.8<span class="tally-unit">%</span></div>
        </div>
      </div>
    </section>

  </div>
</template>

<style scoped>
.home {
  max-width: var(--page-max);
  margin: 0 auto;
  padding: 0 var(--page-pad-x);
  color: var(--color-text);
}

/* ============ Hero ============ */
.hero {
  padding: var(--space-14) 0 var(--space-25);
  border-bottom: var(--border-hair) solid var(--color-border);
}

.dossier-strip {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  border: var(--border-hair) solid var(--color-border-strong);
  font-family: var(--font-mono);
  margin-bottom: var(--space-16);
}
.dossier-cell {
  padding: var(--space-4) var(--space-6);
  border-right: var(--border-hair) solid var(--color-border-strong);
}
.dossier-cell:last-child { border-right: none; }
.dossier-label {
  font-size: 9px;
  letter-spacing: var(--tracking-mono-md);
  color: var(--color-text-muted);
  margin-bottom: var(--space-1);
}
.dossier-value {
  font-size: var(--text-base);
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-gold);
}

.hero-body {
  display: grid;
  grid-template-columns: 1.35fr 1fr;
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
  font-size: var(--text-hero);
  line-height: var(--leading-tight);
  letter-spacing: var(--tracking-wide);
  color: var(--color-text);
  margin-bottom: var(--space-11);
}
.hero-title-accent { color: var(--color-blood); }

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
  margin-bottom: var(--space-25);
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
  transition: background var(--duration-fast) var(--ease-out),
              border-color var(--duration-fast) var(--ease-out),
              color var(--duration-fast) var(--ease-out);
}
.btn-primary {
  background: var(--color-blood);
  color: var(--color-text);
}
.btn-primary:hover { background: var(--color-blood-hover); }
.btn-ghost {
  border: var(--border-hair) solid var(--color-border-strong);
  color: var(--color-text);
}
.btn-ghost:hover { border-color: var(--color-gold); color: var(--color-gold); }

.scroll-hint {
  display: flex;
  align-items: center;
  gap: var(--space-5);
  color: var(--color-text-muted);
  font-family: var(--font-mono);
  font-size: var(--text-xs);
  letter-spacing: var(--tracking-mono-lg);
}
.scroll-hint .rule {
  width: 72px;
  height: 1px;
  background: var(--color-border-strong);
}
.scroll-hint .fleur { color: var(--color-gold); }

/* Hero 右侧血月 */
.hero-moon-frame {
  position: relative;
  height: 520px;
  display: flex;
  align-items: center;
  justify-content: center;
  border: var(--border-hair) solid var(--color-border);
}
.moon-corner {
  position: absolute;
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-lg);
  color: var(--color-text-muted);
  padding: var(--space-5);
}
.moon-corner.tr { color: var(--color-gold); }
.moon-corner.tl { top: 0; left: 0; }
.moon-corner.tr { top: 0; right: 0; }
.moon-corner.bl { bottom: 0; left: 0; }
.moon-corner.br { bottom: 0; right: 0; }

.blood-moon {
  width: 420px;
  height: 420px;
  border-radius: 50%;
  background: radial-gradient(circle at 42% 40%,
    #d8543a 0%,
    #a5322a 20%,
    #6b1810 46%,
    #2a0806 78%);
  box-shadow:
    0 0 140px 24px var(--color-blood-glow),
    inset -28px -32px 100px rgba(0, 0, 0, 0.6),
    inset 20px 20px 60px rgba(216, 84, 58, 0.14);
}

/* ============ Section 通用 ============ */
.section {
  padding: var(--space-25) 0;
  border-bottom: var(--border-hair) solid var(--color-border);
}
.section-tally { padding-bottom: var(--space-25); }

.section-head {
  display: flex;
  align-items: baseline;
  gap: var(--space-8);
  margin-bottom: var(--space-18);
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
  font-size: var(--text-4xl);
  letter-spacing: var(--tracking-wide);
  color: var(--color-text);
}
.section-rule {
  flex: 1;
  height: 1px;
  background: var(--color-border-strong);
}

/* ============ § 001 · Principles ============ */
.principles {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: var(--space-12);
}
.principle {
  padding-top: var(--space-10);
  border-top: var(--border-hair) solid var(--color-gold);
}
.principle-numeral {
  font-family: var(--font-serif-latin);
  font-weight: 500;
  font-size: var(--text-5xl);
  line-height: 1;
  color: var(--color-gold);
  margin-bottom: var(--space-7);
}
.principle-title {
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: var(--text-xl);
  color: var(--color-text);
  letter-spacing: var(--tracking-wide);
  margin-bottom: var(--space-5);
}
.principle-body {
  font-family: var(--font-sans);
  font-size: var(--text-md);
  line-height: var(--leading-loose);
  color: var(--color-text-2);
}
.principle-body code {
  font-family: var(--font-mono);
  font-size: 13px;
  color: var(--color-gold);
  background: none;
  padding: 0;
}

/* ============ § 002 · Roles ============ */
.view-toggle {
  display: flex;
  border: var(--border-hair) solid var(--color-border-strong);
  font-family: var(--font-mono);
  font-size: var(--text-xs);
  letter-spacing: var(--tracking-mono-md);
}
.view-toggle-btn {
  padding: 8px 18px;
  color: var(--color-text-muted);
  font-family: var(--font-serif-cjk);
  font-size: var(--text-base);
  letter-spacing: var(--tracking-wider);
  border-right: var(--border-hair) solid var(--color-border-strong);
  transition: color var(--duration-fast) var(--ease-out),
              background var(--duration-fast) var(--ease-out);
}
.view-toggle-btn:last-child { border-right: none; }
.view-toggle-btn:hover { color: var(--color-text-2); }
.view-toggle-btn.is-active {
  color: var(--color-text);
  background: var(--color-surface-2);
}

/* 宫格视图 */
.role-grid {
  display: grid;
  grid-template-columns: repeat(7, 1fr);
  border-top: var(--border-hair) solid var(--color-border-strong);
  border-left: var(--border-hair) solid var(--color-border-strong);
}
.role-card {
  padding: var(--space-8) var(--space-5) var(--space-6);
  border-right: var(--border-hair) solid var(--color-border-strong);
  border-bottom: var(--border-hair) solid var(--color-border-strong);
  background: var(--color-surface-3);
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
  min-height: 216px;
}
.role-num {
  font-family: var(--font-mono);
  font-size: 9px;
  letter-spacing: var(--tracking-mono-md);
  color: var(--color-text-muted);
  margin-bottom: var(--space-4);
}
.role-glyph {
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: 60px;
  line-height: 1;
  margin-bottom: var(--space-5);
}
.role-card.is-wolf .role-glyph { color: var(--color-faction-wolf); }
.role-card.is-good .role-glyph { color: var(--color-faction-good); }
.role-card.is-mid  .role-glyph { color: var(--color-faction-mid); }
.role-name {
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: var(--text-lg);
  color: var(--color-text);
  margin-bottom: var(--space-2);
}
.role-camp {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-md);
  margin-bottom: var(--space-4);
}
.role-card.is-wolf .role-camp { color: var(--color-faction-wolf); }
.role-card.is-good .role-camp { color: var(--color-text-2); }
.role-card.is-mid  .role-camp { color: var(--color-faction-mid); }
.role-note {
  font-family: var(--font-sans);
  font-size: var(--text-sm);
  line-height: var(--leading-normal);
  color: var(--color-text-muted);
}

/* 索引视图 */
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
  padding: var(--space-6);
  border-bottom: var(--border-hair) solid var(--color-border);
  align-items: center;
}
.ri-num {
  font-family: var(--font-mono);
  font-size: var(--text-sm);
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text-muted);
}
.ri-char {
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: 34px;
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
  line-height: var(--leading-normal);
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
.role-summary .summary-rule {
  width: 80px;
  height: 1px;
  background: var(--color-border-strong);
}
.role-summary .summary-rule.long { flex: 1; }
.role-summary .summary-sep { color: var(--color-gold); }

/* ============ § 003 · Temperaments ============ */
.temper-grid {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  border-top: var(--border-hair) solid var(--color-border-strong);
  border-left: var(--border-hair) solid var(--color-border-strong);
}
.temper-card {
  padding: var(--space-10) var(--space-7) var(--space-8);
  border-right: var(--border-hair) solid var(--color-border-strong);
  border-bottom: var(--border-hair) solid var(--color-border-strong);
  background: var(--color-surface-3);
  min-height: 170px;
}
.temper-num {
  font-family: var(--font-serif-latin);
  font-weight: 500;
  font-size: 26px;
  color: var(--color-gold);
  line-height: 1;
  margin-bottom: var(--space-4);
}
.temper-name {
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: var(--text-xl);
  color: var(--color-text);
  letter-spacing: var(--tracking-wide);
  margin-bottom: var(--space-3);
}
.temper-desc {
  font-family: var(--font-sans);
  font-size: 13px;
  line-height: 1.65;
  color: var(--color-text-muted);
}

/* ============ § 004 · Tally ============ */
.tally-grid {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  border-top: var(--border-hair) solid var(--color-gold);
  border-bottom: var(--border-hair) solid var(--color-border-strong);
}
.tally-cell {
  padding: var(--space-14) var(--space-7);
  text-align: center;
  border-right: var(--border-hair) solid var(--color-border-strong);
}
.tally-cell:last-child { border-right: none; }
.tally-value {
  font-family: var(--font-serif-latin);
  font-weight: 500;
  font-size: 96px;
  line-height: 1;
  color: var(--color-text);
  margin-bottom: var(--space-6);
}
.tally-value.is-blood { color: var(--color-faction-wolf); }
.tally-unit { font-size: 44px; }
.tally-label {
  font-family: var(--font-mono);
  font-size: var(--text-xs);
  letter-spacing: var(--tracking-mono-lg);
  color: var(--color-gold);
  order: -1;
  margin-bottom: var(--space-6);
}
.tally-cell {
  display: flex;
  flex-direction: column;
  justify-content: center;
}
</style>
