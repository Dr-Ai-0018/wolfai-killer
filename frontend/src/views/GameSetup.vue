<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import {
  PLAYER_OPTIONS, WOLF_ROLE_CODES, DEFAULT_ROLES, DEFAULT_MODELS,
  buildEmptyRoleConfig, buildRecommendedRoleConfig, withBalancedVillagers,
  getRoleCount, countRoles, countWolves, getMaxWolves,
  canIncreaseRoleCount, canDecreaseRoleCount,
  getModelId, getModelLabel,
} from '@/gameSetup'
import {
  applyPresetToSetup, toggleHumanSeatSelection, sanitizeHumanSeats,
  buildGameCreationPayload, loadSetupResources, validateGameSetup,
} from '@/gameSetupFlow'
import { configApi, gameApi } from '@/api'
import { rolePortraitUrl } from '@/utils/rolePortraits'
import { storeSeatSecrets } from '@/gameSeatAccess'

const router = useRouter()

/* ============ 资源 ============ */

const roles     = ref(DEFAULT_ROLES)
const models    = ref(DEFAULT_MODELS)
const presets   = ref([])
const loading   = ref(true)
const loadError = ref('')

onMounted(async () => {
  try {
    const snap = await loadSetupResources(configApi)
    roles.value   = snap.roles
    models.value  = snap.models
    presets.value = snap.presets
  } catch (e) {
    loadError.value = e?.message || '配置加载失败'
  } finally {
    loading.value = false
  }
})

/* ============ 状态 ============ */

const config = reactive({
  totalPlayers: 9,
  roleConfig: buildRecommendedRoleConfig(9),
  humanSeats: [],
  seatModelMap: {},
  aiConfig: { randomModel: true },
  godMode: { enabled: false, password: '' },
  preset: { id: '', name: '', roleConfig: null },
})

const activePresetId = ref('')

/* ============ 派生 ============ */

const configured  = computed(() => countRoles(config.roleConfig))
const wolvesCount = computed(() => countWolves(config.roleConfig))
const goodsCount  = computed(() => {
  const goodCodes = roles.value
    .filter(r => r.camp !== '狼人阵营' && r.camp !== '第三方阵营')
    .map(r => r.code)
  return goodCodes.reduce((n, c) => n + getRoleCount(config.roleConfig, c), 0)
})
const midCount = computed(() => configured.value - wolvesCount.value - goodsCount.value)

const roleCountValid = computed(() => configured.value === config.totalPlayers)
const wolfCountValid = computed(() => wolvesCount.value > 0 && wolvesCount.value <= getMaxWolves(config.totalPlayers))
const passwordError  = computed(() => {
  if (!config.godMode.enabled) return ''
  if (!config.godMode.password || config.godMode.password.length < 4) return '上帝密码至少 4 位'
  return ''
})
const validationMsg = computed(() => validateGameSetup(roleCountValid.value, wolfCountValid.value, passwordError.value))
const canSubmit = computed(() => !validationMsg.value && !submitting.value)

const seats = computed(() => Array.from({ length: config.totalPlayers }, (_, i) => i + 1))
const aiSeats = computed(() => seats.value.filter(s => !config.humanSeats.includes(s)))

/* 案卷概要:阵营占比条(以座位数为分母,未配满时右侧留空即"空位") */
const compo = computed(() => {
  const total = Math.max(config.totalPlayers, 1)
  return {
    wolf: (wolvesCount.value / total) * 100,
    good: (goodsCount.value / total) * 100,
    mid:  (midCount.value  / total) * 100,
  }
})

const humanSeatText = computed(() => {
  if (!config.humanSeats.length) return '无 · 观战局'
  const list = [...config.humanSeats].sort((a, b) => a - b)
    .map(s => String(s).padStart(2, '0')).join(' ')
  return `${config.humanSeats.length} 人 · 座 ${list}`
})

const ROLE_GLYPH = {
  WOLF: '狼', WOLF_KING: '王', WHITE_WOLF: '白', BEAUTY: '美',
  SEER: '预', WITCH: '巫', GUARD: '守', HUNTER: '猎', FOX: '狐',
  ANGEL: '天', SCAPEGOAT: '替', MASON: '共', SUPER_SAINT: '圣',
  CUPID: '丘', IDIOT: '痴', ELDER: '老', WILD_CHILD: '野',
  CURSED: '诅', BLESSED: '祝', VILLAGER: '民',
}
function glyphOf(role) { return ROLE_GLYPH[role.code] || role.name?.[0] || '·' }

// 狼阵 + 中立 = 主角行(大卡);民阵 = 群像(小卡 7 列)。
// 后端现有 19 角色:狼 4 + 民 14 + 中立 1 → 5 大卡一行 + 14 小卡 7×2,恰好无落单。
const featuredRoles = computed(() => {
  const wolf = [], mid = []
  for (const r of roles.value) {
    if (r.camp === '狼人阵营') wolf.push(r)
    else if (r.camp === '第三方阵营') mid.push(r)
  }
  return [...wolf, ...mid]
})
const commonRoles = computed(() =>
  roles.value.filter(r => r.camp !== '狼人阵营' && r.camp !== '第三方阵营')
)

