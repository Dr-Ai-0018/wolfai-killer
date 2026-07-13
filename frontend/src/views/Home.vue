<script setup>
import { ref, computed, onMounted, watch } from 'vue'
import { statsApi, configApi } from '@/api'
import { rolePortraitUrl } from '@/utils/rolePortraits'

/* ============ 展示层本地表:短文案 · 单字 · 阵营映射
 * 数据源统一走后端 /api/config/roles(见 onMounted),
 * 前端只维护"给玩家看的短文案 / 中文缩字 / 阵营 code 映射"。
 * 缺 NOTE 的角色用 role.description 前 40 字兜底,缺 CHAR 用 role.name 首字。 */

const NOTE_MAP = {
  WOLF:        '夜间与同伴共谋一次袭击',
  WOLF_KING:   '出局时可开枪带走一人',
  WHITE_WOLF:  '白天可自爆并带走一名玩家',
  BEAUTY:      '首夜可魅惑一人 · 共赴黄泉',
  VILLAGER:    '仅有一票之权 · 无夜技',
  SEER:        '每夜查验一人之阵营',
  WITCH:       '解药、毒药 · 各限一次',
  HUNTER:      '出局时可开枪带走一人',
  GUARD:       '每夜守护一人免于袭击',
  FOX:         '试查狼群 · 一错即失能',
  ELDER:       '一命尚可 · 赦免于袭',
  SUPER_SAINT: '若遭放逐 · 民阵一败',
  IDIOT:       '免于放逐 · 但从此哑票',
  SCAPEGOAT:   '平票之日 · 代其受刑',
  CUPID:       '首夜连情 · 共生共死',
  MASON:       '首夜互认 · 建立信任链',
  CURSED:      '一旦被杀 · 立即转狼',
  BLESSED:     '被祝福者 · 首夜免死',
  WILD_CHILD:  '首夜择榜样 · 榜样死则转狼',
  ANGEL:       '首日被逐 · 第三方独胜',
}

const CHAR_MAP = {
  WOLF:'狼', WOLF_KING:'王', WHITE_WOLF:'白', BEAUTY:'美',
  VILLAGER:'民', SEER:'预', WITCH:'巫', HUNTER:'猎', GUARD:'守',
  FOX:'狐', ELDER:'老', SUPER_SAINT:'圣', IDIOT:'痴', SCAPEGOAT:'替',
  CUPID:'丘', MASON:'砖', CURSED:'咒', BLESSED:'祝', WILD_CHILD:'孩', ANGEL:'天',
}

const CAMP_MAP = { '狼人阵营': 'wolf', '好人阵营': 'good', '第三方阵营': 'mid' }

const principles = [
  {
    num: 'I', title: '多模型智能推理',
    body: '每一位智能玩家可绑定不同大模型,思考、发言、投票、开枪皆走推理链;失败即写入 llm_failure 日志,而非静默随机兜底。',
  },
  {
    num: 'II', title: '十二种人格倾向',
    body: '从勇敢领袖到爱搞事阴阳人,人格影响发言节奏、投票偏好、技能取舍 —— 而非仅仅换一个名字。你与之博弈的是性情,而非算法。',
  },
  {
    num: 'III', title: '真人混座对局',
    body: '真人可自由选座,与智能玩家同桌博弈;WebSocket 按座位广播,断线自当前相位快照恢复 —— 上帝之权,以密钥授之。',
  },
]

/* 后端不在时的性情兜底(展示子集) */
const FALLBACK_TEMPERS = [
  { code: 'leader_bold',      name: '勇敢领袖型', description: '敢于发言、敢带节奏、愿意拍板做决定,偏乐观,愿意承担风险,但不会无脑送死。' },
  { code: 'careful_timid',    name: '胆小细腻型', description: '谨慎、怕背锅,喜欢观望和跟票,很少主动带节奏,但思考细致。' },
  { code: 'aggressive',       name: '激进冲锋型', description: '喜欢强势发言和发起冲票,对怀疑对象会反复进攻,容忍一定误伤。' },
  { code: 'schemer',          name: '老谋深算型', description: '重视长期收益,会刻意隐藏真实想法,偶尔说反话迷惑别人。' },
  { code: 'buddha',           name: '佛系摆烂型', description: '偏随缘,不太愿意深度推理,但会遵守基本阵营利益,不会故意自爆。' },
  { code: 'rational_analyst', name: '理性分析型', description: '像理工男/女,偏好列举信息、分析票型和概率,尽量减少感性判断。' },
  { code: 'suspicious',       name: '疑心病重型', description: '对多数人都保持怀疑,很容易起身对抗他人观点,但仍以本阵营获胜为目标。' },
  { code: 'team_player',      name: '团结协作型', description: '更愿意跟随自己信任的队友,不轻易起冲突,注重团队共识。' },
]

const ROMAN = ['I', 'II', 'III', 'IV', 'V', 'VI', 'VII', 'VIII', 'IX', 'X', 'XI', 'XII', 'XIII', 'XIV', 'XV', 'XVI']
const CN_NUM = {
  8: '八', 9: '九', 10: '十', 11: '十一', 12: '十二', 13: '十三', 14: '十四',
  15: '十五', 16: '十六', 17: '十七', 18: '十八', 19: '十九', 20: '二十',
}

/* ============ 视图状态 ============ */

const roleView = ref('grid')
const LS_KEY = 'moonlit.home.roleView'

const activeRole = ref(null)   // 待 allRoles 到位后由 watch 赋首个,避免早期渲染 undefined
const activeTemper = ref(0)

watch(roleView, (v) => {
  try { localStorage.setItem(LS_KEY, v) } catch (_) {}
})

/* ============ 真实数据 ============ */

