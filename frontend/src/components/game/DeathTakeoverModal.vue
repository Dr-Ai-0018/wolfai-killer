<script setup>
// Phase C 死后接管弹层 · skeleton
// 契约见 docs/design-briefs/2026-07-10-in-game-takeover.md § 5.1 / § 5.2 / § 5.4
// 不含 API 调用 · GamePlay 拦截 confirm-takeover 事件后调 gameApi.takeover
import { ref, computed, watch } from 'vue'

const props = defineProps({
  visible: { type: Boolean, default: false },
  gameId: { type: String, required: true },
  myDeadSeat: { type: Number, default: null },
  players: { type: Array, default: () => [] },
  godModeEnabled: { type: Boolean, default: false },
})

const emit = defineEmits(['stay', 'confirm-takeover', 'cancel'])

const mode = ref('prompt')
const selectedSeat = ref(null)
const password = ref('')

const pad2 = n => String(n).padStart(2, '0')

const candidateSeats = computed(() =>
  (props.players || []).filter(p =>
    p.alive === true
    && p.controller === 'ai'
    && p.seat !== props.myDeadSeat
  )
)

const canConfirm = computed(() =>
  selectedSeat.value !== null
  && (!props.godModeEnabled || password.value.length > 0)
)

watch(() => props.visible, v => {
  if (v) {
    mode.value = 'prompt'
    selectedSeat.value = null
    password.value = ''
  }
})

function openPicker() { mode.value = 'picker' }
function backToPrompt() {
  mode.value = 'prompt'
  selectedSeat.value = null
  password.value = ''
}
function stay() { emit('stay') }
function confirm() {
  if (!canConfirm.value) return
  emit('confirm-takeover', {
    target_seat: selectedSeat.value,
    password: props.godModeEnabled ? password.value : '',
  })
}
</script>

<template>
  <transition name="dt-fade">
    <div v-if="visible" class="dt-veil" @click.self="mode === 'prompt' ? stay() : backToPrompt()">
      <div class="dt-modal">
        <template v-if="mode === 'prompt'">
          <header class="dt-head">
            <span class="dt-title">已 阵 亡</span>
            <span class="dt-latin">MORS TUA</span>
          </header>
          <p class="dt-note">你可以留在死者席观战 · 或接管一个仍在场的 AI · 继续对局。</p>
          <div class="dt-actions">
            <button class="dt-btn dt-btn-ghost" @click="stay">留在死者席</button>
            <button class="dt-btn dt-btn-primary" @click="openPicker">接管一个 AI</button>
          </div>
        </template>

        <template v-else>
          <header class="dt-head">
            <span class="dt-title">选 一 座 接 管</span>
            <span class="dt-latin">TAKEOVER</span>
          </header>

          <div v-if="!candidateSeats.length" class="dt-empty">
            当前没有可接管的 AI 座位。
          </div>
          <div v-else class="dt-picker">
            <button
              v-for="p in candidateSeats"
              :key="p.seat"
              class="dt-seat"
              :class="{ 'is-selected': selectedSeat === p.seat }"
              @click="selectedSeat = p.seat"
            >
              <span class="dt-seat-num">座 {{ pad2(p.seat) }}</span>
              <span class="dt-seat-meta">{{ p.model_name || p.personality_name || '—' }}</span>
            </button>
          </div>

          <div v-if="godModeEnabled" class="dt-pwd">
            <label>上帝密码</label>
            <input v-model="password" type="password" autocomplete="off" />
          </div>

          <div class="dt-actions">
            <button class="dt-btn dt-btn-ghost" @click="backToPrompt">返回</button>
            <button
              class="dt-btn dt-btn-primary"
              :disabled="!canConfirm"
              @click="confirm"
            >
              确认接管
            </button>
          </div>
        </template>
      </div>
    </div>
  </transition>
</template>