/* ============ 交互 ============ */

function selectPlayerCount(n) {
  config.totalPlayers = n
  config.roleConfig = buildRecommendedRoleConfig(n)
  config.humanSeats = sanitizeHumanSeats(config.humanSeats, n)
  config.seatModelMap = Object.fromEntries(
    Object.entries(config.seatModelMap).filter(([s]) => Number(s) <= n)
  )
  activePresetId.value = ''
  config.preset = { id: '', name: '', roleConfig: null }
}

function selectPreset(preset) {
  activePresetId.value = preset.id
  applyPresetToSetup(config, preset)
  config.humanSeats = sanitizeHumanSeats(config.humanSeats, config.totalPlayers)
  config.preset = { id: preset.id, name: preset.name, roleConfig: { ...preset.role_config } }
}

function bumpRole(code, delta) {
  const cur = getRoleCount(config.roleConfig, code)
  if (delta > 0 && !canIncreaseRoleCount(code, config.roleConfig, config.totalPlayers)) return
  if (delta < 0 && !canDecreaseRoleCount(code, config.roleConfig, config.totalPlayers)) return
  config.roleConfig = { ...config.roleConfig, [code]: cur + delta }
  activePresetId.value = ''
}

function autofillVillagers() {
  config.roleConfig = withBalancedVillagers(config.roleConfig, config.totalPlayers)
  activePresetId.value = ''
}

function toggleHumanSeat(seat) {
  config.humanSeats = toggleHumanSeatSelection(config.humanSeats, seat)
}

function setSeatModel(seat, modelId) {
  config.seatModelMap = { ...config.seatModelMap, [seat]: modelId }
}

/* ============ 提交 ============ */

const submitting = ref(false)
const submitError = ref('')

async function submit() {
  if (!canSubmit.value) return
  submitting.value = true
  submitError.value = ''
  try {
    const payload = buildGameCreationPayload(config)
    const res = await gameApi.create(payload)
    const gameId = res.data?.game_id || res.data?.id
    if (!gameId) throw new Error('后端未返回 game_id')
    storeSeatSecrets(gameId, res.data?.seat_secrets)
    const seatParam = config.humanSeats.length === 1 ? `/${config.humanSeats[0]}` : ''
    router.push(`/game/${gameId}${seatParam}`)
  } catch (e) {
    submitError.value = e?.response?.data?.detail || e?.message || '创建对局失败'
    submitting.value = false
  }
}

/* ============ 阵营标签 helper ============ */
function campOf(role) {
  if (WOLF_ROLE_CODES.includes(role.code)) return 'wolf'
  if (role.camp === '第三方阵营') return 'mid'
  return 'good'
}
function campLabel(kind) {
  return kind === 'wolf' ? 'WOLF · 狼阵' : kind === 'mid' ? 'MID · 中立' : 'GOOD · 民阵'
}
</script>