const roles = ref([])          // 后端 /api/config/roles 拉回来 · 已按 show_on_home 过滤
const stats = ref(null)
const tempers = ref([])
const temperStats = ref({})
const roleStats = ref(null)
const modelStats = ref(null)
const timelineRecent = ref([])   // 逐局(dashboard 内含)
const timelineDays = ref([])     // 按日(单独端点)
const distributions = ref(null)
const llmStats = ref(null)
const vizReady = ref(false)

onMounted(async () => {
  try {
    const saved = localStorage.getItem(LS_KEY)
    if (saved === 'grid' || saved === 'list') roleView.value = saved
  } catch (_) {}

  const [dash, tp, tl, llm, rl] = await Promise.allSettled([
    statsApi.getDashboard(),
    configApi.getPersonalities(),
    statsApi.getTimeline('day'),
    statsApi.getLlm(),
    configApi.getRoles(),
  ])
  if (dash.status === 'fulfilled' && dash.value.data) {
    const d = dash.value.data
    stats.value = d.overview
    roleStats.value = d.roles
    modelStats.value = d.models
    temperStats.value = d.personalities || {}
    timelineRecent.value = d.timeline_recent || []
    distributions.value = d.distributions
  }
  if (tp.status === 'fulfilled' && Array.isArray(tp.value.data) && tp.value.data.length) tempers.value = tp.value.data
  if (tl.status === 'fulfilled' && Array.isArray(tl.value.data)) timelineDays.value = tl.value.data
  if (llm.status === 'fulfilled') llmStats.value = llm.value.data
  if (rl.status === 'fulfilled' && Array.isArray(rl.value.data)) roles.value = rl.value.data

  // 数据落位后下一帧再放行图表动画,保证从 0 生长
  requestAnimationFrame(() => requestAnimationFrame(() => { vizReady.value = true }))
})

function fmtPct(x) {
  if (x == null) return '—'
  return (x * 100).toFixed(1)
}
function fmtNum(x) {
  if (x == null) return '—'
  return Number(x).toLocaleString('en-US')
}

/* ============ § 002 · 角色 view model
 * 数据源:roles(from API) · 前端补 num / char / note / camp('wolf' | 'good' | 'mid')。
 * allRoles 保持后端返回顺序 —— 后台 admin 若手动改顺序,首页跟着变。 */

const allRoles = computed(() => roles.value.map((r, i) => {
  const camp = CAMP_MAP[r.camp] || 'good'
  const note = NOTE_MAP[r.code] || (r.description ? String(r.description).slice(0, 40) : '')
  const char = CHAR_MAP[r.code] || (r.name?.charAt(0) ?? '·')
  return {
    num: String(i + 1).padStart(2, '0'),
    code: r.code,
    name: r.name,
    char,
    note,
    camp,
  }
}))

const wolves   = computed(() => allRoles.value.filter(r => r.camp === 'wolf'))
const goods    = computed(() => allRoles.value.filter(r => r.camp === 'good'))
const neutrals = computed(() => allRoles.value.filter(r => r.camp === 'mid'))

// activeRole 首次拿到数据时锚定首个;之后 admin 增删角色时保持不动,除非它被删掉
watch(allRoles, (rs) => {
  if (!rs.length) return
  if (!activeRole.value || !rs.some(r => r.code === activeRole.value.code)) {
    activeRole.value = rs[0]
  }
}, { immediate: true })

function campOf(r) { return r?.camp || 'good' }
const campText = { wolf: 'WOLF · 狼阵', good: 'GOOD · 民阵', mid: 'MID · 中立' }

const roleCn = computed(() => {
  const n = allRoles.value.length
  return CN_NUM[n] || String(n)
})

/* ============ 顶部 ticker ============ */

const tickerItems = computed(() => {
  const s = stats.value
  const n = temperList.value.length
  return [
    { k: 'ch', label: 'CHAPTER', value: 'I · 月夜审判' },
    { k: 'ro', label: 'ROLES',   value: `${roleCn.value}种身份` },
    { k: 'te', label: 'TEMPERS', value: `${CN_NUM[n] || n}种性情` },
    { k: 'ar', label: 'ARCHIVE', value: s ? `${s.total_games} 局已归档` : '卷宗调取中', cls: 'is-gold' },
    { k: 'wf', label: 'WOLF',    value: s ? `狼阵胜率 ${fmtPct(s.wolf_win_rate)}%` : '狼阵胜率 —', cls: 'is-blood' },
    { k: 'gd', label: 'GOOD',    value: s ? `民阵胜率 ${fmtPct(s.good_win_rate)}%` : '民阵胜率 —' },
    { k: 'tp', label: 'TEMPO',   value: s ? `场均 ${s.avg_rounds.toFixed(1)} 个昼夜` : '场均 —' },
    { k: 'st', label: 'STATUS',  value: '待开局 · READY', cls: 'is-gold' },
    { k: 'lu', label: 'LUNA',    value: '◐ WAXING' },
  ]
})

/* ============ § 003 性情图谱 ============ */

const temperList = computed(() => {
  const src = tempers.value.length ? tempers.value : FALLBACK_TEMPERS
  return src.map((t, i) => ({
    ...t,
    roman: ROMAN[i] || String(i + 1),
    stats: temperStats.value?.[t.name] || null,
  }))
})
const activeT = computed(() => {
  const list = temperList.value
  return list[Math.min(activeTemper.value, list.length - 1)]
})
const maxTemperGames = computed(() =>
  Math.max(1, ...temperList.value.map(t => t.stats?.games || 0))
)
const temperCn = computed(() => {
  const n = temperList.value.length
  return CN_NUM[n] || String(n)
})

/* ============ § 004 图表 ============ */

