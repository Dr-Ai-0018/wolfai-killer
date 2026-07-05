<script setup>
import { toastStore, pauseToast, resumeToast, remove } from '@/composables/useToast'
</script>

<template>
  <Teleport to="body">
    <div class="toast-stack" role="region" aria-live="polite" aria-label="通知">
      <TransitionGroup name="toast">
        <div
          v-for="item in toastStore.list"
          :key="item.id"
          class="toast"
          :class="`is-${item.type}`"
          role="status"
          @mouseenter="pauseToast(item.id)"
          @mouseleave="resumeToast(item.id)"
        >
          <span class="toast-icon" aria-hidden="true">
            <svg v-if="item.type === 'success'" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.8">
              <circle cx="10" cy="10" r="8"/>
              <path d="M6 10l3 3 5-6"/>
            </svg>
            <svg v-else-if="item.type === 'error'" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.8">
              <circle cx="10" cy="10" r="8"/>
              <path d="M10 6v5M10 14h.01"/>
            </svg>
            <svg v-else-if="item.type === 'warn'" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.8">
              <path d="M10 2 2 17h16L10 2Z"/>
              <path d="M10 8v4M10 15h.01"/>
            </svg>
            <svg v-else viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.8">
              <circle cx="10" cy="10" r="8"/>
              <path d="M10 6v.01M10 9v5"/>
            </svg>
          </span>

          <div class="toast-body">
            <div class="toast-msg">{{ item.message }}</div>
          </div>

          <button class="toast-x" type="button" @click="remove(item.id)" aria-label="关闭">
            <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6"><path d="M5 5l10 10M15 5L5 15"/></svg>
          </button>

          <div v-if="!item.persistent" class="toast-progress" aria-hidden="true">
            <span class="toast-progress-bar" :style="{ width: item.remaining + '%' }"></span>
          </div>
        </div>
      </TransitionGroup>
    </div>
  </Teleport>
</template>

<style scoped>
.toast-stack {
  position: fixed;
  top: 68px;
  right: var(--space-6);
  z-index: var(--z-toast, 1000);
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
  pointer-events: none;
  width: 100%;
  max-width: 380px;
}

.toast {
  position: relative;
  display: grid;
  grid-template-columns: 24px minmax(0, 1fr) 22px;
  align-items: start;
  gap: var(--space-3);
  padding: var(--space-4) var(--space-4) calc(var(--space-4) + 4px);
  background:
    linear-gradient(180deg, rgba(255, 255, 255, 0.02), transparent 40%),
    var(--color-surface-1);
  border-radius: 8px;
  box-shadow:
    inset 0 1px 0 rgba(255, 255, 255, 0.04),
    0 1px 0 rgba(0, 0, 0, 0.4),
    0 20px 40px -18px rgba(0, 0, 0, 0.75),
    0 8px 16px -8px rgba(0, 0, 0, 0.5);
  pointer-events: auto;
  overflow: hidden;
  color: var(--color-text);
}
.toast::before {
  content: '';
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  height: 1px;
  background: linear-gradient(90deg,
    transparent,
    rgba(201, 162, 74, 0.4) 20%,
    rgba(201, 162, 74, 0.4) 80%,
    transparent);
}

.toast-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  color: var(--color-text-muted);
  flex-shrink: 0;
}
.toast-icon svg { width: 20px; height: 20px; }
.toast.is-success .toast-icon,
.toast.is-success::before { color: var(--color-gold); }
.toast.is-error .toast-icon,
.toast.is-error::before { color: var(--color-blood-hover); }
.toast.is-warn .toast-icon,
.toast.is-warn::before { color: var(--color-gold-dim); }
.toast.is-info .toast-icon { color: var(--color-moonlight, var(--color-text-2)); }

.toast.is-success::before {
  background: linear-gradient(90deg,
    transparent, rgba(201, 162, 74, 0.5) 20%, rgba(201, 162, 74, 0.5) 80%, transparent);
}
.toast.is-error::before {
  background: linear-gradient(90deg,
    transparent, rgba(190, 51, 42, 0.55) 20%, rgba(190, 51, 42, 0.55) 80%, transparent);
}

.toast-body { min-width: 0; }
.toast-msg {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  color: var(--color-text);
  letter-spacing: var(--tracking-wide);
  line-height: var(--leading-relaxed);
  word-break: break-word;
}

.toast-x {
  width: 22px;
  height: 22px;
  padding: 0;
  background: transparent;
  border: none;
  color: var(--color-text-dim);
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border-radius: 4px;
  transition: color var(--duration-fast) var(--ease-out),
              background var(--duration-fast) var(--ease-out);
  flex-shrink: 0;
}
.toast-x svg { width: 12px; height: 12px; }
.toast-x:hover {
  color: var(--color-gold);
  background: rgba(255, 255, 255, 0.04);
}

.toast-progress {
  position: absolute;
  left: 0;
  right: 0;
  bottom: 0;
  height: 2px;
  background: rgba(0, 0, 0, 0.35);
  overflow: hidden;
}
.toast-progress-bar {
  display: block;
  height: 100%;
  background: linear-gradient(90deg,
    rgba(201, 162, 74, 0.9),
    rgba(201, 162, 74, 0.5));
  box-shadow: 0 0 8px rgba(201, 162, 74, 0.4);
  transition: width 100ms linear;
}
.toast.is-error .toast-progress-bar {
  background: linear-gradient(90deg,
    rgba(190, 51, 42, 0.9),
    rgba(190, 51, 42, 0.5));
  box-shadow: 0 0 8px rgba(190, 51, 42, 0.4);
}
.toast.is-warn .toast-progress-bar {
  background: linear-gradient(90deg,
    rgba(201, 162, 74, 0.75),
    rgba(201, 162, 74, 0.35));
}

/* ---- 出场 / 入场 transition ---- */
.toast-enter-active {
  animation: appSlideInRight 380ms cubic-bezier(0.22, 1, 0.36, 1);
}
.toast-leave-active {
  animation: appSlideOutRight 260ms cubic-bezier(0.4, 0, 0.6, 1);
  position: absolute;
  right: 0;
  left: 0;
}
.toast-move {
  transition: transform 320ms cubic-bezier(0.22, 1, 0.36, 1);
}

/* 窄屏 · 顶部铺满 */
@media (max-width: 640px) {
  .toast-stack {
    top: var(--space-3);
    right: var(--space-3);
    left: var(--space-3);
    max-width: none;
  }
}
</style>
