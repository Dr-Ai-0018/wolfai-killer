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

    <!-- ============ 页头 ============ -->
    <header class="page-head">
      <div class="chapter-marker">CHAPTER · II · SET THE BOARD</div>
      <h1 class="page-title">开始对局</h1>
      <p class="page-lede">
        配座位、择身份、点智者、择真人 —— 一场审判由此立案,月出为准。
      </p>
    </header>

    <div v-if="loading" class="notice">正在从卷宗调取角色与模型清单 …</div>
    <div v-else-if="loadError" class="notice notice-err">加载失败:{{ loadError }}</div>

    <template v-else>
      <!-- ============ § I · 座上几人 ============ -->
      <section class="section">
        <div class="section-head">
          <span class="section-num">§ I</span>
          <h2 class="section-title">座上几人</h2>
          <span class="section-rule"></span>
        </div>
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
      </section>

      <!-- ============ § II · 何为板 ============ -->
      <section class="section">
        <div class="section-head">
          <span class="section-num">§ II</span>
          <h2 class="section-title">何为板</h2>
          <span class="section-rule"></span>
          <div class="tally">
            <span>已配 {{ configured }}/{{ config.totalPlayers }}</span>
            <span class="sep">·</span>
            <span class="tally-wolf">WOLF {{ wolvesCount }}</span>
            <span class="sep">/</span>
            <span>GOOD {{ goodsCount }}</span>
            <span class="sep">/</span>
            <span class="tally-mid">MID {{ midCount }}</span>
          </div>
        </div>

        <!-- 预设 chips -->
        <div v-if="presets.length" class="preset-row">
          <span class="preset-label">预设卷宗</span>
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

      <!-- ============ § III · 何座为你 ============ -->
      <section class="section">
        <div class="section-head">
          <span class="section-num">§ III</span>
          <h2 class="section-title">何座为你</h2>
          <span class="section-rule"></span>
          <div class="tally">
            真人 {{ config.humanSeats.length }} · AI {{ config.totalPlayers - config.humanSeats.length }}
          </div>
        </div>
        <p class="hint">勾选真人玩家的座位,其余由智能玩家占据。不勾则为纯 AI 对局(观战模式)。</p>
        <div class="seat-grid">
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

        <!-- 模型池视觉:随机模式下作为参考池,指定模式下作为可选项来源 -->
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

      <!-- ============ § V · 上帝之眼 ============ -->
      <section class="section">
        <div class="section-head">
          <span class="section-num">§ V</span>
          <h2 class="section-title">上帝之眼</h2>
          <span class="section-rule"></span>
          <div class="tally">OPTIONAL · 可选</div>
        </div>
        <div class="god-body">
          <div class="god-copy">
            <p class="god-lede">
              上帝视角持钥者可 <em class="hi">透视全局</em>:所有玩家真实身份、每一次夜间决策、
              私密投票倾向 —— 全部对上帝可见。
            </p>
            <p class="god-note">
              未开启则任何人都无法窥视卷宗内页,仅参与者按身份规则获知信息。密钥为纯本地校验,不进 URL,不进日志。
            </p>
          </div>
          <div class="god-form">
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
        </div>
      </section>

      <!-- ============ 提交 ============ -->
      <section class="section section-submit">
        <div class="submit-band">
          <div class="submit-summary">
            <span class="ss-key">CASE READY?</span>
            <span class="ss-val" v-if="!validationMsg">立案就绪 · 可开局</span>
            <span class="ss-val ss-err" v-else>{{ validationMsg }}</span>
          </div>
          <div class="submit-actions">
            <button
              type="button"
              class="btn btn-primary"
              :disabled="!canSubmit"
              @click="submit"
            >{{ submitting ? '立案中 …' : '立 案 开 局 →' }}</button>
          </div>
        </div>
        <div v-if="submitError" class="submit-err">{{ submitError }}</div>
      </section>

    </template>

  </div>
</template>

<style scoped>
.setup {
  max-width: var(--page-max);
  margin: 0 auto;
  padding: var(--space-14) var(--page-pad-x) var(--space-25);
}