const WOLF_NAME_SET = new Set(['狼人', '狼王', '白狼王', '狼美人'])
const MID_NAME_SET  = new Set(['丘比特', '天使', '野孩子'])

const roleBars = computed(() => {
  if (!roleStats.value) return []
  const entries = Object.entries(roleStats.value)
    .filter(([, v]) => v.games > 0)
    .sort((a, b) => b[1].games - a[1].games)
    .slice(0, 7)
  const max = entries[0]?.[1].games || 1
  return entries.map(([name, v]) => ({
    name,
    games: v.games,
    deathRate: v.death_rate,
    pct: (v.games / max) * 100,
    camp: WOLF_NAME_SET.has(name) ? 'wolf' : MID_NAME_SET.has(name) ? 'mid' : 'good',
  }))
})

const modelDots = computed(() => {
  if (!modelStats.value) return []
  const entries = Object.entries(modelStats.value).sort((a, b) => b[1].games - a[1].games)
  const maxG = entries[0]?.[1].games || 1
  return entries.map(([name, v]) => ({
    name,
    games: v.games,
    rate: v.win_rate * 100,
    size: 8 + Math.sqrt(v.games / maxG) * 16,
  }))
})

/* 对局走势(近 14 天,按日) */
const dayBars = computed(() => {
  const days = timelineDays.value
  if (!days.length) return []
  const recent = days.slice(-14)
  const max = Math.max(...recent.map(d => d.games), 1)
  return recent.map(d => ({
    date: d.date.slice(5).replace('-', '·'),
    games: d.games,
    pct: (d.games / max) * 100,
  }))
})

/* 回合分布直方 */
const roundsHist = computed(() => {
  const r = distributions.value?.rounds
  if (!r?.length) return []
  const max = Math.max(...r.map(b => b.count), 1)
  return r.map(b => ({ bucket: b.bucket, count: b.count, pct: (b.count / max) * 100 }))
})

/* 时长分布:当前批量验证局全挤在 0 号桶(600s 宽),单桶直方图=废图,
 * 只有 ≥2 个桶时才渲染 —— 真实 LLM 对局数据进来后自动点亮。 */
const durationHist = computed(() => {
  const d = distributions.value?.duration
  if (!d || d.length < 2) return []
  const width = distributions.value?.duration_bucket_width_s || 600
  const max = Math.max(...d.map(b => b.count), 1)
  return d.map(b => ({
    key: b.bucket_s,
    label: `${Math.round(b.bucket_s / 60)}–${Math.round((b.bucket_s + width) / 60)} 分`,
    count: b.count,
    pct: (b.count / max) * 100,
  }))
})

/* 近局胜负带(旧→新) */
const winStrip = computed(() => {
  const t = timelineRecent.value
  if (!t.length) return []
  return [...t].slice(0, 60).reverse().map(g => ({
    id: g.game_id,
    wolf: !!g.winner?.includes('狼'),
    rounds: g.rounds,
  }))
})

/* 推理可靠性(llm_failure 口径) */
const llmFacts = computed(() => {
  const l = llmStats.value
  if (!l) return []
  return Object.entries(l).map(([m, v]) =>
    `${m} 故障率 ${(v.failure_rate * 100).toFixed(1)}%(${v.calls} 次调用)`)
})

const DONUT_C = 2 * Math.PI * 48
const donut = computed(() => {
  const s = stats.value
  if (!s || !s.total_games) {
    return { goodDash: `0 ${DONUT_C}`, wolfDash: `0 ${DONUT_C}`, wolfRot: 0 }
  }
  const goodFrac = s.good_wins / s.total_games
  const wolfFrac = s.wolf_wins / s.total_games
  return {
    goodDash: `${DONUT_C * goodFrac} ${DONUT_C}`,
    wolfDash: `${DONUT_C * wolfFrac} ${DONUT_C}`,
    wolfRot: goodFrac * 360,
  }
})
</script>