<template>
  <div class="setup">

    <!-- ============ 页头:标题左 · 引言右,一行收束 ============ -->
    <header class="page-head">
      <span class="page-num" aria-hidden="true">II</span>
      <div class="ph-left">
        <div class="chapter-marker">CHAPTER · II · SET THE BOARD</div>
        <h1 class="page-title">开始对局</h1>
      </div>
      <p class="page-lede">
        配座位、择身份、点智者、择真人 ——<br>一场审判由此立案,月出为准。
      </p>
    </header>

    <div v-if="loading" class="notice">正在从卷宗调取角色与模型清单 …</div>
    <div v-else-if="loadError" class="notice notice-err">加载失败:{{ loadError }}</div>

    <!-- ============ 工作台双栏:左配置流 · 右案卷概要(吸顶) ============ -->
    <div v-else class="setup-layout">
      <div class="setup-main">

        <!-- ============ § I · 快速立局(紧凑带) ============ -->
        <section class="section">
          <div class="section-head">
            <span class="section-num">§ I</span>
            <h2 class="section-title">快速立局</h2>
            <span class="section-rule"></span>
          </div>
          <div class="quick-row">
            <span class="q-label">座上几人</span>
            <div class="player-count">
              <button
                v-for="n in PLAYER_OPTIONS"
                :key="n"
                type="button"
                class="pc-btn"
                :class="{ 'is-active': config.totalPlayers === n }"
                @click="selectPlayerCount(n)"
              >{{ n }}</button>
            </div>
          </div>
          <div v-if="presets.length" class="quick-row">
            <span class="q-label">预设卷宗</span>
            <div class="preset-chips">
              <button
                v-for="p in presets"
                :key="p.id"
                type="button"
                class="preset-chip"
                :class="{ 'is-active': activePresetId === p.id }"
                @click="selectPreset(p)"
              >
                <span class="chip-name">{{ p.name }}</span>
                <span class="chip-meta">{{ p.total_players }} 人</span>
              </button>
              <button type="button" class="preset-chip aux" @click="autofillVillagers">自动补村民</button>
            </div>
          </div>
        </section>

        <!-- ============ § II · 何为板(主角段,最重) ============ -->
        <section class="section section-board">
          <div class="section-head">
            <span class="section-num">§ II</span>
            <h2 class="section-title">何为板</h2>
            <span class="section-rule"></span>
          </div>

          <!-- 主角行:狼阵 4 + 中立 1 = 5 张大卡 -->
          <div class="role-row-label">
            <span class="rrl-tag wolf">主 角 · 狼阵与中立</span>
            <span class="rrl-rule"></span>
          </div>
          <div class="role-grid-featured">
            <div
              v-for="r in featuredRoles"
              :key="r.code"
              class="role-card featured"
              :class="[`is-${campOf(r)}`, { 'is-picked': getRoleCount(config.roleConfig, r.code) > 0 }]"
            >
              <img v-if="rolePortraitUrl(r.code, 'card')" class="rc-bg" :src="rolePortraitUrl(r.code, 'card')" alt="" aria-hidden="true" loading="lazy" />
              <div class="rc-head">
                <span class="rc-glyph">{{ glyphOf(r) }}</span>
                <div class="rc-title">
                  <div class="rc-name">{{ r.name }}</div>
                  <div class="rc-camp">{{ campLabel(campOf(r)) }}</div>
                </div>
              </div>
              <div class="rc-controls">
                <button type="button" class="stepper" :disabled="!canDecreaseRoleCount(r.code, config.roleConfig, config.totalPlayers)" @click="bumpRole(r.code, -1)">−</button>
                <span class="stepper-count">{{ getRoleCount(config.roleConfig, r.code) }}</span>
                <button type="button" class="stepper" :disabled="!canIncreaseRoleCount(r.code, config.roleConfig, config.totalPlayers)" @click="bumpRole(r.code, 1)">+</button>
              </div>
            </div>
          </div>

          <!-- 群像:民阵 14 张 = 7 × 2 -->
          <div class="role-row-label">
            <span class="rrl-tag good">群 像 · 民阵</span>
            <span class="rrl-rule"></span>
          </div>
          <div class="role-grid-commons">
            <div
              v-for="r in commonRoles"
              :key="r.code"
              class="role-card compact"
              :class="{ 'is-picked': getRoleCount(config.roleConfig, r.code) > 0 }"
            >
              <div class="rc-compact-head">
                <span class="rc-glyph-sm">{{ glyphOf(r) }}</span>
                <span class="rc-name-sm">{{ r.name }}</span>
              </div>
              <div class="rc-controls">
                <button type="button" class="stepper" :disabled="!canDecreaseRoleCount(r.code, config.roleConfig, config.totalPlayers)" @click="bumpRole(r.code, -1)">−</button>
                <span class="stepper-count">{{ getRoleCount(config.roleConfig, r.code) }}</span>
                <button type="button" class="stepper" :disabled="!canIncreaseRoleCount(r.code, config.roleConfig, config.totalPlayers)" @click="bumpRole(r.code, 1)">+</button>
              </div>
            </div>
          </div>
        </section>

        <!-- ============ § III · 何座为你(整行座位条) ============ -->
        <section class="section">
          <div class="section-head is-sub">
            <span class="section-num">§ III</span>
            <h2 class="section-title">何座为你</h2>
            <span class="section-rule"></span>
            <div class="tally">点选座位切换 真人 / 智者</div>
          </div>
          <div class="seat-strip" :style="{ gridTemplateColumns: `repeat(${config.totalPlayers}, 1fr)` }">
            <button
              v-for="s in seats"
              :key="s"
              type="button"
              class="seat-btn"
              :class="{ 'is-human': config.humanSeats.includes(s) }"
              @click="toggleHumanSeat(s)"
            >
              <span class="seat-num">{{ s.toString().padStart(2, '0') }}</span>
              <span class="seat-kind">{{ config.humanSeats.includes(s) ? '真人' : '智者' }}</span>
            </button>
          </div>
          <p class="hint">不勾任何座位,则为纯 AI 对局 —— 你以旁观者之眼看智者们互相撕咬。</p>
        </section>

        <!-- ============ § IV · 智者其谁 ============ -->
        <section class="section">
          <div class="section-head">
            <span class="section-num">§ IV</span>
            <h2 class="section-title">智者其谁</h2>
            <span class="section-rule"></span>
            <div class="tally">MODELS · {{ models.length }} 备</div>
          </div>
          <div class="ai-mode-row">
            <label class="check-row">
              <input type="checkbox" v-model="config.aiConfig.randomModel" />
              <span class="check-label">随机分配大模型 —— 每个智者从池中抽取一枚,不同 AI 不同思路,博弈层次更厚</span>
            </label>
          </div>

          <div class="model-pool">
            <div class="pool-head">
              <span class="pool-label">MODEL POOL</span>
              <span class="pool-note">{{ config.aiConfig.randomModel ? '本局智者将在此池中随机抽取' : '为每一座指定一枚,或留空走池中随机' }}</span>
            </div>
            <div class="pool-chips">
              <span v-for="m in models" :key="getModelId(m)" class="pool-chip">
                <span class="chip-mark">◇</span>
                <span class="chip-name">{{ getModelLabel(m) }}</span>
              </span>
            </div>
          </div>

          <div v-if="!config.aiConfig.randomModel && aiSeats.length" class="seat-model-table">
            <div class="smt-head">
              <div>SEAT · 座 位</div>
              <div>MODEL · 指定大模型</div>
            </div>
            <div v-for="s in aiSeats" :key="s" class="smt-row">
              <div class="smt-seat">{{ s.toString().padStart(2, '0') }} · 智者</div>
              <div class="smt-cell">
                <select
                  :value="config.seatModelMap[s] || ''"
                  @change="setSeatModel(s, $event.target.value)"
                  class="model-select"
                >
                  <option value="">— 留空,走池中随机 —</option>
                  <option v-for="m in models" :key="getModelId(m)" :value="getModelId(m)">{{ getModelLabel(m) }}</option>
                </select>
              </div>
            </div>
          </div>
        </section>

        <!-- ============ § V · 上帝之眼(细带收尾) ============ -->
        <section class="section section-last">
          <div class="section-head is-sub">
            <span class="section-num">§ V</span>
            <h2 class="section-title">上帝之眼</h2>
            <span class="section-rule"></span>
            <div class="tally">OPTIONAL · 可选</div>
          </div>
          <div class="god-band">
            <label class="check-row">
              <input type="checkbox" v-model="config.godMode.enabled" />
              <span class="check-label">开启上帝视角</span>
            </label>
            <input
              v-if="config.godMode.enabled"
              type="password"
              v-model="config.godMode.password"
              placeholder="设定密钥 · ≥ 4 位"
              class="input"
            />
          </div>
          <p class="hint">
            持钥者可透视全部真实身份与每一次夜间决策;未开启则无人可窥卷宗内页。
            密钥纯本地校验,不进 URL、不进日志。
          </p>
        </section>

      </div>

      <!-- ============ 案卷概要 · 吸顶侧栏 ============ -->
      <aside class="setup-side">
        <div class="case-panel">
          <div class="cp-head">
            <span class="cp-title">案 卷 概 要</span>
            <span class="cp-latin">CASE FILE</span>
          </div>

          <div class="cp-compo">
            <div class="cp-label">
              <span>板 子 构 成</span>
              <span class="cp-count" :class="roleCountValid ? 'is-ok' : 'is-err'">{{ configured }} / {{ config.totalPlayers }}</span>
            </div>
            <div class="cp-bar" aria-hidden="true">
              <span class="seg seg-wolf" :style="{ width: compo.wolf + '%' }"></span>
              <span class="seg seg-good" :style="{ width: compo.good + '%' }"></span>
              <span class="seg seg-mid"  :style="{ width: compo.mid + '%' }"></span>
            </div>
            <div class="cp-legend">
              <span class="lw">狼 {{ wolvesCount }}</span>
              <span class="lg">民 {{ goodsCount }}</span>
              <span class="lm">中立 {{ midCount }}</span>
              <span class="le" v-if="!roleCountValid">空位 {{ config.totalPlayers - configured }}</span>
            </div>
          </div>

          <dl class="cp-rows">
            <div class="cp-row">
              <dt>卷宗</dt>
              <dd>{{ activePresetId ? config.preset.name : '自定义板子' }}</dd>
            </div>
            <div class="cp-row">
              <dt>真人</dt>
              <dd>{{ humanSeatText }}</dd>
            </div>
            <div class="cp-row">
              <dt>智者</dt>
              <dd>{{ aiSeats.length }} 位 · {{ config.aiConfig.randomModel ? '随机抽取' : '手动指定' }}</dd>
            </div>
            <div class="cp-row">
              <dt>上帝</dt>
              <dd :class="{ 'dd-gold': config.godMode.enabled }">{{ config.godMode.enabled ? '已开启 · 持钥可窥' : '未开启' }}</dd>
            </div>
          </dl>

          <div class="cp-status" :class="validationMsg ? 'is-err' : 'is-ok'">
            {{ validationMsg || '立案就绪 · 月出为凭' }}
          </div>

          <button
            type="button"
            class="btn btn-primary cp-cta"
            :disabled="!canSubmit"
            @click="submit"
          >{{ submitting ? '立案中 …' : '立 案 开 局 →' }}</button>

          <div v-if="submitError" class="submit-err">{{ submitError }}</div>
        </div>
      </aside>
    </div>

  </div>