/* ============ 页头 ============ */
.page-head {
  padding: var(--space-8) 0 var(--space-16);
  border-bottom: var(--border-hair) solid var(--color-border);
  margin-bottom: var(--space-16);
}
.chapter-marker {
  font-family: var(--font-mono);
  font-size: var(--text-sm);
  letter-spacing: var(--tracking-mono-xl);
  color: var(--color-gold);
  margin-bottom: var(--space-6);
}
.page-title {
  font-family: var(--font-serif);
  font-weight: 500;
  font-size: var(--text-5xl);
  letter-spacing: var(--tracking-wide);
  color: var(--color-text);
  margin-bottom: var(--space-6);
}
.page-lede {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-lg);
  color: var(--color-text-2);
  line-height: var(--leading-relaxed);
  max-width: 640px;
}

.notice {
  padding: var(--space-8);
  color: var(--color-text-2);
  font-family: var(--font-serif-cjk);
  text-align: center;
  border: var(--border-hair) dashed var(--color-border-strong);
}
.notice-err { color: var(--color-blood-hover); }

/* ============ Section 通用 ============ */
.section {
  padding: var(--space-10) 0 var(--space-12);
  border-bottom: var(--border-hair) solid var(--color-border);
}
.section-head {
  display: flex;
  align-items: baseline;
  gap: var(--space-6);
  margin-bottom: var(--space-10);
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
.tally {
  font-family: var(--font-mono);
  font-size: var(--text-xs);
  letter-spacing: var(--tracking-mono-md);
  color: var(--color-text-muted);
  display: flex;
  gap: var(--space-2);
}
.tally .sep { color: var(--color-gold); }
.tally-wolf { color: var(--color-blood-hover); }
.tally-mid  { color: var(--color-gold); }

.hint {
  font-family: var(--font-sans);
  font-size: var(--text-base);
  color: var(--color-text-muted);
  margin-bottom: var(--space-6);
  line-height: var(--leading-relaxed);
}

/* ============ § I · 人数 ============ */
.player-count { display: flex; flex-wrap: wrap; gap: var(--space-2); }
.pc-btn {
  min-width: 60px;
  padding: var(--space-4) var(--space-5);
  background: var(--color-surface-2);
  border-bottom: 2px solid transparent;
  color: var(--color-text-2);
  font-family: var(--font-serif-latin);
  font-size: var(--text-xl);
  font-weight: 500;
  transition: all var(--duration-fast) var(--ease-out);
}
.pc-btn:hover { background: var(--color-surface-1); color: var(--color-text); }
.pc-btn.is-active {
  background: var(--color-surface-1);
  border-bottom-color: var(--color-gold);
  color: var(--color-gold);
}

/* ============ § II · 板 ============ */
.preset-row {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-3);
  align-items: center;
  margin-bottom: var(--space-10);
}
.preset-label {
  font-family: var(--font-mono);
  font-size: var(--text-xs);
  letter-spacing: var(--tracking-mono-md);
  color: var(--color-text-muted);
  margin-right: var(--space-2);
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

/* ---- § II 布局:主角行 5 大卡 + 群像 7 列小卡,gap 面分离 ---- */
.role-row-label {
  display: flex;
  align-items: center;
  gap: var(--space-5);
  margin: var(--space-8) 0 var(--space-4);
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
.role-card.featured { padding: var(--space-5) var(--space-6); min-height: 140px; }
.role-card.compact  { padding: var(--space-4) var(--space-4); }
.role-card.is-picked {
  background: var(--color-surface-1);
  border-bottom-color: var(--color-gold-dim);
}
.role-card.is-wolf.is-picked { border-bottom-color: var(--color-blood-hover); }

.rc-head {
  display: flex;
  align-items: center;
  gap: var(--space-4);
}
.rc-glyph {
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: 46px;
  line-height: 1;
  color: var(--color-text);
}
.role-card.is-wolf .rc-glyph { color: var(--color-blood-hover); text-shadow: 0 0 22px rgba(165,50,42,0.3); }
.role-card.is-mid .rc-glyph  { color: var(--color-gold); text-shadow: 0 0 22px rgba(201,162,74,0.25); }
.rc-title { display: flex; flex-direction: column; gap: 2px; }
.rc-name {
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: var(--text-md);
  color: var(--color-text);
  letter-spacing: var(--tracking-wide);
}
.rc-camp {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-md);
  color: var(--color-text-muted);
}
.role-card.is-wolf .rc-camp { color: var(--color-blood-hover); }
.role-card.is-mid  .rc-camp { color: var(--color-gold); }

/* 群像小卡:单行头 */
.rc-compact-head {
  display: flex;
  align-items: center;
  gap: var(--space-3);
}
.rc-glyph-sm {
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: 26px;
  line-height: 1;
  color: var(--color-text);
}
.rc-name-sm {
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: var(--text-base);
  color: var(--color-text-2);
  letter-spacing: var(--tracking-wide);
}
.role-card.compact.is-picked .rc-name-sm { color: var(--color-text); }

.rc-controls {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-3);
  padding-top: var(--space-3);
  border-top: var(--border-hair) solid var(--color-border);
}
.stepper {
  width: 26px;
  height: 26px;
  border: var(--border-hair) solid var(--color-border-strong);
  color: var(--color-text-2);
  font-family: var(--font-mono);
  font-size: var(--text-lg);
  line-height: 1;
  transition: all var(--duration-fast) var(--ease-out);
}
.stepper:hover:not(:disabled) { border-color: var(--color-gold); color: var(--color-gold); }
.stepper:disabled { opacity: 0.3; cursor: not-allowed; }
.stepper-count {
  min-width: 24px;
  text-align: center;
  font-family: var(--font-mono);
  color: var(--color-text);
  font-size: var(--text-md);
}