<template>
  <div class="home">

    <!-- ============ 卷首 ticker:档案信息 + 实时战绩,无限滚动 ============ -->
    <div class="ticker anim-1" aria-hidden="true">
      <div class="ticker-track">
        <template v-for="n in 2" :key="n">
          <span v-for="item in tickerItems" :key="n + item.k" class="tk-item">
            <span class="tk-label">{{ item.label }}</span>
            <span class="tk-value" :class="item.cls">{{ item.value }}</span>
            <span class="tk-sep">✦</span>
          </span>
        </template>
      </div>
    </div>

    <!-- ============ Hero ============ -->
    <section class="hero">
      <div class="hero-body">
        <div class="hero-copy">
          <div class="chapter-marker anim-2">CHAPTER · I · MOONLIT INQUEST</div>
          <h1 class="hero-title anim-3">月夜之审<br><span class="hero-title-accent">谁</span>人为狼</h1>
          <p class="hero-lede anim-4">
            {{ roleCn }}种身份,{{ temperCn }}种性情。自月出至天明,一场无声的审判 ——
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
        <h2 class="section-title">{{ roleCn }}种身份</h2>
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
        <div v-if="activeRole" class="role-detail" :class="`is-${campOf(activeRole)}`">
          <div class="rd-meta">
            <span class="rd-num">№ {{ activeRole.num }}</span>
            <span class="rd-camp">{{ campText[campOf(activeRole)] }}</span>
          </div>
          <img
            v-if="rolePortraitUrl(activeRole.code, 'hero')"
            :key="activeRole.code"
            class="rd-portrait"
            :src="rolePortraitUrl(activeRole.code, 'hero')"
            :alt="activeRole.name"
          />
          <div class="rd-title-row">
            <span class="rd-name">{{ activeRole.name }}</span>
            <span class="rd-char" aria-hidden="true">{{ activeRole.char }}</span>
          </div>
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
            <img
              v-if="rolePortraitUrl(r.code, 'card')"
              class="cell-bg"
              :src="rolePortraitUrl(r.code, 'card')"
              alt=""
              aria-hidden="true"
              loading="lazy"
            />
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

    <!-- ============ § 003 · 性情图谱(左名录 + 右案宗,真实战绩) ============ -->
    <section class="section section-tempers">
      <div class="section-head">
        <span class="section-num">§ 003</span>
        <h2 class="section-title">{{ temperCn }}种性情</h2>
        <span class="section-rule"></span>
        <div class="tally-note">TEMPERS · {{ temperList.length }} 备</div>
      </div>

      <div class="temper-stage">
        <div class="temper-list" role="tablist" aria-label="性情名录">
          <button
            v-for="(t, i) in temperList"
            :key="t.code || t.name"
            type="button" role="tab"
            :aria-selected="activeTemper === i"
            class="temper-row"
            :class="{ 'is-active': activeTemper === i }"
            @mouseenter="activeTemper = i"
            @focus="activeTemper = i"
            @click="activeTemper = i"
          >
            <span class="tr-roman">{{ t.roman }}</span>
            <span class="tr-name">{{ t.name }}</span>
            <span class="tr-games">{{ t.stats ? t.stats.games + ' 局' : '· ·' }}</span>
          </button>
        </div>

        <div class="temper-detail" v-if="activeT">
          <div class="td-meta">
            <span class="td-roman">{{ activeT.roman }}</span>
            <span class="td-code">{{ (activeT.code || 'TEMPER').toUpperCase() }}</span>
          </div>
          <h3 class="td-title">{{ activeT.name }}</h3>
          <p class="td-body">{{ activeT.description }}</p>

          <template v-if="activeT.stats && activeT.stats.games">
            <div class="td-divider"></div>
            <div class="td-stats">
              <div class="ts-row">
                <span class="ts-label">出 场</span>
                <span class="ts-bar"><span
                  class="ts-fill is-gold"
                  :style="{ width: vizReady ? (activeT.stats.games / maxTemperGames * 100) + '%' : '0%' }"
                ></span></span>
                <span class="ts-val">{{ activeT.stats.games }} 局</span>
              </div>
              <div class="ts-row">
                <span class="ts-label">总 胜 率</span>
                <span class="ts-bar"><span
                  class="ts-fill is-text"
                  :style="{ width: vizReady ? (activeT.stats.win_rate * 100) + '%' : '0%' }"
                ></span></span>
                <span class="ts-val">{{ fmtPct(activeT.stats.win_rate) }}%</span>
              </div>
              <div class="ts-row">
                <span class="ts-label">为 狼 时</span>
                <span class="ts-bar"><span
                  class="ts-fill is-blood"
                  :style="{ width: vizReady ? (activeT.stats.wolf_win_rate * 100) + '%' : '0%' }"
                ></span></span>
                <span class="ts-val">{{ fmtPct(activeT.stats.wolf_win_rate) }}%</span>
              </div>
            </div>
            <div class="td-foot">
              样本 {{ activeT.stats.games }} 局 · 执狼 {{ activeT.stats.wolf_games }} · 执民 {{ activeT.stats.good_games }}
            </div>
          </template>
          <div v-else class="td-foot td-empty">卷宗尚无此性情的战绩记录 —— 待其首战。</div>
        </div>
      </div>
    </section>

    <!-- ============ § 004 · 至今归档(全宽色带 + 图表看板) ============ -->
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

        <!-- 图表看板:环图 / 条形 / 点图,三种语言 -->
        <div class="viz-grid">
          <!-- 阵营天平 · 环图 -->
          <div class="viz-panel">
            <div class="vz-head">
              <span class="vz-title">阵 营 天 平</span>
              <span class="vz-sub">CAMP BALANCE</span>
            </div>
            <div class="donut-wrap">
              <svg viewBox="0 0 120 120" class="donut" aria-hidden="true">
                <circle class="donut-track" cx="60" cy="60" r="48" />
                <circle
                  class="donut-good" cx="60" cy="60" r="48"
                  transform="rotate(-90 60 60)"
                  :stroke-dasharray="vizReady ? donut.goodDash : `0 ${DONUT_C}`"
                />
                <circle
                  class="donut-wolf" cx="60" cy="60" r="48"
                  :transform="`rotate(${donut.wolfRot - 90} 60 60)`"
                  :stroke-dasharray="vizReady ? donut.wolfDash : `0 ${DONUT_C}`"
                />
              </svg>
              <div class="donut-center">
                <div class="dc-num">{{ stats ? stats.total_games : '—' }}</div>
                <div class="dc-label">局</div>
              </div>
            </div>
            <div class="donut-legend">
              <span class="dl-item"><i class="dl-dot is-good"></i>民阵 {{ stats ? stats.good_wins : '—' }} 胜</span>
              <span class="dl-item"><i class="dl-dot is-wolf"></i>狼阵 {{ stats ? stats.wolf_wins : '—' }} 胜</span>
            </div>
          </div>

          <!-- 角色出场 · 条形 -->
          <div class="viz-panel">
            <div class="vz-head">
              <span class="vz-title">角 色 出 场</span>
              <span class="vz-sub">ROLE APPEARANCES</span>
            </div>
            <div class="bars" v-if="roleBars.length">
              <div v-for="(b, i) in roleBars" :key="b.name" class="bar-row">
                <span class="bar-name">{{ b.name }}</span>
                <span class="bar-track"><span
                  class="bar-fill" :class="`is-${b.camp}`"
                  :style="{ width: vizReady ? b.pct + '%' : '0%', transitionDelay: (i * 70) + 'ms' }"
                ></span></span>
                <span class="bar-val">{{ b.games }}</span>
              </div>
            </div>
            <div v-else class="vz-empty">卷宗调取中 …</div>
          </div>

          <!-- 智者名录 · 点图 -->
          <div class="viz-panel">
            <div class="vz-head">
              <span class="vz-title">智 者 战 绩</span>
              <span class="vz-sub">MODEL RECORD</span>
            </div>
            <div class="dots" v-if="modelDots.length">
              <div v-for="(m, i) in modelDots" :key="m.name" class="dot-row">
                <span class="dot-name">{{ m.name }}</span>
                <span class="dot-axis">
                  <i class="dot-tick" style="left: 0"></i>
                  <i class="dot-tick" style="left: 50%"></i>
                  <i class="dot-tick" style="left: 100%"></i>
                  <i
                    class="dot-gem"
                    :style="{
                      left: (vizReady ? m.rate : 0) + '%',
                      width: m.size + 'px', height: m.size + 'px',
                      transitionDelay: (i * 90) + 'ms',
                    }"
                  ></i>
                </span>
                <span class="dot-val">{{ m.games }} 局 · {{ m.rate.toFixed(0) }}%</span>
              </div>
              <div class="dots-axis-label">
                <span></span>
                <span class="dal-scale"><i>0</i><i>胜 率</i><i>100%</i></span>
                <span></span>
              </div>
            </div>
            <div v-else class="vz-empty">卷宗调取中 …</div>
          </div>
        </div>

        <!-- 第二排:走势 + 回合分布(+ 时长分布,数据够桶才亮) -->
        <div class="viz-grid-2" :class="{ 'has-duration': durationHist.length }">
          <div class="viz-panel">
            <div class="vz-head">
              <span class="vz-title">对 局 走 势</span>
              <span class="vz-sub">DAILY VOLUME · 近 14 日</span>
            </div>
            <div class="cols" v-if="dayBars.length">
              <div v-for="(d, i) in dayBars" :key="d.date" class="col">
                <span class="col-val">{{ d.games }}</span>
                <span class="col-track"><span
                  class="col-fill"
                  :style="{ height: vizReady ? d.pct + '%' : '0%', transitionDelay: (i * 60) + 'ms' }"
                ></span></span>
                <span class="col-date">{{ d.date }}</span>
              </div>
            </div>
            <div v-else class="vz-empty">卷宗调取中 …</div>
          </div>

          <div class="viz-panel">
            <div class="vz-head">
              <span class="vz-title">昼 夜 几 何</span>
              <span class="vz-sub">ROUNDS PER GAME</span>
            </div>
            <div class="cols cols-hist" v-if="roundsHist.length">
              <div v-for="(b, i) in roundsHist" :key="b.bucket" class="col">
                <span class="col-val">{{ b.count }}</span>
                <span class="col-track"><span
                  class="col-fill is-gold"
                  :style="{ height: vizReady ? b.pct + '%' : '0%', transitionDelay: (i * 90) + 'ms' }"
                ></span></span>
                <span class="col-date">{{ b.bucket }} 昼夜</span>
              </div>
            </div>
            <div v-else class="vz-empty">卷宗调取中 …</div>
          </div>

          <div class="viz-panel" v-if="durationHist.length">
            <div class="vz-head">
              <span class="vz-title">时 长 几 何</span>
              <span class="vz-sub">DURATION SPREAD</span>
            </div>
            <div class="cols cols-hist">
              <div v-for="(b, i) in durationHist" :key="b.key" class="col">
                <span class="col-val">{{ b.count }}</span>
                <span class="col-track"><span
                  class="col-fill is-blood"
                  :style="{ height: vizReady ? b.pct + '%' : '0%', transitionDelay: (i * 90) + 'ms' }"
                ></span></span>
                <span class="col-date">{{ b.label }}</span>
              </div>
            </div>
          </div>
        </div>

        <!-- 第三排:近局胜负带 -->
        <div class="viz-strip" v-if="winStrip.length">
          <div class="vz-head">
            <span class="vz-title">近 局 胜 负 带</span>
            <span class="vz-sub">RECENT VERDICTS · 旧 → 新 · {{ winStrip.length }} 局</span>
          </div>
          <div class="strip-ticks">
            <i
              v-for="(g, i) in winStrip"
              :key="g.id"
              class="tick"
              :class="g.wolf ? 'is-wolf' : 'is-good'"
              :style="{ transitionDelay: (i * 14) + 'ms', opacity: vizReady ? 1 : 0 }"
              :title="`${g.id} · ${g.rounds} 昼夜`"
            ></i>
          </div>
          <div class="strip-legend">
            <span class="sl-item"><i class="dl-dot is-good"></i>民阵胜</span>
            <span class="sl-item"><i class="dl-dot is-wolf"></i>狼阵胜</span>
          </div>
        </div>

        <div class="viz-facts" v-if="stats">
          <span>场均 {{ stats.avg_rounds.toFixed(1) }} 个昼夜</span>
          <span class="vf-sep">✦</span>
          <span>进行中 {{ stats.active_games }} 局</span>
          <template v-for="f in llmFacts" :key="f">
            <span class="vf-sep">✦</span>
            <span>推理 {{ f }}</span>
          </template>
          <template v-if="stats.wolf_wins === 0">
            <span class="vf-sep">✦</span>
            <span>狼阵至今未开张 —— 耻辱柱高悬</span>
          </template>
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
  overflow-x: clip; /* 全宽元素用 50vw 负边距破容器,防止细微横向滚动 */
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

