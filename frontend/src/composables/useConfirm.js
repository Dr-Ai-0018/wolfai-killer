/**
 * useConfirm · 居中模糊背景确认弹窗
 * -------
 * 替代 window.confirm。返回 Promise<boolean>。
 *
 * 用法:
 *   import { useConfirm } from '@/composables/useConfirm'
 *   const confirm = useConfirm()
 *   const ok = await confirm({
 *     title: '删除备渠道?',
 *     body: '此操作不可撤销。',
 *     confirmText: '删除',
 *     cancelText: '取消',
 *     variant: 'danger',   // 'danger' | 'primary' | 'info'
 *   })
 */
import { reactive } from 'vue'

let idCounter = 0

export const confirmStore = reactive({
  queue: [],   // { id, title, body, confirmText, cancelText, variant, resolve }
})

export function useConfirm() {
  return function confirm(opts) {
    return new Promise((resolve) => {
      const id = ++idCounter
      confirmStore.queue.push({
        id,
        title: opts.title || '确认?',
        body: opts.body || '',
        confirmText: opts.confirmText || '确认',
        cancelText: opts.cancelText || '取消',
        variant: opts.variant || 'primary',   // 'danger' | 'primary' | 'info'
        resolve,
      })
    })
  }
}

/** 由组件调用:关闭 top confirm 并 resolve */
export function resolveTop(value) {
  const top = confirmStore.queue[0]
  if (!top) return
  top.resolve(value)
  confirmStore.queue.shift()
}