<style scoped>
.dt-veil {
  position: fixed; inset: 0;
  background: rgba(6, 4, 4, 0.78);
  display: grid; place-items: center;
  z-index: 100;
  backdrop-filter: blur(4px);
}
.dt-modal {
  min-width: 320px;
  max-width: 520px;
  padding: var(--space-6);
  background: var(--color-surface-1);
  border: 1px solid var(--color-border);
  box-shadow: 0 24px 60px rgba(0,0,0,0.5), inset 0 -1px 0 var(--color-gold);
  display: flex; flex-direction: column;
  gap: var(--space-4);
}

.dt-head {
  display: flex; align-items: baseline; justify-content: space-between;
  padding-bottom: var(--space-3);
  border-bottom: 1px solid var(--color-border);
}
.dt-title {
  font-family: var(--font-serif);
  font-size: var(--text-lg);
  color: var(--color-text-1);
  letter-spacing: 0.24em;
}
.dt-latin {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-md);
  color: var(--color-text-muted);
}

.dt-note {
  font-family: var(--font-sans);
  font-size: var(--text-sm);
  color: var(--color-text-2);
  line-height: var(--leading-relaxed);
  margin: 0;
}
.dt-empty {
  font-family: var(--font-sans);
  font-size: var(--text-sm);
  color: var(--color-text-muted);
  text-align: center;
  padding: var(--space-6) 0;
}

.dt-picker {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(120px, 1fr));
  gap: var(--space-2);
  max-height: 40vh;
  overflow-y: auto;
  padding: 2px;
}
.dt-seat {
  padding: var(--space-3);
  background: var(--color-surface-2);
  border: 1px solid var(--color-border);
  display: flex; flex-direction: column; gap: var(--space-1);
  cursor: pointer;
  transition: background 120ms ease, border-color 120ms ease;
  text-align: left;
}
.dt-seat:hover {
  background: var(--color-surface-3);
  border-color: var(--color-border-strong);
}
.dt-seat.is-selected {
  border-color: var(--color-gold);
  box-shadow: inset 0 -2px 0 var(--color-gold);
}
.dt-seat-num {
  font-family: var(--font-mono);
  font-size: var(--text-sm);
  color: var(--color-text-1);
  letter-spacing: var(--tracking-mono-sm);
}
.dt-seat-meta {
  font-family: var(--font-sans);
  font-size: 10px;
  color: var(--color-text-muted);
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.dt-pwd {
  display: flex; align-items: center; gap: var(--space-3);
  padding-top: var(--space-2);
}
.dt-pwd label {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-md);
  color: var(--color-text-muted);
}
.dt-pwd input {
  flex: 1;
  padding: var(--space-2) var(--space-3);
  background: var(--color-surface-2);
  border: 1px solid var(--color-border);
  color: var(--color-text-1);
  font-family: var(--font-mono);
  font-size: var(--text-sm);
  outline: none;
}
.dt-pwd input:focus { border-color: var(--color-gold); }

.dt-actions {
  display: flex; justify-content: flex-end; gap: var(--space-3);
  padding-top: var(--space-2);
  border-top: 1px solid var(--color-border);
  margin-top: var(--space-2);
}
.dt-btn {
  padding: var(--space-2) var(--space-4);
  font-family: var(--font-sans);
  font-size: var(--text-sm);
  cursor: pointer;
  border: 1px solid var(--color-border);
  background: transparent;
  color: var(--color-text-2);
  letter-spacing: 0.06em;
  transition: background 120ms ease, color 120ms ease, border-color 120ms ease;
}
.dt-btn:hover {
  background: var(--color-surface-2);
  color: var(--color-text-1);
  border-color: var(--color-border-strong);
}
.dt-btn-primary {
  background: var(--color-surface-2);
  color: var(--color-gold);
  border-color: var(--color-gold-dim);
}
.dt-btn-primary:hover {
  background: var(--color-surface-3);
  color: var(--color-gold);
  border-color: var(--color-gold);
}
.dt-btn-primary:disabled {
  opacity: 0.36;
  cursor: not-allowed;
  border-color: var(--color-border);
}

.dt-fade-enter-active, .dt-fade-leave-active { transition: opacity 200ms ease; }
.dt-fade-enter-from, .dt-fade-leave-to { opacity: 0; }
</style>
