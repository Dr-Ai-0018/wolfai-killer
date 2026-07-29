<script setup>
import { computed } from 'vue'
import { phaseLabel, roleLabel, sortPhases } from './tacticsLabels'

const props = defineProps({
  matrix: { type: Object, default: () => ({}) },
  selectedId: { type: String, default: '' },
})

const emit = defineEmits(['select'])

const phases = computed(() => sortPhases(Object.keys(props.matrix || {})))

const roles = computed(() => {
  const set = new Set()
  for (const phase of phases.value) {
    const row = props.matrix?.[phase] || {}
    Object.keys(row).forEach((r) => set.add(r || '*'))
  }
  return [...set].sort((a, b) => {
    if (a === '*' || a === '') return -1
    if (b === '*' || b === '') return 1
    return roleLabel(a).localeCompare(roleLabel(b), 'zh')
  })
})

function cellTemplates(phase, role) {
  const row = props.matrix?.[phase] || {}
  const key = role === '*' ? (row['*'] ? '*' : '') : role
  const list = row[key] || row[role] || []
  return Array.isArray(list) ? list : []
}

function cellCount(phase, role) {
  return cellTemplates(phase, role).length
}

function cellActiveCount(phase, role) {
  return cellTemplates(phase, role).filter((t) => t.active !== false).length
}
</script>

<template>
  <div class="mx-wrap" v-if="phases.length && roles.length">
    <table class="mx">
      <thead>
        <tr>
          <th class="mx-corner">相位 \\ 角色</th>
          <th v-for="role in roles" :key="`h-${role}`" class="mx-col">
            <span class="mx-col-main">{{ roleLabel(role) }}</span>
            <span class="mx-col-sub">{{ role === '*' || !role ? '*' : role }}</span>
          </th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="phase in phases" :key="phase">
          <th class="mx-row">
            <span class="mx-row-main">{{ phaseLabel(phase) }}</span>
            <span class="mx-row-sub">{{ phase }}</span>
          </th>
          <td
            v-for="role in roles"
            :key="`${phase}-${role}`"
            class="mx-cell"
            :class="{
              'is-empty': cellCount(phase, role) === 0,
              'is-soft': cellCount(phase, role) > 0 && cellActiveCount(phase, role) === 0,
            }"
          >
            <template v-if="cellCount(phase, role) === 0">
              <span class="mx-empty">—</span>
            </template>
            <template v-else>
              <button
                v-for="tpl in cellTemplates(phase, role)"
                :key="tpl.id"
                type="button"
                class="mx-chip"
                :class="{
                  'is-on': tpl.active !== false,
                  'is-off': tpl.active === false,
                  'is-selected': selectedId === tpl.id,
                }"
                :title="tpl.id"
                @click="emit('select', tpl.id)"
              >
                <span class="mx-chip-id">{{ tpl.id.split('.').slice(-1)[0] }}</span>
                <span class="mx-chip-dot" aria-hidden="true" />
              </button>
            </template>
          </td>
        </tr>
      </tbody>
    </table>
  </div>
  <div v-else class="mx-empty-block">矩阵尚无数据</div>
</template>

<style scoped>
.mx-wrap {
  overflow: auto;
  max-width: 100%;
  border-radius: 0 0 8px 8px;
}
.mx {
  width: 100%;
  border-collapse: separate;
  border-spacing: 0;
  min-width: 640px;
  font-size: var(--text-xs);
}
.mx th, .mx td {
  border-bottom: 1px solid rgba(255, 255, 255, 0.04);
  border-right: 1px solid rgba(255, 255, 255, 0.03);
  vertical-align: top;
}
.mx-corner, .mx-col, .mx-row {
  background: rgba(0, 0, 0, 0.22);
  text-align: left;
  padding: 10px 12px;
  font-family: var(--font-mono);
  font-weight: 400;
  color: var(--color-text-muted);
  position: sticky;
  z-index: 1;
}
.mx-corner {
  left: 0;
  top: 0;
  z-index: 3;
  min-width: 96px;
}
.mx-col {
  top: 0;
  z-index: 2;
  min-width: 88px;
}
.mx-row {
  left: 0;
  z-index: 2;
  min-width: 96px;
}
.mx-col-main, .mx-row-main {
  display: block;
  font-family: var(--font-serif-cjk);
  color: var(--color-text-2);
  letter-spacing: var(--tracking-wide);
  margin-bottom: 2px;
}
.mx-col-sub, .mx-row-sub {
  display: block;
  font-size: 9px;
  opacity: 0.75;
}
.mx-cell {
  padding: 8px;
  background: var(--color-surface-1);
  min-width: 96px;
}
.mx-cell.is-empty { background: rgba(0, 0, 0, 0.12); }
.mx-cell.is-soft { background: rgba(139, 30, 26, 0.06); }
.mx-empty {
  color: var(--color-border-strong);
  font-family: var(--font-mono);
}
.mx-chip {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  margin: 2px;
  padding: 4px 8px;
  border-radius: 4px;
  border: 1px solid var(--color-border);
  background: linear-gradient(180deg, rgba(255, 255, 255, 0.03), transparent);
  color: var(--color-text-2);
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-sm);
  cursor: pointer;
  transition: border-color 120ms ease, color 120ms ease, background 120ms ease;
}
.mx-chip.is-on .mx-chip-dot {
  background: var(--color-gold);
  box-shadow: 0 0 6px rgba(201, 162, 74, 0.55);
}
.mx-chip.is-off {
  opacity: 0.55;
  text-decoration: line-through;
}
.mx-chip.is-off .mx-chip-dot { background: var(--color-text-muted); }
.mx-chip.is-selected,
.mx-chip:hover {
  border-color: var(--color-gold-dim);
  color: var(--color-gold);
  background: linear-gradient(180deg, rgba(201, 162, 74, 0.1), rgba(201, 162, 74, 0.02));
}
.mx-chip-dot {
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: var(--color-text-muted);
  flex-shrink: 0;
}
.mx-empty-block {
  padding: var(--space-8);
  text-align: center;
  color: var(--color-text-muted);
  font-family: var(--font-serif-cjk);
}
</style>