</template>

<style scoped>
.setup {
  max-width: var(--page-max);
  margin: 0 auto;
  padding: var(--space-12) var(--page-pad-x) var(--space-25);
}

/* ============ 页头:章号 · 标题 · 引言 三段错落 ============ */
.page-head {
  display: flex;
  align-items: flex-end;
  gap: var(--space-8);
  padding: var(--space-4) 0 var(--space-12);
  border-bottom: var(--border-hair) solid var(--color-border);
  margin-bottom: var(--space-12);
}
/* 大罗马章号：书页边缘题标,暗棕不刺目,只作层次锚点 */
.page-num {
  font-family: var(--font-serif-latin);
  font-weight: 400;
  font-size: 168px;
  line-height: 0.8;
  letter-spacing: -0.04em;
  color: var(--color-border-strong);
  align-self: flex-end;
  flex-shrink: 0;
  padding-bottom: 4px;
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
.page-lede {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-base);
  color: var(--color-text-muted);
  line-height: var(--leading-relaxed);
  text-align: right;
  flex-shrink: 0;
}

.notice {
  padding: var(--space-8);
  color: var(--color-text-2);
  font-family: var(--font-serif-cjk);
  text-align: center;
  border: var(--border-hair) dashed var(--color-border-strong);
}
.notice-err { color: var(--color-blood-hover); }

