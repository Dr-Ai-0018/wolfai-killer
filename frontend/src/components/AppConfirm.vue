<script setup>
import { computed, onMounted, onBeforeUnmount, watch, nextTick, ref } from 'vue'
import { confirmStore, resolveTop } from '@/composables/useConfirm'

const top = computed(() => confirmStore.queue[0] || null)
const modal = ref(null)
const cancelBtn = ref(null)
const confirmBtn = ref(null)
let opener = null
let appWasInert = false
let bodyOverflow = ''

function onCancel() { resolveTop(false) }
function onConfirm() { resolveTop(true) }

function onKeydown(e) {
  if (!top.value) return
  if (e.key === 'Escape') {
    e.preventDefault()
    e.stopPropagation()
    onCancel()
  } else if (e.key === 'Tab') {
    const focusable = [...(modal.value?.querySelectorAll('button:not([disabled])') || [])]
    if (!focusable.length) return
    const first = focusable[0]
    const last = focusable[focusable.length - 1]
    if (e.shiftKey && (document.activeElement === first || !modal.value?.contains(document.activeElement))) {
      e.preventDefault()
      last.focus()
    } else if (!e.shiftKey && (document.activeElement === last || !modal.value?.contains(document.activeElement))) {
      e.preventDefault()
      first.focus()
    }
  }
}

watch(top, async (v, previous) => {
  if (v) {
    if (!previous) {
      opener = document.activeElement
      const app = document.getElementById('app')
      appWasInert = !!app?.inert
      bodyOverflow = document.body.style.overflow
    }
    await nextTick()
    document.getElementById('app')?.setAttribute('inert', '')
    cancelBtn.value?.focus?.()
    document.body.style.overflow = 'hidden'
  } else {
    const app = document.getElementById('app')
    if (app && !appWasInert) app.removeAttribute('inert')
    document.body.style.overflow = bodyOverflow
    opener?.focus?.()
    opener = null
  }
})

onMounted(() => window.addEventListener('keydown', onKeydown, true))
onBeforeUnmount(() => {
  window.removeEventListener('keydown', onKeydown, true)
  const app = document.getElementById('app')
  if (app && !appWasInert) app.removeAttribute('inert')
  document.body.style.overflow = bodyOverflow
})
</script>

<template>
  <Teleport to="body">
    <Transition name="modal">
      <div v-if="top" class="modal-mask" @click.self="onCancel" role="dialog" aria-modal="true" :aria-labelledby="`confirm-title-${top.id}`" :aria-describedby="top.body ? `confirm-body-${top.id}` : undefined">
        <div ref="modal" class="modal" :class="`is-${top.variant}`">
          <div class="modal-glyph" aria-hidden="true">
            <svg v-if="top.variant === 'danger'" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6">
              <path d="M12 3 3 20h18L12 3Z"/>
              <path d="M12 10v5M12 17.5h.01"/>
            </svg>
            <svg v-else-if="top.variant === 'info'" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6">
              <circle cx="12" cy="12" r="9"/>
              <path d="M12 8v.01M12 11v5"/>
            </svg>
            <svg v-else viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6">
              <circle cx="12" cy="12" r="9"/>
              <path d="M8 12l3 3 5-6"/>
            </svg>
          </div>

          <div class="modal-body">
            <h3 :id="`confirm-title-${top.id}`" class="modal-title">{{ top.title }}</h3>
            <p v-if="top.body" :id="`confirm-body-${top.id}`" class="modal-text">{{ top.body }}</p>
          </div>

          <div class="modal-actions">
            <button ref="cancelBtn" type="button" class="mb mb-ghost" @click="onCancel">{{ top.cancelText }}</button>
            <button
              ref="confirmBtn"
              type="button"
              class="mb"
              :class="top.variant === 'danger' ? 'mb-danger' : 'mb-primary'"
              @click="onConfirm">
              {{ top.confirmText }}
            </button>
          </div>
        </div>
      </div>
    </Transition>
  </Teleport>
</template>

<style scoped>
.modal-mask {
  position: fixed;
  inset: 0;
  z-index: 1200;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: var(--space-6);
  background: rgba(6, 4, 4, 0.55);
  backdrop-filter: blur(10px) saturate(1.1);
  -webkit-backdrop-filter: blur(10px) saturate(1.1);
}

.modal {
  position: relative;
  width: 100%;
  max-width: 440px;
  padding: var(--space-8) var(--space-8) var(--space-6);
  background:
    radial-gradient(ellipse at 50% 0%, rgba(201, 162, 74, 0.06), transparent 60%),
    linear-gradient(180deg, rgba(255, 255, 255, 0.02) 0%, transparent 20%),
    var(--color-surface-1);
  border-radius: 10px;
  box-shadow:
    inset 0 1px 0 rgba(255, 255, 255, 0.05),
    0 30px 80px -20px rgba(0, 0, 0, 0.9),
    0 12px 32px -12px rgba(0, 0, 0, 0.6),
    0 0 0 1px rgba(255, 255, 255, 0.03);
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: var(--space-5);
  text-align: center;
}
.modal::before {
  content: '';
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  height: 1px;
  background: linear-gradient(90deg,
    transparent,
    rgba(201, 162, 74, 0.45) 20%,
    rgba(201, 162, 74, 0.45) 80%,
    transparent);
}
.modal.is-danger::before {
  background: linear-gradient(90deg,
    transparent,
    rgba(190, 51, 42, 0.55) 20%,
    rgba(190, 51, 42, 0.55) 80%,
    transparent);
}

