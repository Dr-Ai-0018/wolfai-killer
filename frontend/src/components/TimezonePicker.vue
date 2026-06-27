<template>
  <div class="relative" v-click-outside="closeMenu">
    <button
      type="button"
      class="flex items-center gap-1 px-3 py-1.5 text-xs text-gray-300 hover:text-white rounded-lg border border-game-border bg-game-dark/40 transition-colors"
      @click="open = !open"
      :title="`当前时区：${effectiveLabel}`"
    >
      <span>🌐</span>
      <span class="hidden md:inline">{{ effectiveLabel }}</span>
      <span class="md:hidden">时区</span>
    </button>

    <div
      v-if="open"
      class="absolute right-0 mt-2 w-72 max-h-96 overflow-y-auto glass border border-game-border rounded-xl shadow-2xl z-50"
    >
      <div class="px-3 pt-3 pb-2 border-b border-game-border">
        <div class="text-xs text-gray-400 mb-1">显示时区</div>
        <div class="text-sm text-white">{{ effectiveLabel }}</div>
        <div class="text-xs text-gray-500 mt-0.5">
          浏览器侦测：{{ browserTz }}
        </div>
      </div>

      <div class="py-1">
        <button
          v-for="opt in commonOptions"
          :key="opt.value"
          type="button"
          class="w-full text-left px-3 py-2 text-sm hover:bg-game-accent/20 transition-colors flex items-center justify-between"
          :class="{ 'text-game-accent-light': isSelected(opt.value) }"
          @click="pick(opt.value)"
        >
          <span>{{ opt.label }}</span>
          <span v-if="isSelected(opt.value)" class="text-game-accent-light">✓</span>
        </button>
      </div>

      <div class="px-3 py-2 border-t border-game-border">
        <div class="text-xs text-gray-400 mb-1">自定义 IANA 时区</div>
        <div class="flex gap-2">
          <input
            v-model="customInput"
            placeholder="如 Asia/Taipei"
            class="flex-1 bg-game-dark border border-game-border rounded px-2 py-1 text-xs text-white focus:border-game-accent focus:outline-none"
            @keyup.enter="applyCustom"
          />
          <button
            type="button"
            class="px-3 py-1 bg-game-accent hover:bg-game-accent-light rounded text-xs text-white"
            @click="applyCustom"
          >
            应用
          </button>
        </div>
        <div v-if="customError" class="mt-1 text-xs text-red-400">{{ customError }}</div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import {
  BROWSER_TZ_SENTINEL,
  COMMON_TIMEZONES,
  getEffectiveTimezone,
  setUserTimezone,
  timezoneState,
} from '@/timezone'

const open = ref(false)
const customInput = ref('')
const customError = ref('')

const commonOptions = COMMON_TIMEZONES
const browserTz = computed(() => timezoneState.browser)

const effectiveLabel = computed(() => {
  if (timezoneState.selection === BROWSER_TZ_SENTINEL) {
    return `浏览器：${timezoneState.browser}`
  }
  const match = COMMON_TIMEZONES.find((o) => o.value === timezoneState.selection)
  return match ? match.label : timezoneState.selection
})

const closeMenu = () => {
  open.value = false
  customError.value = ''
}

const isSelected = (value) => timezoneState.selection === value

const pick = (value) => {
  setUserTimezone(value)
  closeMenu()
}

const applyCustom = () => {
  const tz = customInput.value.trim()
  if (!tz) {
    customError.value = '请输入时区名'
    return
  }
  try {
    // 不合法的时区会抛错。
    new Intl.DateTimeFormat('en-US', { timeZone: tz }).format(new Date())
  } catch (e) {
    customError.value = '无效的 IANA 时区'
    return
  }
  setUserTimezone(tz)
  customInput.value = ''
  customError.value = ''
  open.value = false
}

const vClickOutside = {
  mounted(el, binding) {
    el._onClickOutside = (event) => {
      if (!el.contains(event.target)) binding.value()
    }
    document.addEventListener('click', el._onClickOutside)
  },
  unmounted(el) {
    document.removeEventListener('click', el._onClickOutside)
  },
}
</script>