/* ============ 工作台双栏 ============ */
/* 注意:侧栏列必须随行拉伸(默认 stretch),case-panel 的 sticky 才有行程;
 * 加 align-items: start 会把列压成内容高,吸顶直接失效。 */
.setup-layout {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 316px;
  gap: var(--space-14);
}
.setup-main { min-width: 0; }

/* ============ Section 通用 ============ */
.section {
  padding: var(--space-8) 0 var(--space-10);
  border-bottom: var(--border-hair) solid var(--color-border);
}
.section-board { padding-bottom: var(--space-12); }
.section-last { border-bottom: none; }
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

/* 次级 section-head:标题缩小,rule 收细,让主段落有分量差 */
.section-head.is-sub {
  gap: var(--space-4);
  margin-bottom: var(--space-5);
  align-items: center;
}
.section-head.is-sub .section-num {
  font-size: var(--text-xs);
  color: var(--color-gold-dim);
}
.section-head.is-sub .section-title {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-md);
  letter-spacing: var(--tracking-wider);
  color: var(--color-text-2);
}
.section-head.is-sub .section-rule {
  background: var(--color-border);
}
.section-head.is-sub .tally {
  font-size: 10px;
  color: var(--color-text-muted);
}
.tally {
  font-family: var(--font-mono);
  font-size: var(--text-xs);
  letter-spacing: var(--tracking-mono-md);
  color: var(--color-text-muted);
  display: flex;
  gap: var(--space-2);
}

.hint {
  font-family: var(--font-sans);
  font-size: var(--text-sm);
  color: var(--color-text-muted);
  margin-top: var(--space-5);
  line-height: var(--leading-relaxed);
}

/* ============ § I · 快速立局:label + 控件 双行紧凑带 ============ */
.quick-row {
  display: grid;
  grid-template-columns: 96px minmax(0, 1fr);
  align-items: center;
  gap: var(--space-6);
}
.quick-row + .quick-row {
  margin-top: var(--space-4);
  padding-top: var(--space-4);
  border-top: var(--border-hair) solid var(--color-border);
}
.q-label {
  font-family: var(--font-mono);
  font-size: var(--text-xs);
  letter-spacing: var(--tracking-mono-md);
  color: var(--color-text-muted);
}
.player-count { display: flex; flex-wrap: wrap; gap: var(--space-2); }
.pc-btn {
  min-width: 52px;
  padding: var(--space-3) var(--space-4);
  background: var(--color-surface-2);
  border-bottom: 2px solid transparent;
  color: var(--color-text-2);
  font-family: var(--font-serif-latin);
  font-size: var(--text-lg);
  font-weight: 500;
  transition: all var(--duration-fast) var(--ease-out);
}
.pc-btn:hover { background: var(--color-surface-1); color: var(--color-text); }
.pc-btn.is-active {
  background: var(--color-surface-1);
  border-bottom-color: var(--color-gold);
  color: var(--color-gold);
}