/* ============ 卷首 ticker ============ */
.ticker {
  margin: 0 calc(50% - 50vw);
  border-bottom: var(--border-hair) solid var(--color-border);
  overflow: hidden;
  background: var(--color-surface-3);
}
.ticker-track {
  display: inline-flex;
  align-items: center;
  white-space: nowrap;
  width: max-content;
  padding: var(--space-3) 0;
  animation: tickerScroll 42s linear infinite;
}
.ticker:hover .ticker-track { animation-play-state: paused; }
@keyframes tickerScroll {
  to { transform: translateX(-50%); }
}
@media (prefers-reduced-motion: reduce) {
  .ticker-track { animation: none; }
}
.tk-item {
  display: inline-flex;
  align-items: baseline;
  gap: var(--space-3);
}
.tk-label {
  font-family: var(--font-mono);
  font-size: 9px;
  letter-spacing: var(--tracking-mono-md);
  color: var(--color-text-muted);
}
.tk-value {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  letter-spacing: var(--tracking-wide);
  color: var(--color-text-2);
}
.tk-value.is-gold  { color: var(--color-gold); }
.tk-value.is-blood { color: var(--color-blood-hover); }
.tk-sep {
  color: var(--color-gold-dim);
  font-size: 8px;
  margin: 0 var(--space-8);
}

