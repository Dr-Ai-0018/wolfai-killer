/**
 * useToast · 右上角滑入通知
 * -------
 * 全局共享一个响应式栈,任何组件 import 即可 push。
 * <AppToastStack /> 挂在 App.vue 里渲染栈本身。
 *
 * 用法:
 *   import { useToast } from '@/composables/useToast'
 *   const toast = useToast()
 *   toast.success('已保存')
 *   toast.error('调档失败', { duration: 6000 })
 *   toast.info('信息', { persistent: true })   // 手动关闭
 */
import { reactive } from 'vue'

const DEFAULT_DURATION = 4200

let idCounter = 0

export const toastStore = reactive({
  list: [],   // { id, type, message, duration, persistent, remaining, hovered }
})

function nowMs() {
  return performance.now()
}

function push(message, opts = {}) {
  const id = ++idCounter
  const item = {
    id,
    type: opts.type || 'info',            // success / error / info / warn
    message,
    duration: opts.duration ?? DEFAULT_DURATION,
    persistent: !!opts.persistent,
    remaining: 100,                       // 进度条百分比(100 → 0)
    hovered: false,
    _startAt: nowMs(),
    _elapsedBeforePause: 0,
    _raf: null,
  }
  toastStore.list.push(item)

  if (!item.persistent) startTick(item)
  return id
}

function startTick(item) {
  const loop = (now) => {
    if (item.hovered) {
      item._startAt = now                 // hover 期间冻结时钟
      item._raf = requestAnimationFrame(loop)
      return
    }
    const elapsed = item._elapsedBeforePause + (now - item._startAt)
    item.remaining = Math.max(0, 100 * (1 - elapsed / item.duration))
    if (elapsed >= item.duration) {
      remove(item.id)
      return
    }
    item._raf = requestAnimationFrame(loop)
  }
  item._raf = requestAnimationFrame(loop)
}

export function pauseToast(id) {
  const item = toastStore.list.find(x => x.id === id)
  if (!item || item.persistent) return
  if (item.hovered) return
  item.hovered = true
  item._elapsedBeforePause += nowMs() - item._startAt
}

export function resumeToast(id) {
  const item = toastStore.list.find(x => x.id === id)
  if (!item || item.persistent) return
  if (!item.hovered) return
  item.hovered = false
  item._startAt = nowMs()
}

export function remove(id) {
  const i = toastStore.list.findIndex(x => x.id === id)
  if (i < 0) return
  const item = toastStore.list[i]
  if (item._raf) cancelAnimationFrame(item._raf)
  toastStore.list.splice(i, 1)
}

export function clearToasts() {
  toastStore.list.forEach(item => item._raf && cancelAnimationFrame(item._raf))
  toastStore.list.length = 0
}

export function useToast() {
  return {
    success: (msg, opts) => push(msg, { ...opts, type: 'success' }),
    error:   (msg, opts) => push(msg, { ...opts, type: 'error' }),
    info:    (msg, opts) => push(msg, { ...opts, type: 'info' }),
    warn:    (msg, opts) => push(msg, { ...opts, type: 'warn' }),
    show:    (msg, opts) => push(msg, opts),
    remove,
    clear: clearToasts,
  }
}