.preset-chips {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2);
  align-items: center;
}
.preset-chip {
  display: inline-flex;
  align-items: baseline;
  gap: var(--space-2);
  padding: var(--space-3) var(--space-5);
  border-bottom: 2px solid transparent;
  color: var(--color-text-2);
  background: var(--color-surface-2);
  transition: all var(--duration-fast) var(--ease-out);
}
.preset-chip .chip-name {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-base);
  letter-spacing: var(--tracking-wide);
}
.preset-chip .chip-meta {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-md);
  color: var(--color-text-muted);
}
.preset-chip:hover { background: var(--color-surface-1); color: var(--color-text); }
.preset-chip.is-active {
  background: var(--color-surface-1);
  border-bottom-color: var(--color-gold);
  color: var(--color-gold);
}
.preset-chip.aux {
  background: transparent;
  border: var(--border-hair) dashed var(--color-border-strong);
  color: var(--color-text-muted);
}
.preset-chip.aux:hover { color: var(--color-gold); border-color: var(--color-gold); }

/* ============ § II · 板:主角 5 大卡 + 群像 7 列 ============ */
.role-row-label {
  display: flex;
  align-items: center;
  gap: var(--space-5);
  margin: var(--space-6) 0 var(--space-4);
}
.rrl-tag {
  font-family: var(--font-mono);
  font-size: var(--text-xs);
  letter-spacing: var(--tracking-mono-lg);
}
.rrl-tag.wolf { color: var(--color-blood-hover); }
.rrl-tag.good { color: var(--color-text-2); }
.rrl-rule { flex: 1; height: 1px; background: var(--color-border); }

.role-grid-featured {
  display: grid;
  grid-template-columns: repeat(5, 1fr);
  gap: var(--space-3);
  margin-bottom: var(--space-6);
}
.role-grid-commons {
  display: grid;
  grid-template-columns: repeat(7, 1fr);
  gap: var(--space-3);
}

.role-card {
  background: var(--color-surface-2);
  display: flex;
  flex-direction: column;
  gap: var(--space-4);
  border-bottom: 2px solid transparent;
  transition: background var(--duration-normal) var(--ease-out),
              border-color var(--duration-normal) var(--ease-out);
}
.role-card:hover { background: var(--color-surface-1); }
.role-card.featured {
  padding: var(--space-5) var(--space-5);
  min-height: 132px;
  position: relative;
  overflow: hidden;
}
/* 立绘暗浮层:右侧渐隐圆章,选中/悬停时浮现 */
.role-card.featured > :not(.rc-bg) { position: relative; }
.rc-bg {
  position: absolute;
  right: -16%;
  top: 50%;
  transform: translateY(-50%);
  width: 76%;
  aspect-ratio: 1 / 1;
  object-fit: cover;
  opacity: 0.14;
  pointer-events: none;
  -webkit-mask-image: radial-gradient(circle at center, black 42%, transparent 78%);
  mask-image: radial-gradient(circle at center, black 42%, transparent 78%);
  transition: opacity var(--duration-normal) var(--ease-out);
}
.role-card.featured:hover .rc-bg,
.role-card.featured.is-picked .rc-bg { opacity: 0.28; }
.role-card.compact  {
  padding: var(--space-3) var(--space-3);
  gap: var(--space-3);
  position: relative;
  overflow: hidden;
}
/* 民众卡·纸纹底 + hover 金光边 —— 让灰卡"皮肤"活起来 */
.role-card.compact::before {
  content: '';
  position: absolute; inset: 0;
  pointer-events: none;
  background-image: var(--mat-paper);
  opacity: 0.55;
  z-index: 0;
}
.role-card.compact > * { position: relative; z-index: 1; }
.role-card.compact:hover {
  box-shadow: var(--mat-edge-gold-hover);
}
.role-card.is-picked {
  background: var(--color-surface-1);
  border-bottom-color: var(--color-gold-dim);
}
.role-card.compact.is-picked { box-shadow: var(--mat-edge-gold-hover); }
.role-card.is-wolf.is-picked { border-bottom-color: var(--color-blood-hover); }
.role-card.compact.is-wolf.is-picked { box-shadow: var(--mat-edge-blood-hover); }

.rc-head {
  display: flex;
  align-items: center;
  gap: var(--space-4);
}
.rc-glyph {
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: 42px;
  line-height: 1;
  color: var(--color-text);
}
.role-card.is-wolf .rc-glyph { color: var(--color-blood-hover); text-shadow: 0 0 22px rgba(165,50,42,0.3); }
.role-card.is-mid .rc-glyph  { color: var(--color-gold); text-shadow: 0 0 22px rgba(201,162,74,0.25); }
.rc-title { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
.rc-name {
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: var(--text-md);
  color: var(--color-text);
  letter-spacing: var(--tracking-wide);
  white-space: nowrap;
}
.rc-camp {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text-muted);
}
.role-card.is-wolf .rc-camp { color: var(--color-blood-hover); }
.role-card.is-mid  .rc-camp { color: var(--color-gold); }