/* ============ Hero ============ */
.hero {
  padding: var(--space-16) 0 var(--space-22);
  border-bottom: var(--border-hair) solid var(--color-border);
}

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
/* 注意:spacing token 是离散刻度(…16,18,22,25…),不存在的编号会让
 * 整条 padding 声明失效归零 —— 只准用 tokens.css 里真实存在的 --space-N。 */
.section {
  padding: var(--space-22) 0;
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
.tally-note {
  font-family: var(--font-mono);
  font-size: var(--text-xs);
  letter-spacing: var(--tracking-mono-md);
  color: var(--color-gold);
}

/* ============ § 001 · 编辑部式条目 ============ */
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
  padding: var(--space-10);
  display: flex;
  flex-direction: column;
}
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
/* 黑石浮雕立绘:边缘渐隐融入面板,换角色淡入 */
@keyframes portraitIn {
  from { opacity: 0; transform: scale(1.015); }
  to   { opacity: 1; transform: none; }
}
.rd-portrait {
  width: 100%;
  aspect-ratio: 1 / 1;
  object-fit: cover;
  display: block;
  margin-bottom: var(--space-6);
  -webkit-mask-image: radial-gradient(ellipse 92% 92% at center, black 62%, transparent 99%);
  mask-image: radial-gradient(ellipse 92% 92% at center, black 62%, transparent 99%);
  animation: portraitIn var(--duration-slow) var(--ease-out);
}
.rd-title-row {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  margin-bottom: var(--space-6);
}
.rd-name {
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: var(--text-3xl);
  color: var(--color-text);
  letter-spacing: var(--tracking-wider);
}
.rd-char {
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: var(--text-2xl);
  line-height: 1;
  opacity: 0.9;
}
.role-detail.is-wolf .rd-char { color: var(--color-faction-wolf); text-shadow: 0 0 24px rgba(165,50,42,0.4); }
.role-detail.is-good .rd-char { color: var(--color-text-muted); }
.role-detail.is-mid  .rd-char { color: var(--color-faction-mid);  text-shadow: 0 0 24px rgba(201,162,74,0.35); }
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
  grid-template-columns: repeat(5, 1fr);  /* 20 卡 · 5×4 满 · 不落单 */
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
  justify-content: center;
  gap: var(--space-3);
  transition: background var(--duration-fast) var(--ease-out),
              border-color var(--duration-fast) var(--ease-out),
              box-shadow var(--duration-fast) var(--ease-out);
  position: relative;
  overflow: hidden;
}
/* 十四身份卡·纸感底 + 浮雕底纹立绘 + hover 阵营边光 */
.role-cell::before {
  content: '';
  position: absolute; inset: 0;
  pointer-events: none;
  background-image: var(--mat-paper);
  opacity: 0.5;
  z-index: 0;
}
/* 立绘背景层：石章雕像浮在卡底,前景刻字。opacity 极低,不抢字 */
.cell-bg {
  position: absolute;
  top: 50%; left: 50%;
  transform: translate(-50%, -50%);
  width: 108%;
  aspect-ratio: 1 / 1;
  object-fit: cover;
  opacity: 0.10;
  pointer-events: none;
  -webkit-mask-image: radial-gradient(circle at center, black 52%, transparent 90%);
  mask-image: radial-gradient(circle at center, black 52%, transparent 90%);
  transition: opacity var(--duration-normal) var(--ease-out);
  z-index: 0;
}
.role-cell > *:not(.cell-bg) { position: relative; z-index: 1; }
.role-cell:hover { background: var(--color-surface-1); box-shadow: var(--mat-edge-gold-hover); }
.role-cell:hover .cell-bg { opacity: 0.28; }
.role-cell.is-active { background: var(--color-surface-1); }
.role-cell.is-active .cell-bg { opacity: 0.35; }
.role-cell.is-active.is-wolf { border-bottom-color: var(--color-blood-hover); box-shadow: var(--mat-edge-blood-hover); }
.role-cell.is-active.is-good { border-bottom-color: var(--color-text-2); box-shadow: var(--mat-edge-gold-hover); }
.role-cell.is-active.is-mid  { border-bottom-color: var(--color-gold); box-shadow: var(--mat-edge-gold-hover); }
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

/* ============ § 003 · 性情图谱 ============ */
.section-tempers { padding-bottom: var(--space-22); }

.temper-stage {
  display: grid;
  grid-template-columns: 380px minmax(0, 1fr);
  gap: var(--space-3);
  align-items: stretch;
}