/* ============ § III · 座位 ============ */
.seat-grid {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-3);
}
.seat-btn {
  flex: 0 0 auto;
  width: 128px;
  padding: var(--space-5) 0 var(--space-4);
  background: var(--color-surface-2);
  border-bottom: 2px solid transparent;
  color: var(--color-text-2);
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: var(--space-2);
  transition: all var(--duration-fast) var(--ease-out);
}
.seat-btn:hover { background: var(--color-surface-1); }
.seat-btn.is-human {
  background: var(--color-surface-1);
  border-bottom-color: var(--color-blood-hover);
  color: var(--color-text);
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

/* ============ § IV · AI 模型 ============ */
.ai-mode-row { margin-bottom: var(--space-6); }

.model-pool {
  border: var(--border-hair) solid var(--color-border-strong);
  margin-bottom: var(--space-8);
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
.smt-head > div:first-child, .smt-head > div:nth-child(2) {
  font-size: 10px;
}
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

/* ============ § V · 上帝 ============ */
.god-body {
  display: grid;
  grid-template-columns: 1.4fr 1fr;
  gap: var(--space-10);
  align-items: start;
}
.god-copy { display: flex; flex-direction: column; gap: var(--space-4); }
.god-lede {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-md);
  line-height: var(--leading-loose);
  color: var(--color-text-2);
}
.god-lede .hi {
  font-style: normal;
  color: var(--color-gold);
  border-bottom: 1px solid var(--color-gold);
  padding-bottom: 1px;
}
.god-note {
  font-family: var(--font-sans);
  font-size: var(--text-sm);
  line-height: var(--leading-loose);
  color: var(--color-text-muted);
}
.god-form {
  display: flex;
  flex-direction: column;
  gap: var(--space-4);
  padding: var(--space-6);
  border: var(--border-hair) solid var(--color-border-strong);
  background: var(--color-surface-1);
}
.input {
  padding: var(--space-3) var(--space-4);
  border: var(--border-hair) solid var(--color-border-strong);
  background: var(--color-surface-2);
  color: var(--color-text);
  font-family: var(--font-mono);
  font-size: var(--text-md);
  letter-spacing: var(--tracking-mono-sm);
  max-width: 360px;
}
.input:focus { border-color: var(--color-gold); outline: none; }

/* ============ 提交 ============ */
.section-submit { border-bottom: none; padding-top: var(--space-16); }
.submit-band {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: var(--space-8) var(--space-10);
  border-top: var(--border-hair) solid var(--color-gold);
  border-bottom: var(--border-hair) solid var(--color-gold);
}
.submit-summary {
  display: flex;
  gap: var(--space-4);
  align-items: baseline;
}
.ss-key {
  font-family: var(--font-mono);
  font-size: var(--text-xs);
  letter-spacing: var(--tracking-mono-lg);
  color: var(--color-gold);
}
.ss-val {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-lg);
  color: var(--color-text);
  letter-spacing: var(--tracking-wide);
}
.ss-err { color: var(--color-blood-hover); }
.submit-err {
  margin-top: var(--space-4);
  padding: var(--space-3) var(--space-5);
  border: var(--border-hair) solid var(--color-blood-hover);
  color: var(--color-blood-hover);
  font-family: var(--font-serif-cjk);
  font-size: var(--text-base);
}
.btn {
  padding: var(--space-4) var(--space-10);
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
</style>