.rc-compact-head {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  min-width: 0;
}
.rc-glyph-sm {
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: 24px;
  line-height: 1;
  color: var(--color-text);
}
.rc-name-sm {
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: var(--text-sm);
  color: var(--color-text-2);
  letter-spacing: var(--tracking-wide);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.role-card.compact.is-picked .rc-name-sm { color: var(--color-text); }

.rc-controls {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2);
  padding-top: var(--space-3);
  border-top: var(--border-hair) solid var(--color-border);
}
.stepper {
  width: 24px;
  height: 24px;
  border: var(--border-hair) solid var(--color-border-strong);
  color: var(--color-text-2);
  font-family: var(--font-mono);
  font-size: var(--text-md);
  line-height: 1;
  transition: all var(--duration-fast) var(--ease-out);
}
.stepper:hover:not(:disabled) { border-color: var(--color-gold); color: var(--color-gold); }
.stepper:disabled { opacity: 0.3; cursor: not-allowed; }
.stepper-count {
  min-width: 20px;
  text-align: center;
  font-family: var(--font-mono);
  color: var(--color-text);
  font-size: var(--text-base);
}

/* ============ § III · 座位:整行等分条,永不落单 ============ */
.seat-strip {
  display: grid;
  gap: var(--space-2);
}
.seat-btn {
  padding: var(--space-5) 0 var(--space-4);
  background: var(--color-surface-2);
  border-bottom: 2px solid transparent;
  color: var(--color-text-2);
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: var(--space-2);
  transition: all var(--duration-fast) var(--ease-out);
  position: relative;
  overflow: hidden;
}
/* 座位卡·蚀刻斜纹 + hover 金边光,呼应"卷宗记名"的手感 */
.seat-btn::before {
  content: '';
  position: absolute; inset: 0;
  pointer-events: none;
  background-image: var(--mat-etched);
  z-index: 0;
}
.seat-btn > * { position: relative; z-index: 1; }
.seat-btn:hover {
  background: var(--color-surface-1);
  box-shadow: var(--mat-edge-gold-hover);
}
.seat-btn.is-human {
  background: var(--color-surface-1);
  border-bottom-color: var(--color-blood-hover);
  color: var(--color-text);
  box-shadow: var(--mat-edge-blood-hover);
}
.seat-num {
  font-family: var(--font-serif-latin);
  font-weight: 500;
  font-size: var(--text-xl);
  letter-spacing: var(--tracking-mono-sm);
}
.seat-kind {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  letter-spacing: var(--tracking-wider);
  color: var(--color-text-muted);
}
.seat-btn.is-human .seat-kind { color: var(--color-blood-hover); }

/* ============ § IV · 模型 ============ */
.ai-mode-row { margin-bottom: var(--space-6); }

.model-pool {
  border: var(--border-hair) solid var(--color-border-strong);
}
.pool-head {
  display: flex;
  align-items: baseline;
  gap: var(--space-4);
  padding: var(--space-3) var(--space-5);
  border-bottom: var(--border-hair) solid var(--color-border);
  background: var(--color-surface-1);
}
.pool-label {
  font-family: var(--font-mono);
  font-size: var(--text-xs);
  letter-spacing: var(--tracking-mono-md);
  color: var(--color-gold);
}
.pool-note {
  font-family: var(--font-sans);
  font-size: var(--text-sm);
  color: var(--color-text-muted);
}
.pool-chips {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2);
  padding: var(--space-4) var(--space-5);
}
.pool-chip {
  display: inline-flex;
  align-items: center;
  gap: var(--space-2);
  padding: var(--space-2) var(--space-4);
  border: var(--border-hair) solid var(--color-border-strong);
  background: var(--color-surface-2);
}
.pool-chip .chip-mark {
  color: var(--color-gold);
  font-family: var(--font-mono);
  font-size: var(--text-sm);
}
.pool-chip .chip-name {
  font-family: var(--font-mono);
  font-size: var(--text-sm);
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text);
}
.check-row {
  display: flex;
  align-items: center;
  gap: var(--space-4);
  cursor: pointer;
}
.check-row input[type="checkbox"] {
  width: 18px;
  height: 18px;
  border: var(--border-hair) solid var(--color-border-strong);
  background: var(--color-surface-2);
  accent-color: var(--color-gold);
}
.check-label {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-md);
  color: var(--color-text-2);
  line-height: var(--leading-relaxed);
}

.seat-model-table {
  border: var(--border-hair) solid var(--color-border-strong);
  margin-top: var(--space-6);
}
.smt-head, .smt-row {
  display: grid;
  grid-template-columns: 140px 1fr;
  padding: var(--space-3) var(--space-5);
  border-bottom: var(--border-hair) solid var(--color-border);
  font-family: var(--font-mono);
  font-size: var(--text-xs);
  letter-spacing: var(--tracking-mono-md);
}
.smt-head {
  color: var(--color-gold);
  border-bottom-color: var(--color-gold);
}
.smt-head > div { font-size: 10px; }
.smt-row:last-child { border-bottom: none; }
.smt-seat {
  color: var(--color-text);
  font-family: var(--font-mono);
  font-size: var(--text-md);
}
.model-select {
  width: 100%;
  padding: var(--space-2) var(--space-3);
  border: var(--border-hair) solid var(--color-border-strong);
  background: var(--color-surface-2);
  color: var(--color-text);
  font-family: var(--font-mono);
  font-size: var(--text-base);
  letter-spacing: var(--tracking-mono-sm);
}