/* 左:名录 —— 纸感底 + hover 金光,让性情列表像被翻阅过的旧卷 */
.temper-list {
  display: flex;
  flex-direction: column;
  background: var(--color-surface-3);
  position: relative;
  overflow: hidden;
}
.temper-list::before {
  content: '';
  position: absolute; inset: 0;
  pointer-events: none;
  background-image: var(--mat-paper);
  opacity: 0.4;
  z-index: 0;
}
.temper-list > * { position: relative; z-index: 1; }
.temper-row {
  display: grid;
  grid-template-columns: 44px 1fr auto;
  align-items: baseline;
  gap: var(--space-4);
  padding: var(--space-3) var(--space-6);
  text-align: left;
  transition: background var(--duration-fast) var(--ease-out),
              box-shadow var(--duration-fast) var(--ease-out);
}
.temper-row:hover { background: var(--color-surface-2); box-shadow: var(--mat-edge-gold-hover); }
.temper-row.is-active { background: var(--color-surface-1); box-shadow: var(--mat-edge-gold-hover); }
.temper-row.is-active .tr-name::after {
  content: ' ✦';
  color: var(--color-gold);
  font-size: 0.7em;
}
.tr-roman {
  font-family: var(--font-serif-latin);
  font-weight: 500;
  font-size: var(--text-md);
  color: var(--color-text-muted);
}
.temper-row.is-active .tr-roman { color: var(--color-gold); }
.tr-name {
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: var(--text-base);
  letter-spacing: var(--tracking-wide);
  color: var(--color-text-2);
}
.temper-row.is-active .tr-name { color: var(--color-text); }
.tr-games {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text-muted);
}

/* 右:案宗详情 */
.temper-detail {
  background: var(--color-surface-2);
  padding: var(--space-10) var(--space-12);
  display: flex;
  flex-direction: column;
}
.td-meta {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  margin-bottom: var(--space-6);
}
.td-roman {
  font-family: var(--font-serif-latin);
  font-weight: 500;
  font-size: var(--text-4xl);
  line-height: 1;
  color: var(--color-gold);
}
.td-code {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-md);
  color: var(--color-text-muted);
}
.td-title {
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: var(--text-2xl);
  color: var(--color-text);
  letter-spacing: var(--tracking-wider);
  margin-bottom: var(--space-4);
}
.td-body {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-md);
  line-height: var(--leading-loose);
  color: var(--color-text-2);
  max-width: 560px;
}
.td-divider {
  height: 1px;
  background: var(--color-border-strong);
  margin: var(--space-6) 0;
}
.td-stats { display: flex; flex-direction: column; gap: var(--space-3); }
.ts-row {
  display: grid;
  grid-template-columns: 72px minmax(0, 1fr) 72px;
  align-items: center;
  gap: var(--space-4);
}
.ts-label {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-md);
  color: var(--color-text-muted);
}
.ts-bar {
  display: block;
  height: 6px;
  background: var(--color-surface-3);
  overflow: hidden;
}
.ts-fill {
  display: block;
  height: 100%;
  transition: width 0.9s var(--ease-out);
}
.ts-fill.is-gold  { background: var(--color-gold); }
.ts-fill.is-text  { background: var(--color-text-2); }
.ts-fill.is-blood { background: var(--color-blood); }
.ts-val {
  font-family: var(--font-mono);
  font-size: var(--text-xs);
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text);
  text-align: right;
}
.td-foot {
  margin-top: var(--space-5);
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-md);
  color: var(--color-text-muted);
}
.td-empty {
  margin-top: auto;
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  letter-spacing: var(--tracking-wide);
}

/* ============ § 004 · 全宽色带 + 图表 ============ */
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

/* 图表看板 */
.viz-grid {
  display: grid;
  grid-template-columns: 300px 1.25fr 1fr;
  gap: var(--space-3);
  margin-top: var(--space-14);
}
.viz-panel {
  background: var(--color-surface-2);
  padding: var(--space-6) var(--space-7) var(--space-7);
  display: flex;
  flex-direction: column;
}
.vz-head {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  margin-bottom: var(--space-6);
  padding-bottom: var(--space-3);
  border-bottom: var(--border-hair) solid var(--color-border);
}
.vz-title {
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: var(--text-base);
  color: var(--color-text);
}
.vz-sub {
  font-family: var(--font-mono);
  font-size: 9px;
  letter-spacing: var(--tracking-mono-md);
  color: var(--color-gold);
}
.vz-empty {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  color: var(--color-text-muted);
  margin: auto 0;
  padding: var(--space-8) 0;
}

/* 环图 */
.donut-wrap {
  position: relative;
  width: 168px;
  margin: var(--space-2) auto var(--space-4);
}
.donut { display: block; width: 100%; }
.donut circle {
  fill: none;
  stroke-width: 10;
}
.donut-track { stroke: var(--color-surface-3); }
.donut-good {
  stroke: var(--color-text-2);
  transition: stroke-dasharray 1.1s var(--ease-out);
}
.donut-wolf {
  stroke: var(--color-blood);
  transition: stroke-dasharray 1.1s var(--ease-out) 0.3s;
}
.donut-center {
  position: absolute;
  inset: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 2px;
}
.dc-num {
  font-family: var(--font-serif-latin);
  font-weight: 500;
  font-size: var(--text-4xl);
  line-height: 1;
  color: var(--color-text);
}
.dc-label {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  color: var(--color-text-muted);
}
.donut-legend {
  display: flex;
  justify-content: center;
  gap: var(--space-6);
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text-2);
}
.dl-item { display: inline-flex; align-items: center; gap: var(--space-2); }
.dl-dot {
  width: 8px;
  height: 8px;
  display: inline-block;
}
.dl-dot.is-good { background: var(--color-text-2); }
.dl-dot.is-wolf { background: var(--color-blood); }