.modal-glyph {
  width: 56px;
  height: 56px;
  border-radius: 50%;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  background: radial-gradient(circle, rgba(201, 162, 74, 0.18), rgba(201, 162, 74, 0.03) 60%, transparent);
  color: var(--color-gold);
  box-shadow:
    inset 0 1px 0 rgba(255, 255, 255, 0.06),
    inset 0 0 0 1px rgba(201, 162, 74, 0.2);
}
.modal-glyph svg {
  width: 26px;
  height: 26px;
  filter: drop-shadow(0 0 10px rgba(201, 162, 74, 0.4));
}
.modal.is-danger .modal-glyph {
  background: radial-gradient(circle, rgba(190, 51, 42, 0.22), rgba(190, 51, 42, 0.04) 60%, transparent);
  color: var(--color-blood-hover);
  box-shadow:
    inset 0 1px 0 rgba(255, 255, 255, 0.06),
    inset 0 0 0 1px rgba(190, 51, 42, 0.35);
}
.modal.is-danger .modal-glyph svg {
  filter: drop-shadow(0 0 10px rgba(190, 51, 42, 0.45));
}

.modal-body {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
  align-items: center;
}
.modal-title {
  margin: 0;
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: var(--text-lg);
  color: var(--color-text);
  letter-spacing: var(--tracking-widest);
  line-height: 1.3;
}
.modal-text {
  margin: 0;
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  color: var(--color-text-muted);
  letter-spacing: var(--tracking-wide);
  line-height: var(--leading-relaxed);
  max-width: 320px;
}

.modal-actions {
  display: flex;
  gap: var(--space-3);
  width: 100%;
  justify-content: center;
  margin-top: var(--space-2);
}

.mb {
  min-width: 96px;
  padding: 10px var(--space-6);
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  letter-spacing: var(--tracking-widest);
  border: 1px solid transparent;
  border-radius: 5px;
  cursor: pointer;
  transition: transform var(--duration-fast) var(--ease-out),
              box-shadow var(--duration-fast) var(--ease-out),
              background var(--duration-fast) var(--ease-out),
              border-color var(--duration-fast) var(--ease-out),
              color var(--duration-fast) var(--ease-out);
}
.mb:active { transform: translateY(0); }

.mb-ghost {
  background: transparent;
  color: var(--color-text-2);
  border-color: var(--color-border);
}
.mb-ghost:hover {
  color: var(--color-text);
  border-color: var(--color-border-strong);
  background: rgba(255, 255, 255, 0.02);
  transform: translateY(-1px);
}

.mb-primary {
  background: linear-gradient(180deg,
    color-mix(in srgb, var(--color-gold) 100%, white 10%),
    var(--color-gold));
  color: var(--color-bg);
  border-color: color-mix(in srgb, var(--color-gold) 100%, black 15%);
  box-shadow:
    inset 0 1px 0 rgba(255, 255, 255, 0.2),
    0 4px 12px -4px rgba(201, 162, 74, 0.4);
}
.mb-primary:hover {
  transform: translateY(-1px);
  box-shadow:
    inset 0 1px 0 rgba(255, 255, 255, 0.25),
    0 8px 18px -6px rgba(201, 162, 74, 0.55);
}

.mb-danger {
  background: linear-gradient(180deg,
    color-mix(in srgb, var(--color-blood-hover) 100%, white 8%),
    var(--color-blood));
  color: var(--color-text);
  border-color: color-mix(in srgb, var(--color-blood) 100%, black 18%);
  box-shadow:
    inset 0 1px 0 rgba(255, 255, 255, 0.12),
    0 4px 12px -4px rgba(139, 30, 26, 0.5);
}
.mb-danger:hover {
  transform: translateY(-1px);
  box-shadow:
    inset 0 1px 0 rgba(255, 255, 255, 0.16),
    0 8px 18px -6px rgba(139, 30, 26, 0.7);
}

/* ---- transitions ---- */
.modal-enter-active,
.modal-leave-active { transition: opacity 260ms cubic-bezier(0.22, 1, 0.36, 1); }
.modal-enter-from,
.modal-leave-to { opacity: 0; }

.modal-enter-active .modal { animation: appScaleIn 320ms cubic-bezier(0.22, 1, 0.36, 1); }
.modal-leave-active .modal { animation: appScaleOut 220ms cubic-bezier(0.4, 0, 0.6, 1); }

@media (max-width: 640px) {
  .modal { padding: var(--space-6) var(--space-5) var(--space-5); }
  .modal-actions { flex-direction: column-reverse; width: 100%; }
  .mb { width: 100%; }
}
</style>