/* ============ § V · 上帝:细带 ============ */
.god-band {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-8);
}
.input {
  padding: var(--space-3) var(--space-4);
  border: var(--border-hair) solid var(--color-border-strong);
  background: var(--color-surface-2);
  color: var(--color-text);
  font-family: var(--font-mono);
  font-size: var(--text-md);
  letter-spacing: var(--tracking-mono-sm);
  width: 280px;
}
.input:focus { border-color: var(--color-gold); outline: none; }

/* ============ 案卷概要侧栏 ============ */
.setup-side { min-width: 0; }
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
/* 案卷·纸纹底层 + 顶部一线玻璃高光,让面片"翘"起来 */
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

.cp-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  padding-bottom: var(--space-4);
  border-bottom: var(--border-hair) solid var(--color-border);
}
.cp-title {
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: var(--text-lg);
  color: var(--color-text);
}
.cp-latin {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-md);
  color: var(--color-gold);
}

/* 阵营占比条 */
.cp-compo { display: flex; flex-direction: column; gap: var(--space-3); }
.cp-label {
  display: flex;
  justify-content: space-between;
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-md);
  color: var(--color-text-muted);
}
.cp-count { letter-spacing: var(--tracking-mono-sm); }
.cp-count.is-ok  { color: var(--color-gold); }
.cp-count.is-err { color: var(--color-blood-hover); }
.cp-bar {
  display: flex;
  height: 8px;
  background: var(--color-surface-3);
  overflow: hidden;
}
.cp-bar .seg { transition: width var(--duration-normal) var(--ease-out); }
.seg-wolf { background: var(--color-blood); }
.seg-good { background: var(--color-text-muted); }
.seg-mid  { background: var(--color-gold-dim); }
.cp-legend {
  display: flex;
  gap: var(--space-4);
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-sm);
}
.cp-legend .lw { color: var(--color-blood-hover); }
.cp-legend .lg { color: var(--color-text-2); }
.cp-legend .lm { color: var(--color-gold); }
.cp-legend .le { color: var(--color-text-muted); margin-left: auto; }

/* 摘要行 */
.cp-rows { display: flex; flex-direction: column; }
.cp-row {
  display: grid;
  grid-template-columns: 56px 1fr;
  gap: var(--space-4);
  padding: var(--space-3) 0;
  border-top: var(--border-hair) solid var(--color-border);
}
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
  line-height: var(--leading-normal);
}
.cp-row dd.dd-gold { color: var(--color-gold); }

/* 状态与 CTA */
.cp-status {
  padding: var(--space-3) var(--space-4);
  background: var(--color-surface-1);
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  letter-spacing: var(--tracking-wide);
  color: var(--color-gold);
}
.cp-status::before {
  content: '✦';
  margin-right: var(--space-3);
  font-size: 0.8em;
}
.cp-status.is-err { color: var(--color-blood-hover); }

.btn {
  padding: var(--space-4) var(--space-8);
  font-family: var(--font-mono);
  font-weight: 500;
  font-size: var(--text-sm);
  letter-spacing: var(--tracking-mono-xl);
  transition: all var(--duration-fast) var(--ease-out);
}
.btn-primary {
  background: var(--color-gold);
  color: var(--color-bg);
  border: var(--border-hair) solid var(--color-gold);
}
.btn-primary:hover:not(:disabled) {
  background: var(--color-blood);
  border-color: var(--color-blood);
  color: var(--color-text);
}
.btn-primary:disabled {
  background: transparent;
  color: var(--color-text-muted);
  border-color: var(--color-border-strong);
  cursor: not-allowed;
}
.cp-cta { width: 100%; text-align: center; }

.submit-err {
  padding: var(--space-3) var(--space-4);
  border: var(--border-hair) solid var(--color-blood-hover);
  color: var(--color-blood-hover);
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
}

/* ============ 响应式:窄屏收单栏 ============ */
@media (max-width: 1160px) {
  .setup-layout { grid-template-columns: 1fr; }
  .case-panel { position: static; }
  .page-head { flex-direction: column; align-items: flex-start; gap: var(--space-6); }
  .page-lede { text-align: left; }
  .page-num { font-size: 120px; line-height: 0.8; margin-bottom: calc(var(--space-4) * -1); }
}
@media (max-width: 860px) {
  .role-grid-featured { grid-template-columns: repeat(2, 1fr); }
  .role-grid-commons  { grid-template-columns: repeat(3, 1fr); }
  .quick-row { grid-template-columns: 1fr; gap: var(--space-3); }
}
</style>