/* 条形图 */
.bars { display: flex; flex-direction: column; gap: var(--space-4); }
.bar-row {
  display: grid;
  grid-template-columns: 64px minmax(0, 1fr) 48px;
  align-items: center;
  gap: var(--space-4);
}
.bar-name {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  color: var(--color-text-2);
  letter-spacing: var(--tracking-wide);
}
.bar-track {
  display: block;
  height: 10px;
  background: var(--color-surface-3);
  overflow: hidden;
}
.bar-fill {
  display: block;
  height: 100%;
  transition: width 0.9s var(--ease-out);
}
.bar-fill.is-wolf { background: var(--color-blood); }
.bar-fill.is-good { background: var(--color-text-muted); }
.bar-fill.is-mid  { background: var(--color-gold-dim); }
.bar-val {
  font-family: var(--font-mono);
  font-size: var(--text-xs);
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text);
  text-align: right;
}

/* 点图 */
.dots { display: flex; flex-direction: column; gap: var(--space-6); margin-top: var(--space-2); }
.dot-row {
  display: grid;
  grid-template-columns: 104px minmax(0, 1fr) 96px;
  align-items: center;
  gap: var(--space-4);
}
.dot-name {
  font-family: var(--font-mono);
  font-size: var(--text-xs);
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text-2);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.dot-axis {
  position: relative;
  display: block;
  height: 24px;
  border-bottom: var(--border-hair) solid var(--color-border-strong);
}
.dot-tick {
  position: absolute;
  bottom: -3px;
  width: 1px;
  height: 6px;
  background: var(--color-border-strong);
}
.dot-gem {
  position: absolute;
  bottom: 0;
  transform: translate(-50%, 50%) rotate(45deg);
  background: var(--color-gold);
  box-shadow: 0 0 12px rgba(201, 162, 74, 0.45);
  transition: left 0.9s var(--ease-out);
}
.dot-val {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text);
  text-align: right;
}
.dots-axis-label {
  display: grid;
  grid-template-columns: 104px minmax(0, 1fr) 96px;
  gap: var(--space-4);
}
.dal-scale {
  display: flex;
  justify-content: space-between;
  font-family: var(--font-mono);
  font-size: 9px;
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text-muted);
}
.dal-scale i { font-style: normal; }

/* 第二排:柱状 */
.viz-grid-2 {
  display: grid;
  grid-template-columns: 1.6fr 1fr;
  gap: var(--space-3);
  margin-top: var(--space-3);
}
.cols {
  flex: 1;
  display: flex;
  align-items: stretch;
  gap: var(--space-3);
  padding-top: var(--space-2);
}
.col {
  flex: 1;
  max-width: 76px; /* 数据点少时柱子不至于肥成砖 */
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: var(--space-2);
}
.col-val {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text-2);
}
.col-track {
  width: 100%;
  height: 110px;
  display: flex;
  align-items: flex-end;
  background: var(--color-surface-3);
}
.col-fill {
  display: block;
  width: 100%;
  background: var(--color-text-muted);
  transition: height 0.9s var(--ease-out);
}
.col-fill.is-gold  { background: var(--color-gold-dim); }
.col-fill.is-blood { background: var(--color-blood); }
.viz-grid-2.has-duration { grid-template-columns: 1.4fr 1fr 1fr; }
.col-date {
  font-family: var(--font-mono);
  font-size: 9px;
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text-muted);
  white-space: nowrap;
}
.cols-hist { max-width: 320px; }

/* 第三排:胜负带 */
.viz-strip {
  margin-top: var(--space-3);
  background: var(--color-surface-2);
  padding: var(--space-6) var(--space-7) var(--space-6);
}
.strip-ticks {
  display: flex;
  gap: 3px;
  margin-bottom: var(--space-4);
}
.strip-ticks .tick {
  flex: 1;
  height: 20px;
  transition: opacity 0.4s var(--ease-out);
}
.strip-ticks .tick.is-good { background: var(--color-text-muted); }
.strip-ticks .tick.is-wolf { background: var(--color-blood); }
.strip-legend {
  display: flex;
  gap: var(--space-6);
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text-2);
}
.sl-item { display: inline-flex; align-items: center; gap: var(--space-2); }

/* facts 条:从"挤一行"改成横向 wrap,单条上限收窄,不容易挤断 */
.viz-facts {
  margin-top: var(--space-10);
  display: flex;
  justify-content: center;
  flex-wrap: wrap;
  align-items: baseline;
  column-gap: var(--space-7);
  row-gap: var(--space-4);
  font-family: var(--font-mono);
  font-size: var(--text-xs);
  letter-spacing: var(--tracking-mono-md);
  color: var(--color-text-muted);
  padding: 0 var(--space-6);
}
.viz-facts > span:not(.vf-sep) {
  white-space: nowrap;
}
.viz-facts .vf-sep {
  color: var(--color-gold);
  font-size: 9px;
}

/* ============ 终章 CTA ============ */
.closing {
  padding: var(--space-25) 0 var(--space-22);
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
  /* 单列时 role-detail 内立绘不全宽,收敛到 300px 居中 */
  .role-detail { align-items: center; text-align: center; }
  .rd-portrait { max-width: 300px; }
  .rd-title-row { max-width: 300px; width: 100%; }
  .rd-note-label, .rd-note { max-width: 500px; text-align: center; }
  .role-mini-grid { grid-template-columns: repeat(5, 1fr); }
  .temper-stage { grid-template-columns: 1fr; }
  .viz-grid { grid-template-columns: 1fr; }
  .viz-grid-2 { grid-template-columns: 1fr; }
  .cols-hist { max-width: none; }
  .tally-row { grid-template-columns: repeat(2, 1fr); row-gap: var(--space-12); }
  .tally-cell:nth-child(3) { border-left: none; padding-left: 0; }
}
</style>
