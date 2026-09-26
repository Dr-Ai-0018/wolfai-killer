<script setup>
import { ref, reactive, computed, onMounted, inject, nextTick } from 'vue'
import { adminApi } from '@/api'
import { getErrorMessage, isUnauthorizedError } from '@/adminRequests'
import { useConfirm } from '@/composables/useConfirm'
import { rolePortraitUrl, refreshManifest } from '@/utils/rolePortraits'

const bus = inject('adminBus', null)
const toast = (msg, type = 'info') => bus?.showToast?.(msg, type)
const confirm = useConfirm()

/* ============ 常量 ============ */
const CAMPS = ['狼人阵营', '好人阵营', '第三方阵营']
const CAMP_META = {
  '狼人阵营': { short: '狼阵', accent: 'wolf', hint: '与狼刀相关的核心阵营' },
  '好人阵营': { short: '民阵', accent: 'good', hint: '神职与村民 · 找出全部狼人即胜' },
  '第三方阵营': { short: '中立', accent: 'mid', hint: '独立胜利条件 · 不属于狼民' },
}
const NIGHT_ACTIONS = [
  { code: 'none',       label: '无夜行动' },
  { code: 'target_one', label: '选一目标' },
  { code: 'target_two', label: '选两目标' },
  { code: 'inspect',    label: '查验' },
  { code: 'protect',    label: '守护' },
  { code: 'shoot',      label: '开枪' },
  { code: 'mark',       label: '标记' },
]
function nightActionLabel(code) {
  return NIGHT_ACTIONS.find(a => a.code === code)?.label || code || '—'
}

/* ============ 载入 ============ */
const loading = ref(true)
const loadErr = ref(null)
const roles = ref([])

async function loadRoles() {
  loading.value = true
  loadErr.value = null
  try {
    const res = await adminApi.roles.list()
    roles.value = Array.isArray(res.data) ? res.data : []
  } catch (e) {
    if (isUnauthorizedError(e)) bus?.handleUnauthorized?.()
    loadErr.value = getErrorMessage(e, '角色司 · 调档失败')
  } finally {
    loading.value = false
  }
}

/* ============ 立绘 · v3 · 走 rolePortraits manifest(卡片用 card 用途) · img @error 兜底 emoji ============ */
const imgErrors = ref({})   // { WOLF: true } · manifest 说有图但实际加载失败(404/磁盘掉)时兜到 emoji
function onPortraitError(code) {
  imgErrors.value = { ...imgErrors.value, [code]: true }
}

/* ============ 分组 + 计数 ============ */
const rolesByCamp = computed(() => {
  const bucket = { '狼人阵营': [], '好人阵营': [], '第三方阵营': [] }
  for (const r of roles.value) {
    const camp = CAMPS.includes(r.camp) ? r.camp : '好人阵营'
    bucket[camp].push(r)
  }
  return bucket
})
const totalActive = computed(() => roles.value.filter(r => r.active).length)
const totalInactive = computed(() => roles.value.length - totalActive.value)
function campCount(camp) { return rolesByCamp.value[camp].length }
function campActiveCount(camp) { return rolesByCamp.value[camp].filter(r => r.active).length }

// 按阵营卡数选列 · 尾行满员避免落单 · 撑满全宽
// (立绘走 aspect-ratio 跟卡宽等比 · 不会因宽屏变扁)
function gridColsFor(n) {
  if (n <= 1) return '1fr'
  if (n === 2) return 'repeat(2, minmax(180px, 1fr))'
  if (n % 3 === 0) return 'repeat(3, minmax(180px, 1fr))'
  if (n % 2 === 0) return 'repeat(2, minmax(180px, 1fr))'
  return 'repeat(3, minmax(180px, 1fr))'
}

/* ============ 编辑器 ============ */
const editor = reactive({
  open: false,
  mode: 'edit',      // 'edit' | 'create'
  activeTab: 'catalog',  // 'catalog' | 'gallery'
  original: null,    // 编辑基线,用于取 updated_at
  code: '',
  name: '',
  camp: '好人阵营',
  description: '',
  abilities_text: '',
  win_condition: '',
  icon: '',
  active: true,
  is_wolf_camp: false,
  show_on_home: true,
  night_action: 'none',
  prompt_template: '',
  showPrompt: false,
})
const saving = ref(false)
const promptSaving = ref(false)

/* ============ 图库 · v3 · 后端 /api/admin/roles/{code}/portraits ============ */
const USE_TAGS = ['card', 'hero', 'seat']
const USE_TAG_LABEL = { card: '卡片 · card', hero: '大立绘 · hero', seat: '座位 · seat' }
const USE_TAG_HINT = {
  card: '132 px 角色卡 · 首页索引 · Admin 卡',
  hero: '首屏大立绘 · 高分辨率 · 全身/半身',
  seat: '对局座位圆盘 · 头像圆 crop',
}
// portrait-styles.json 里的三个默认 style · 前端硬编下拉(styles 表本身很少变 · 后端目前也没暴露给前端)
const PORTRAIT_STYLES = [
  { id: 'cel-anime-v2', name: '月夜 anime cel · v2', description: 'cel-shading · 冷月 · 阵营 accent' },
  { id: 'bas-relief-v1', name: '浮雕碑刻 · v1', description: '黑石雕刻 · 铜金 rim · 首页用' },
  { id: 'custom', name: '自由 prompt', description: '不套 style lock · 完全自定义' },
]
const PORTRAIT_SIZES = ['1024x1024', '1024x1536', '1536x1024']
const PORTRAIT_QUALITIES = ['low', 'medium', 'high', 'auto']

const gallery = reactive({
  loading: false,
  data: null,          // { role_code, selected: {card, hero, seat}, candidates: [] }
  jobs: [],            // active(pending/running) jobs
  generating: false,
  form: {
    style_variant: 'cel-anime-v2',
    size: '1024x1024',
    quality: 'medium',
    target_use_tag: 'card',
    subject_override: '',
  },
})
let _pollTimer = null
let _prevActiveJobCount = 0

async function loadGallery(code) {
  if (!code) return
  gallery.loading = true
  try {
    const res = await adminApi.portraits.list(code)
    gallery.data = res.data
  } catch (e) {
    if (isUnauthorizedError(e)) bus?.handleUnauthorized?.()
    else toast(`拉图库失败 · ${getErrorMessage(e)}`, 'error')
  } finally {
    gallery.loading = false
  }
  await refreshJobs(code)
}

async function refreshJobs(code) {
  if (!code) return
  try {
    const res = await adminApi.portraits.listJobs({ role_code: code, limit: 20 })
    const list = Array.isArray(res.data) ? res.data : (res.data?.jobs || [])
    const active = list.filter(j => ['pending', 'running'].includes(j.status))
    if (active.length < _prevActiveJobCount) {
      // 有 job 从 pending/running 落地(done/failed/cancelled) · 静默刷图库 + manifest
      _quietRefreshGallery(code)
      refreshManifest()
    }
    gallery.jobs = active
    _prevActiveJobCount = active.length
  } catch (_) { /* silent · 下轮再试 */ }
}

async function _quietRefreshGallery(code) {
  try {
    const res = await adminApi.portraits.list(code)
    gallery.data = res.data
  } catch (_) {}
}

function startGalleryPolling(code) {
  stopGalleryPolling()
  _pollTimer = setInterval(() => refreshJobs(code), 2500)
}
function stopGalleryPolling() {
  if (_pollTimer) { clearInterval(_pollTimer); _pollTimer = null }
  _prevActiveJobCount = 0
}

function resetGallery() {
  gallery.data = null
  gallery.jobs = []
  gallery.generating = false
  Object.assign(gallery.form, {
    style_variant: 'cel-anime-v2',
    size: '1024x1024',
    quality: 'medium',
    target_use_tag: 'card',
    subject_override: '',
  })
}

async function submitGenerate() {
  const code = editor.original?.code
  if (!code) { toast('新增角色先入册后才能生图', 'info'); return }
  if (gallery.jobs.length >= 3) { toast('该角色进行中的生图任务已达 3 · 稍等', 'info'); return }
  gallery.generating = true
  try {
    const payload = {
      style_variant: gallery.form.style_variant,
      size: gallery.form.size,
      quality: gallery.form.quality,
      target_use_tag: gallery.form.target_use_tag,
    }
    const subj = gallery.form.subject_override?.trim()
    if (subj) payload.subject_override = subj
    const res = await adminApi.portraits.generate(code, payload)
    toast(`生图入队 · #${String(res.data?.job_id || '').slice(0, 6)}`, 'success')
    await refreshJobs(code)
  } catch (e) {
    if (isUnauthorizedError(e)) bus?.handleUnauthorized?.()
    else toast(`生图失败 · ${getErrorMessage(e)}`, 'error')
  } finally {
    gallery.generating = false
  }
}

async function selectPortrait(portraitId, useTag) {
  const code = editor.original?.code
  if (!code || !portraitId || !useTag) return
  try {
    await adminApi.portraits.select(code, portraitId, { use_tag: useTag })
    toast(`已设为「${USE_TAG_LABEL[useTag] || useTag}」定妆`, 'success')
    await Promise.all([_quietRefreshGallery(code), refreshManifest()])
  } catch (e) {
    if (isUnauthorizedError(e)) bus?.handleUnauthorized?.()
    else toast(`选定失败 · ${getErrorMessage(e)}`, 'error')
  }
}

async function deletePortrait(portrait) {
  const code = editor.original?.code
  if (!code || !portrait?.id) return
  if (portrait.is_selected) {
    const ok = await confirm({
      title: '删除定妆图?',
      body: `这是 ${USE_TAG_LABEL[portrait.use_tag] || portrait.use_tag} 的定妆图 · 删除后该用途会回落到 fallback 链 · 前端展示会跟着变。`,
      confirmText: '仍要删',
      cancelText: '取消',
      variant: 'danger',
    })
    if (!ok) return
  }
  try {
    await adminApi.portraits.remove(code, portrait.id, { confirm_selected: !!portrait.is_selected })
    toast('已删除', 'success')
    await Promise.all([_quietRefreshGallery(code), refreshManifest()])
  } catch (e) {
    if (isUnauthorizedError(e)) bus?.handleUnauthorized?.()
    else toast(`删除失败 · ${getErrorMessage(e)}`, 'error')
  }
}

async function cancelJob(jobId) {
  const code = editor.original?.code
  if (!code || !jobId) return
  try {
    await adminApi.portraits.cancelJob(jobId)
    toast('任务已取消', 'success')
    await refreshJobs(code)
  } catch (e) {
    if (isUnauthorizedError(e)) bus?.handleUnauthorized?.()
    else toast(`取消失败 · ${getErrorMessage(e)}`, 'error')
  }
}

// 候选池图片走后端 mount 的 /portraits/{code}/{filename} 静态路由(codex 1dadc3d)· 有鉴权
function candidatePortraitUrl(p) {
  if (!p?.filename) return null
  const code = p.role_code || editor.original?.code
  if (!code) return null
  return `/portraits/${code}/${p.filename}`
}

function fmtJobLabel(job) {
  const short = (job.id || '').slice(0, 6)
  return `#${short} · ${job.style_variant}`
}

function abilitiesToText(list) {
  return Array.isArray(list) ? list.join('\n') : String(list || '')
}
function textToAbilities(text) {
  return String(text || '')
    .split('\n')
    .map(s => s.trim())
    .filter(Boolean)
}

function openEdit(role) {
  Object.assign(editor, {
    open: true,
    mode: 'edit',
    activeTab: 'catalog',
    original: role,
    code: role.code,
    name: role.name || '',
    camp: CAMPS.includes(role.camp) ? role.camp : '好人阵营',
    description: role.description || '',
    abilities_text: abilitiesToText(role.abilities),
    win_condition: role.win_condition || '',
    icon: role.icon || '',
    active: role.active !== false,
    is_wolf_camp: !!role.is_wolf_camp,
    show_on_home: role.show_on_home !== false,
    night_action: NIGHT_ACTIONS.some(a => a.code === role.night_action) ? role.night_action : 'none',
    prompt_template: role.prompt_template || '',
    showPrompt: false,
  })
  resetGallery()
  loadGallery(role.code)
  startGalleryPolling(role.code)
  nextTick(() => {
    document.querySelector('.editor-scroll-anchor')?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  })
}
function openCreate() {
  Object.assign(editor, {
    open: true,
    mode: 'create',
    activeTab: 'catalog',
    original: null,
    code: '',
    name: '',
    camp: '好人阵营',
    description: '',
    abilities_text: '',
    win_condition: '',
    icon: '',
    active: true,
    is_wolf_camp: false,
    show_on_home: true,
    night_action: 'none',
    prompt_template: '',
    showPrompt: false,
  })
  stopGalleryPolling()
  resetGallery()
  nextTick(() => {
    document.querySelector('.editor-scroll-anchor')?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  })
}
function closeEditor() {
  editor.open = false
  stopGalleryPolling()
  resetGallery()
}

function buildPayload() {
  return {
    name: editor.name.trim(),
    camp: editor.camp,
    description: editor.description,
    abilities: textToAbilities(editor.abilities_text),
    win_condition: editor.win_condition,
    icon: editor.icon,
    active: !!editor.active,
    is_wolf_camp: !!editor.is_wolf_camp,
    show_on_home: !!editor.show_on_home,
    night_action: editor.night_action,
    prompt_template: editor.prompt_template,
  }
}

async function saveEditor() {
  if (!editor.name.trim()) { toast('角色名不可空', 'info'); return }
  if (editor.mode === 'create' && !editor.code.trim()) { toast('code 不可空', 'info'); return }

  saving.value = true
  try {
    const payload = buildPayload()
    if (editor.mode === 'create') {
      payload.code = editor.code.trim()
      await adminApi.roles.create(payload)
      toast(`「${payload.name}」已入册`, 'success')
      await loadRoles()
      const created = roles.value.find(r => r.code === payload.code)
      if (created) openEdit(created)
    } else {
      payload.if_updated_at = editor.original?.updated_at || ''
      const res = await adminApi.roles.update(editor.original.code, payload)
      const updated = res.data
      const i = roles.value.findIndex(r => r.code === updated.code)
      if (i >= 0) roles.value[i] = { ...roles.value[i], ...updated }
      editor.original = updated
      editor.prompt_template = updated.prompt_template || editor.prompt_template
      toast(`「${payload.name}」已改章`, 'success')
    }
  } catch (e) {
    if (isUnauthorizedError(e)) bus?.handleUnauthorized?.()
    else if (e?.response?.status === 409) {
      toast('冲突 · 另一管事人已改 · 已重新调档', 'error')
      await loadRoles()
      if (editor.original) {
        const fresh = roles.value.find(r => r.code === editor.original.code)
        if (fresh) editor.original = fresh
      }
    } else {
      toast(`保存失败 · ${getErrorMessage(e)}`, 'error')
    }
  } finally {
    saving.value = false
  }
}

async function toggleActive(role, next) {
  try {
    const res = await adminApi.roles.update(role.code, {
      active: next,
      if_updated_at: role.updated_at || '',
    })
    const i = roles.value.findIndex(r => r.code === role.code)
    if (i >= 0) roles.value[i] = { ...roles.value[i], ...res.data }
    if (editor.open && editor.original?.code === role.code) {
      editor.original = res.data
      editor.active = res.data.active !== false
    }
    toast(next ? `「${role.name}」已启用` : `「${role.name}」已停用`, 'success')
  } catch (e) {
    if (isUnauthorizedError(e)) bus?.handleUnauthorized?.()
    else if (e?.response?.status === 409) {
      toast('冲突 · 已重新调档', 'error')
      await loadRoles()
    }
    else toast(`操作失败 · ${getErrorMessage(e)}`, 'error')
  }
}

async function softDelete(role) {
  const ok = await confirm({
    title: `停用「${role.name}」?`,
    body: '停用后新对局不再抽取此角色 · 已归档局不受影响 · 可随时启用回来。',
    confirmText: '停用',
    cancelText: '取消',
    variant: 'danger',
  })
  if (!ok) return
  try {
    const res = await adminApi.roles.remove(role.code, role.updated_at || '')
    const i = roles.value.findIndex(r => r.code === role.code)
    if (i >= 0) roles.value[i] = { ...roles.value[i], ...res.data }
    if (editor.open && editor.original?.code === role.code) {
      editor.original = res.data
      editor.active = false
    }
    toast(`「${role.name}」已停用`, 'success')
  } catch (e) {
    if (isUnauthorizedError(e)) bus?.handleUnauthorized?.()
    else if (e?.response?.status === 409) {
      toast('角色已被更新，请确认最新状态后重试', 'error')
      closeEditor()
      await loadRoles()
    }
    else toast(`停用失败 · ${getErrorMessage(e)}`, 'error')
  }
}

/* ============ Prompt · 单独更新(占位:司四未落地时先能用) ============ */
async function savePromptOnly() {
  if (editor.mode !== 'edit' || !editor.original) {
    toast('先入册再改 prompt', 'info')
    return
  }
  promptSaving.value = true
  try {
    const res = await adminApi.roles.updatePrompt(editor.original.code, {
      prompt_template: editor.prompt_template,
      if_updated_at: editor.original.updated_at || '',
    })
    const i = roles.value.findIndex(r => r.code === res.data.code)
    if (i >= 0) {
      roles.value[i] = {
        ...roles.value[i],
        prompt_template: res.data.prompt_template,
        updated_at: res.data.updated_at,
        prompt_overview: {
          has_template: !!(res.data.prompt_template || '').trim(),
          length: (res.data.prompt_template || '').length,
        },
      }
      editor.original = roles.value[i]
    }
    toast('Prompt 模板已改章', 'success')
  } catch (e) {
    if (isUnauthorizedError(e)) bus?.handleUnauthorized?.()
    else if (e?.response?.status === 409) {
      toast('冲突 · 已重新调档', 'error')
      await loadRoles()
    }
    else toast(`Prompt 保存失败 · ${getErrorMessage(e)}`, 'error')
  } finally {
    promptSaving.value = false
  }
}

onMounted(loadRoles)
</script>

<template>
  <div class="rl" v-if="!loading || roles.length">

    <!-- ============ Page header ============ -->
    <header class="ph">
      <div class="ph-left">
        <h1 class="ph-title">角色司</h1>
        <p class="ph-sub">
          {{ roles.length }} 身份 · 狼 {{ campCount('狼人阵营') }} · 民 {{ campCount('好人阵营') }} · 中 {{ campCount('第三方阵营') }}
          <span v-if="totalInactive" class="ph-sub-off">· 停用 {{ totalInactive }}</span>
        </p>
      </div>
      <div class="ph-right">
        <button class="btn btn-ghost" @click="loadRoles">
          <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M4 10a6 6 0 1 1 1.7 4.2M4 15v-3h3"/></svg>
          刷新
        </button>
        <button class="btn btn-primary" @click="openCreate">
          <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6"><path d="M10 4v12M4 10h12"/></svg>
          新增角色
        </button>
      </div>
    </header>

    <!-- ============ KPI row ============ -->
    <div class="kpi-row">
      <div class="kpi kpi-total">
        <div class="kpi-icon" aria-hidden="true">
          <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5"><circle cx="7" cy="7" r="2.5"/><path d="M2.5 16c0-2.5 2-4.5 4.5-4.5s4.5 2 4.5 4.5"/><circle cx="13.5" cy="8" r="2"/><path d="M13 12.5c2 0 4 1.4 4 3.5"/></svg>
        </div>
        <div class="kpi-body">
          <div class="kpi-label">在册角色</div>
          <div class="kpi-value">
            <span class="kpi-num">{{ roles.length }}</span>
            <span class="kpi-unit">身份</span>
          </div>
          <div class="kpi-hint">{{ totalActive }} 启用 · {{ totalInactive }} 停用</div>
        </div>
      </div>

      <div class="kpi kpi-wolf">
        <div class="kpi-icon" aria-hidden="true">
          <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M4 5l2 3 4-3 4 3 2-3v6a6 6 0 0 1-12 0V5Z"/><circle cx="7.5" cy="10" r="0.8" fill="currentColor"/><circle cx="12.5" cy="10" r="0.8" fill="currentColor"/></svg>
        </div>
        <div class="kpi-body">
          <div class="kpi-label">狼人阵营</div>
          <div class="kpi-value">
            <span class="kpi-num">{{ campActiveCount('狼人阵营') }}</span>
            <span class="kpi-sep">/</span>
            <span class="kpi-of">{{ campCount('狼人阵营') }}</span>
          </div>
          <div class="kpi-hint">{{ CAMP_META['狼人阵营'].hint }}</div>
        </div>
      </div>

      <div class="kpi kpi-good">
        <div class="kpi-icon" aria-hidden="true">
          <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M10 2.5 4 5v5c0 3.6 2.5 6.6 6 7.5 3.5-.9 6-3.9 6-7.5V5l-6-2.5Z"/><path d="m7.5 10 2 2 3.5-4"/></svg>
        </div>
        <div class="kpi-body">
          <div class="kpi-label">好人阵营</div>
          <div class="kpi-value">
            <span class="kpi-num">{{ campActiveCount('好人阵营') }}</span>
            <span class="kpi-sep">/</span>
            <span class="kpi-of">{{ campCount('好人阵营') }}</span>
          </div>
          <div class="kpi-hint">{{ CAMP_META['好人阵营'].hint }}</div>
        </div>
      </div>

      <div class="kpi kpi-mid">
        <div class="kpi-icon" aria-hidden="true">
          <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5"><circle cx="10" cy="10" r="6.5"/><path d="M10 5v5l3 2"/></svg>
        </div>
        <div class="kpi-body">
          <div class="kpi-label">第三方</div>
          <div class="kpi-value">
            <span class="kpi-num">{{ campActiveCount('第三方阵营') }}</span>
            <span class="kpi-sep">/</span>
            <span class="kpi-of">{{ campCount('第三方阵营') }}</span>
          </div>
          <div class="kpi-hint">{{ CAMP_META['第三方阵营'].hint }}</div>
        </div>
      </div>
    </div>

    <!-- ============ 编辑抽屉 · inline expand ============ -->
    <div class="editor-scroll-anchor" aria-hidden="true"></div>
    <section v-if="editor.open" class="editor" :data-mode="editor.mode">
      <div class="editor-head">
        <span class="editor-crumb">
          <span class="ec-num">§ 02</span>
          <span class="ec-sep">·</span>
          <span class="ec-tag">{{ editor.mode === 'create' ? '新增角色' : '改章 · ' + (editor.original?.code || '') }}</span>
        </span>
        <span class="editor-icon-preview" v-if="editor.icon">{{ editor.icon }}</span>
        <span class="editor-title">
          {{ editor.name || (editor.mode === 'create' ? '未命名' : editor.original?.name) }}
        </span>
        <button class="editor-x" @click="closeEditor" aria-label="关闭编辑">
          <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6"><path d="M5 5l10 10M15 5L5 15"/></svg>
        </button>
      </div>

      <!-- 抽屉 tab 切换 · 档案(元数据表单) / 图库(portraits + 生图) -->
      <div class="editor-tabs" role="tablist">
        <button
          role="tab" type="button"
          class="et-tab" :class="{ 'is-active': editor.activeTab === 'catalog' }"
          :aria-selected="editor.activeTab === 'catalog'"
          @click="editor.activeTab = 'catalog'"
        >
          <span class="et-tab-key">§ 档 案</span>
          <span class="et-tab-sub">catalog · 字段与规则</span>
        </button>
        <button
          role="tab" type="button"
          class="et-tab" :class="{ 'is-active': editor.activeTab === 'gallery' }"
          :aria-selected="editor.activeTab === 'gallery'"
          :disabled="editor.mode === 'create'"
          :title="editor.mode === 'create' ? '入册后可用' : ''"
          @click="editor.activeTab = 'gallery'"
        >
          <span class="et-tab-key">§ 图 库</span>
          <span class="et-tab-sub">portraits · card / hero / seat</span>
          <span v-if="gallery.jobs.length" class="et-tab-badge">{{ gallery.jobs.length }}</span>
        </button>
      </div>

      <div v-if="editor.activeTab === 'catalog'" class="editor-body">
        <!-- Row 1: code + name + icon + camp -->
        <div class="form-grid form-grid-4">
          <label class="fld" v-if="editor.mode === 'create'">
            <span class="fk">CODE <span class="fh-req">必填 · 唯一</span></span>
            <input v-model="editor.code" class="in in-mono"
                   placeholder="WOLF / SEER / CUSTOM_X"
                   autocomplete="off" spellcheck="false" />
            <span class="fh">大写字母与下划线 · 一经入册不可改</span>
          </label>
          <label class="fld" v-else>
            <span class="fk">CODE</span>
            <input class="in in-mono in-locked" :value="editor.original?.code" readonly disabled />
            <span class="fh">code 恒定 · 不可改</span>
          </label>

          <label class="fld">
            <span class="fk">角色名</span>
            <input v-model="editor.name" class="in" placeholder="狼人 / 预言家 / …"
                   autocomplete="off" />
          </label>

          <label class="fld">
            <span class="fk">图标 · Emoji</span>
            <input v-model="editor.icon" class="in in-mono" placeholder="🐺 🔮 🧙‍♀️ …"
                   maxlength="8" autocomplete="off" />
            <span class="fh">粘一个 emoji · 单字符也行</span>
          </label>

          <label class="fld">
            <span class="fk">阵营</span>
            <select v-model="editor.camp" class="in">
              <option v-for="c in CAMPS" :key="c" :value="c">{{ c }}</option>
            </select>
          </label>
        </div>

        <!-- Row 2: description -->
        <label class="fld fld-full">
          <span class="fk">背景描述</span>
          <textarea v-model="editor.description" class="in in-ta" rows="3"
                    placeholder="一句到三句 · 会拼进 AI system prompt 用于人设"></textarea>
        </label>

        <!-- Row 3: abilities + win_condition -->
        <div class="form-grid form-grid-2">
          <label class="fld">
            <span class="fk">能力 <span class="fh-inline">(每行一条)</span></span>
            <textarea v-model="editor.abilities_text" class="in in-ta" rows="4"
                      placeholder="夜晚与其他狼人一起选择袭击目标&#10;白天可自爆冲票"></textarea>
          </label>
          <label class="fld">
            <span class="fk">胜利条件</span>
            <textarea v-model="editor.win_condition" class="in in-ta" rows="4"
                      placeholder="狼人数量 ≥ 好人数量时获胜"></textarea>
          </label>
        </div>

        <!-- Row 4: night_action + is_wolf_camp + active + show_on_home -->
        <div class="form-grid form-grid-4">
          <label class="fld">
            <span class="fk">夜间行动</span>
            <select v-model="editor.night_action" class="in">
              <option v-for="opt in NIGHT_ACTIONS" :key="opt.code" :value="opt.code">
                {{ opt.label }} · {{ opt.code }}
              </option>
            </select>
            <span class="fh">决定夜晚阶段能不能被安排提交 action</span>
          </label>

          <label class="fld fld-check">
            <input v-model="editor.is_wolf_camp" type="checkbox" class="cb" />
            <div class="cb-body">
              <span class="fk">狼阵共识</span>
              <span class="fh-inline">开启 = 夜聊/私密日志可见狼队成员 · 通常仅 4 狼开</span>
            </div>
          </label>

          <label class="fld fld-check">
            <input v-model="editor.active" type="checkbox" class="cb" />
            <div class="cb-body">
              <span class="fk">启用</span>
              <span class="fh-inline">停用后新对局不再抽取 · 已归档局不受影响</span>
            </div>
          </label>

          <label class="fld fld-check">
            <input v-model="editor.show_on_home" type="checkbox" class="cb" />
            <div class="cb-body">
              <span class="fk">首页展示</span>
              <span class="fh-inline">关闭 = 对局仍能抽 · 但首页角色索引不列出</span>
            </div>
          </label>
        </div>

        <!-- Row 5: prompt 折叠区 -->
        <div class="prompt-fold" :class="{ 'is-open': editor.showPrompt }">
          <button type="button" class="pf-head" @click="editor.showPrompt = !editor.showPrompt">
            <span class="pf-icon" aria-hidden="true">
              <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6"><path d="M7 5l6 5-6 5"/></svg>
            </span>
            <span class="pf-title">Prompt 模板</span>
            <span class="pf-hint" v-if="editor.mode === 'edit'">
              {{ (editor.prompt_template || '').trim() ? `${editor.prompt_template.length} 字` : '未录入' }}
              · 保存后即入册
            </span>
            <span class="pf-hint" v-else>入册后可单独改</span>
            <span class="pf-note">→ 未来接司四策略司 · 现在这里应急</span>
          </button>
          <div v-if="editor.showPrompt" class="pf-body">
            <textarea v-model="editor.prompt_template" class="in in-ta in-mono" rows="8"
                      placeholder="留空 = 用系统默认。此处填入即覆盖默认 system prompt。"></textarea>
            <div class="pf-actions" v-if="editor.mode === 'edit'">
              <button class="btn btn-ghost btn-sm" :disabled="promptSaving" @click="savePromptOnly">
                {{ promptSaving ? '保存中…' : '仅保存 Prompt' }}
              </button>
              <span class="pf-hint">不改主字段时可只更 Prompt</span>
            </div>
          </div>
        </div>

        <!-- Row 6: base updated_at hint -->
        <div class="editor-meta" v-if="editor.mode === 'edit' && editor.original?.updated_at">
          <span class="em-k">上次改章</span>
          <code class="em-v">{{ editor.original.updated_at }}</code>
        </div>
      </div>

      <!-- ============ 图库 tab · v3 ============ -->
      <div v-else-if="editor.activeTab === 'gallery'" class="editor-body editor-body-gallery">
        <!-- Selected · 3 use tags -->
        <section class="gal-block">
          <div class="gal-block-head">
            <span class="gal-block-title">已 · 选 · 定</span>
            <span class="gal-block-sub">by use tag · 一 code+use 只留 1 张 · 换 pick 老图入历史</span>
          </div>
          <div class="gal-selected-list">
            <div v-for="use in USE_TAGS" :key="use" class="gal-selected-row" :data-empty="!gallery.data?.selected?.[use]">
              <div class="gal-selected-thumb">
                <!-- selected 走 manifest 里的定妆 hash 版 · candidate 池路径前端拿不到,直接绕开 -->
                <img v-if="gallery.data?.selected?.[use] && rolePortraitUrl(editor.original?.code, use)"
                     :src="rolePortraitUrl(editor.original?.code, use)"
                     :alt="use" loading="lazy" />
                <span v-else class="gal-empty">— 未 pick —</span>
              </div>
              <div class="gal-selected-body">
                <div class="gal-selected-tag">{{ USE_TAG_LABEL[use] }}</div>
                <div class="gal-selected-hint">{{ USE_TAG_HINT[use] }}</div>
                <div v-if="gallery.data?.selected?.[use]" class="gal-selected-meta">
                  <span>{{ gallery.data.selected[use].style_variant }}</span>
                  <span class="gal-sep">·</span>
                  <span>{{ gallery.data.selected[use].size }}</span>
                </div>
              </div>
              <div class="gal-selected-actions">
                <button v-if="gallery.data?.selected?.[use]"
                        class="btn btn-warn btn-sm"
                        @click="deletePortrait(gallery.data.selected[use])">清除</button>
              </div>
            </div>
          </div>
        </section>

        <!-- 生 · 新 -->
        <section class="gal-block">
          <div class="gal-block-head">
            <span class="gal-block-title">生 · 新</span>
            <span class="gal-block-sub">异步入队 · 2.5 s 轮询 · 生完自动落候选池</span>
          </div>
          <div class="form-grid form-grid-4">
            <label class="fld">
              <span class="fk">风格</span>
              <select v-model="gallery.form.style_variant" class="in">
                <option v-for="s in PORTRAIT_STYLES" :key="s.id" :value="s.id">{{ s.name }}</option>
              </select>
              <span class="fh">{{ (PORTRAIT_STYLES.find(s => s.id === gallery.form.style_variant) || {}).description || '' }}</span>
            </label>
            <label class="fld">
              <span class="fk">用途 hint</span>
              <select v-model="gallery.form.target_use_tag" class="in">
                <option v-for="u in USE_TAGS" :key="u" :value="u">{{ USE_TAG_LABEL[u] }}</option>
              </select>
              <span class="fh">仅命名参考 · 生完不自动 pick · 需 admin 手动</span>
            </label>
            <label class="fld">
              <span class="fk">尺寸</span>
              <select v-model="gallery.form.size" class="in">
                <option v-for="s in PORTRAIT_SIZES" :key="s" :value="s">{{ s }}</option>
              </select>
            </label>
            <label class="fld">
              <span class="fk">质量</span>
              <select v-model="gallery.form.quality" class="in">
                <option v-for="q in PORTRAIT_QUALITIES" :key="q" :value="q">{{ q }}</option>
              </select>
            </label>
          </div>
          <label class="fld fld-full">
            <span class="fk">Subject 覆盖 · 可选</span>
            <textarea v-model="gallery.form.subject_override" class="in in-ta" rows="3"
                      placeholder="留空 = 用 role.description 自动摘要;填了这里就替换 subject 部分,style_lock 仍会包在外层"></textarea>
          </label>
          <div class="gal-gen-actions">
            <button class="btn btn-primary" :disabled="gallery.generating || editor.mode !== 'edit' || gallery.jobs.length >= 3"
                    @click="submitGenerate">
              {{ gallery.generating ? '入队中…' : '⚡ 生 · 图' }}
            </button>
            <span v-if="gallery.jobs.length >= 3" class="gal-hint">该角色进行中 3 张 · 满负载</span>
            <span v-else-if="gallery.jobs.length" class="gal-hint">进行中 {{ gallery.jobs.length }} 张 · 2.5 s 后自动刷新</span>
          </div>
        </section>

        <!-- 进 · 行 · 中 -->
        <section v-if="gallery.jobs.length" class="gal-block">
          <div class="gal-block-head">
            <span class="gal-block-title">进 · 行 · 中</span>
            <span class="gal-block-sub">{{ gallery.jobs.length }} 个 · pending 可取消 · running 需等成</span>
          </div>
          <div class="gal-jobs-list">
            <div v-for="j in gallery.jobs" :key="j.id" class="gal-job-row" :data-status="j.status">
              <span class="gal-job-status">
                <span class="gal-job-dot"></span>
                {{ j.status }}
              </span>
              <span class="gal-job-tag">{{ fmtJobLabel(j) }}</span>
              <span class="gal-job-time">{{ j.started_at ? new Date(j.started_at).toLocaleTimeString() : '排队' }}</span>
              <button v-if="j.status === 'pending'"
                      class="btn btn-ghost btn-sm"
                      @click="cancelJob(j.id)">取消</button>
              <span v-else class="gal-hint">running · 不可中断</span>
            </div>
          </div>
        </section>

        <!-- 候 · 选 · 池 -->
        <section class="gal-block">
          <div class="gal-block-head">
            <span class="gal-block-title">候 · 选 · 池</span>
            <span class="gal-block-sub">
              <span class="gal-count">{{ gallery.data?.candidates?.length || 0 }} 张</span>
              · pick 一张 → 走 select · 定妆图落 /roles/{code}-{use}-{hash}.webp
            </span>
          </div>
          <div v-if="gallery.loading" class="gal-empty-panel">拉取中…</div>
          <div v-else-if="!gallery.data?.candidates?.length" class="gal-empty-panel">
            候选池空 · 从上面「生 · 图」开始生几张 · 生完自动落到这里 · 你 pick 一张作为定妆
          </div>
          <div v-else class="gal-candidates-grid">
            <div v-for="p in gallery.data.candidates" :key="p.id" class="gal-cand-card">
              <div class="gal-cand-thumb">
                <img :src="candidatePortraitUrl(p)" :alt="p.style_variant" loading="lazy" />
              </div>
              <div class="gal-cand-meta">
                <div class="gal-cand-style">{{ p.style_variant }}</div>
                <div class="gal-cand-time">{{ new Date(p.generated_at).toLocaleString() }}</div>
                <div class="gal-cand-size">{{ p.size }} · {{ p.quality }}</div>
              </div>
              <div class="gal-cand-actions">
                <button v-for="u in USE_TAGS" :key="u"
                        class="btn btn-ghost btn-sm gal-cand-set"
                        :title="`设为 ${USE_TAG_LABEL[u]}`"
                        @click="selectPortrait(p.id, u)">设 {{ u }}</button>
                <button class="btn btn-warn btn-sm" @click="deletePortrait(p)">删</button>
              </div>
            </div>
          </div>
        </section>
      </div>

      <div class="editor-actions">
        <button class="btn btn-ghost btn-sm" @click="closeEditor">取消</button>
        <button v-if="editor.mode === 'edit' && editor.original?.active !== false"
                class="btn btn-warn btn-sm"
                @click="softDelete(editor.original)">停用此角色</button>
        <button v-else-if="editor.mode === 'edit' && editor.original?.active === false"
                class="btn btn-ghost btn-sm"
                @click="toggleActive(editor.original, true)">启用此角色</button>
        <button class="btn btn-primary btn-sm" :disabled="saving" @click="saveEditor">
          {{ saving ? '落章中…' : (editor.mode === 'create' ? '入册' : '落章改章') }}
        </button>
      </div>
    </section>

    <!-- ============ 三阵营分组 ============ -->
    <section v-for="camp in CAMPS" :key="camp" class="panel" :data-accent="CAMP_META[camp].accent">
      <div class="panel-head">
        <h2 class="panel-title">{{ camp }}</h2>
        <span class="panel-count">
          {{ campActiveCount(camp) }} 启用
          <span v-if="campCount(camp) > campActiveCount(camp)" class="pc-off">
            · {{ campCount(camp) - campActiveCount(camp) }} 停用
          </span>
        </span>
        <span class="panel-hint">{{ CAMP_META[camp].hint }}</span>
      </div>
      <div class="panel-body">
        <div
          class="role-grid"
          :style="{ gridTemplateColumns: gridColsFor(rolesByCamp[camp].length) }"
          v-if="rolesByCamp[camp].length"
        >
          <div
            v-for="role in rolesByCamp[camp]"
            :key="role.code"
            class="role-card"
            :class="{
              'is-off': !role.active,
              'is-editing': editor.open && editor.original?.code === role.code,
            }"
            @click="openEdit(role)"
            role="button"
            tabindex="0"
            :aria-label="`编辑 ${role.name}`"
            @keyup.enter="openEdit(role)"
            @keyup.space="openEdit(role)"
          >
            <div class="rc-badge" v-if="!role.active" aria-hidden="true">停用</div>
            <div class="rc-portrait" :aria-label="role.name">
              <img
                v-if="!imgErrors[role.code] && rolePortraitUrl(role.code, 'card')"
                :src="rolePortraitUrl(role.code, 'card')"
                :alt="role.name"
                class="rc-img"
                loading="lazy"
                @error="onPortraitError(role.code)"
              />
              <span v-else class="rc-emoji">{{ role.icon || '·' }}</span>
              <span class="rc-portrait-veil" aria-hidden="true"></span>
            </div>
            <div class="rc-body">
              <div class="rc-name">{{ role.name }}</div>
              <code class="rc-code">{{ role.code }}</code>
              <div class="rc-desc">{{ role.description || '(未录背景)' }}</div>
            </div>
            <div class="rc-tags">
              <span class="rc-tag rc-tag-night">{{ nightActionLabel(role.night_action) }}</span>
              <span class="rc-tag" :class="role.prompt_overview?.has_template ? 'rc-tag-ok' : 'rc-tag-dim'">
                {{ role.prompt_overview?.has_template ? `Prompt · ${role.prompt_overview.length}字` : 'Prompt 未录' }}
              </span>
              <span v-if="role.is_wolf_camp" class="rc-tag rc-tag-wolf">狼阵共识</span>
            </div>
            <div class="rc-hover-hint" aria-hidden="true">
              <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M4 10h12M12 6l4 4-4 4"/></svg>
              改章
            </div>
          </div>
        </div>
        <div v-else class="empty">
          <span class="empty-mark">✦</span>
          <span>此阵营暂无角色</span>
        </div>
      </div>
    </section>

  </div>

  <!-- 加载 · 空 · 出错 -->
  <div v-else-if="loading" class="stub-loading">调 档 中 …</div>
  <div v-else-if="loadErr" class="stub-err">✦ {{ loadErr }}</div>
</template>

<style scoped>
.rl {
  display: flex;
  flex-direction: column;
  gap: var(--space-6);
}

/* ============ Page header ============ */
.ph {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: var(--space-6);
  padding-bottom: var(--space-4);
  border-bottom: var(--border-hair) solid var(--color-border);
}
.ph-left { display: flex; flex-direction: column; gap: var(--space-1); min-width: 0; }
.ph-title {
  margin: 0;
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: var(--text-xl);
  letter-spacing: var(--tracking-wider);
  color: var(--color-text);
  line-height: 1.2;
}
.ph-sub {
  margin: 0;
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  color: var(--color-text-muted);
  letter-spacing: var(--tracking-wide);
}
.ph-sub-off {
  margin-left: var(--space-2);
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-blood-hover);
}
.ph-right { display: inline-flex; gap: var(--space-2); flex-shrink: 0; }

/* ============ 出场动画 ============ */
@keyframes fadeInUp {
  from { opacity: 0; transform: translateY(8px); }
  to   { opacity: 1; transform: translateY(0); }
}
@keyframes iconGlow {
  0%, 100% { box-shadow: 0 0 0 rgba(201, 162, 74, 0.0), inset 0 1px 0 rgba(255, 255, 255, 0.03); }
  50%      { box-shadow: 0 0 20px rgba(201, 162, 74, 0.15), inset 0 1px 0 rgba(255, 255, 255, 0.05); }
}
.rl > * { animation: fadeInUp 500ms cubic-bezier(0.22, 1, 0.36, 1) both; }
.rl > *:nth-child(1) { animation-delay: 0ms; }
.rl > *:nth-child(2) { animation-delay: 60ms; }
.rl > *:nth-child(3) { animation-delay: 120ms; }
.rl > *:nth-child(4) { animation-delay: 180ms; }
.rl > *:nth-child(5) { animation-delay: 240ms; }
.rl > *:nth-child(6) { animation-delay: 300ms; }

/* ============ KPI cards ============ */
.kpi-row {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
  gap: var(--space-4);
}
.kpi-row .kpi { animation: fadeInUp 500ms cubic-bezier(0.22, 1, 0.36, 1) both; }
.kpi-row .kpi:nth-child(1) { animation-delay: 80ms; }
.kpi-row .kpi:nth-child(2) { animation-delay: 160ms; }
.kpi-row .kpi:nth-child(3) { animation-delay: 240ms; }
.kpi-row .kpi:nth-child(4) { animation-delay: 320ms; }

.kpi {
  position: relative;
  display: flex;
  gap: var(--space-4);
  padding: var(--space-5);
  background:
    linear-gradient(180deg, rgba(255, 255, 255, 0.015) 0%, transparent 40%),
    var(--color-surface-1);
  border-radius: 8px;
  box-shadow:
    inset 0 1px 0 rgba(255, 255, 255, 0.03),
    0 1px 0 rgba(0, 0, 0, 0.4),
    0 10px 30px -18px rgba(0, 0, 0, 0.6);
  transition: transform var(--duration-normal) cubic-bezier(0.22, 1, 0.36, 1),
              box-shadow var(--duration-normal) cubic-bezier(0.22, 1, 0.36, 1);
  overflow: hidden;
}
.kpi::before {
  content: '';
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  height: 1px;
  background: linear-gradient(90deg, transparent, rgba(201, 162, 74, 0.25), transparent);
  opacity: 0.7;
  transition: opacity var(--duration-normal) var(--ease-out);
}
.kpi-wolf::before { background: linear-gradient(90deg, transparent, rgba(165, 50, 42, 0.4), transparent); }
.kpi-good::before { background: linear-gradient(90deg, transparent, rgba(196, 179, 154, 0.35), transparent); }
.kpi-mid::before  { background: linear-gradient(90deg, transparent, rgba(201, 162, 74, 0.4), transparent); }

.kpi:hover {
  transform: translateY(-2px);
  box-shadow:
    inset 0 1px 0 rgba(201, 162, 74, 0.08),
    0 1px 0 rgba(201, 162, 74, 0.06),
    0 18px 40px -18px rgba(0, 0, 0, 0.75),
    0 0 0 1px rgba(201, 162, 74, 0.08);
}
.kpi:hover::before { opacity: 1; }
.kpi:hover .kpi-icon { animation: iconGlow 2.4s ease-in-out infinite; }

.kpi-icon {
  width: 44px;
  height: 44px;
  border-radius: 10px;
  background:
    radial-gradient(circle at 30% 30%, rgba(201, 162, 74, 0.20), rgba(201, 162, 74, 0.05) 60%, transparent),
    linear-gradient(180deg, rgba(201, 162, 74, 0.08), transparent);
  color: var(--color-gold);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  box-shadow:
    inset 0 1px 0 rgba(255, 255, 255, 0.04),
    inset 0 0 0 1px rgba(201, 162, 74, 0.14);
  transition: transform var(--duration-normal) var(--ease-out);
}
.kpi-wolf .kpi-icon {
  color: var(--color-blood-hover);
  background:
    radial-gradient(circle at 30% 30%, rgba(165, 50, 42, 0.24), rgba(165, 50, 42, 0.05) 60%, transparent),
    linear-gradient(180deg, rgba(165, 50, 42, 0.08), transparent);
  box-shadow:
    inset 0 1px 0 rgba(255, 255, 255, 0.04),
    inset 0 0 0 1px rgba(165, 50, 42, 0.18);
}
.kpi-good .kpi-icon {
  color: var(--color-text-2);
  background:
    radial-gradient(circle at 30% 30%, rgba(196, 179, 154, 0.20), rgba(196, 179, 154, 0.05) 60%, transparent),
    linear-gradient(180deg, rgba(196, 179, 154, 0.06), transparent);
  box-shadow:
    inset 0 1px 0 rgba(255, 255, 255, 0.05),
    inset 0 0 0 1px rgba(196, 179, 154, 0.16);
}
.kpi-icon svg {
  width: 20px;
  height: 20px;
  filter: drop-shadow(0 0 6px rgba(201, 162, 74, 0.3));
}
.kpi-wolf .kpi-icon svg { filter: drop-shadow(0 0 6px rgba(165, 50, 42, 0.35)); }
.kpi-good .kpi-icon svg { filter: drop-shadow(0 0 5px rgba(196, 179, 154, 0.28)); }

.kpi:hover .kpi-icon { transform: scale(1.05); }

.kpi-body { display: flex; flex-direction: column; gap: 4px; min-width: 0; flex: 1; }
.kpi-label {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-xl);
  color: var(--color-text-muted);
  text-transform: uppercase;
}
.kpi-value {
  display: inline-flex;
  align-items: baseline;
  gap: var(--space-2);
  flex-wrap: wrap;
  margin-top: 2px;
}
.kpi-num {
  font-family: var(--font-serif-latin);
  font-weight: 500;
  font-size: 28px;
  color: var(--color-text);
  line-height: 1;
  letter-spacing: -0.015em;
  font-feature-settings: 'tnum' on, 'lnum' on;
  background: linear-gradient(180deg, var(--color-text) 0%, var(--color-text-2) 100%);
  -webkit-background-clip: text;
  background-clip: text;
  -webkit-text-fill-color: transparent;
}
.kpi-sep {
  color: var(--color-text-dim);
  font-family: var(--font-mono);
  font-size: 16px;
  line-height: 1;
}
.kpi-of {
  font-family: var(--font-serif-latin);
  font-size: 16px;
  color: var(--color-text-muted);
  line-height: 1;
}
.kpi-unit {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-xs);
  color: var(--color-text-muted);
  letter-spacing: var(--tracking-wide);
}
.kpi-hint {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

/* ============ Panel · 阵营分组 ============ */
.panel {
  position: relative;
  background:
    linear-gradient(180deg, rgba(255, 255, 255, 0.012) 0%, transparent 6%),
    var(--color-surface-1);
  border-radius: 8px;
  overflow: hidden;
  box-shadow:
    inset 0 1px 0 rgba(255, 255, 255, 0.03),
    0 1px 0 rgba(0, 0, 0, 0.4),
    0 12px 32px -18px rgba(0, 0, 0, 0.55);
}
.panel::before {
  content: '';
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  height: 1px;
  background: linear-gradient(90deg,
    transparent,
    rgba(201, 162, 74, 0.35) 20%,
    rgba(201, 162, 74, 0.35) 80%,
    transparent);
  opacity: 0.6;
}
.panel[data-accent="wolf"]::before {
  background: linear-gradient(90deg,
    transparent,
    rgba(165, 50, 42, 0.5) 20%,
    rgba(165, 50, 42, 0.5) 80%,
    transparent);
}
.panel[data-accent="good"]::before {
  background: linear-gradient(90deg,
    transparent,
    rgba(196, 179, 154, 0.45) 20%,
    rgba(196, 179, 154, 0.45) 80%,
    transparent);
}
.panel[data-accent="mid"]::before {
  background: linear-gradient(90deg,
    transparent,
    rgba(201, 162, 74, 0.5) 20%,
    rgba(201, 162, 74, 0.5) 80%,
    transparent);
}

.panel-head {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  padding: var(--space-4) var(--space-5);
  background:
    linear-gradient(180deg, rgba(0, 0, 0, 0.18), transparent);
  position: relative;
}
.panel-head::after {
  content: '';
  position: absolute;
  left: var(--space-5);
  right: var(--space-5);
  bottom: 0;
  height: 1px;
  background: linear-gradient(90deg,
    rgba(201, 162, 74, 0.15),
    rgba(201, 162, 74, 0.06) 30%,
    transparent);
}
.panel[data-accent="wolf"] .panel-head::after {
  background: linear-gradient(90deg,
    rgba(165, 50, 42, 0.2),
    rgba(165, 50, 42, 0.06) 30%,
    transparent);
}
.panel[data-accent="good"] .panel-head::after {
  background: linear-gradient(90deg,
    rgba(196, 179, 154, 0.18),
    rgba(196, 179, 154, 0.06) 30%,
    transparent);
}
.panel-title {
  margin: 0;
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: var(--text-md);
  letter-spacing: var(--tracking-wider);
  color: var(--color-text);
  position: relative;
  padding-left: 14px;
}
.panel-title::before {
  content: '✦';
  position: absolute;
  left: 0;
  top: 50%;
  transform: translateY(-50%);
  color: var(--color-gold);
  font-size: 10px;
  opacity: 0.75;
}
.panel[data-accent="wolf"] .panel-title::before { color: var(--color-blood-hover); }
.panel[data-accent="good"] .panel-title::before { color: var(--color-text-2); }
.panel-count {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text-muted);
}
.pc-off {
  color: var(--color-blood-hover);
  margin-left: 2px;
}
.panel-hint {
  margin-left: auto;
  font-family: var(--font-serif-cjk);
  font-size: var(--text-xs);
  color: var(--color-text-dim);
  letter-spacing: var(--tracking-wide);
}
.panel-body { padding: var(--space-5); }

/* ============ Role card grid ============ */
.role-grid {
  display: grid;
  gap: var(--space-3);
}

.role-card {
  position: relative;
  display: grid;
  grid-template-rows: auto 1fr auto;
  gap: var(--space-3);
  padding: var(--space-4);
  background:
    linear-gradient(180deg, rgba(255, 255, 255, 0.012), transparent 40%),
    var(--color-surface-2);
  border-radius: 6px;
  cursor: pointer;
  overflow: hidden;
  transition: transform var(--duration-normal) var(--ease-out),
              box-shadow var(--duration-normal) var(--ease-out);
  box-shadow:
    inset 0 1px 0 rgba(255, 255, 255, 0.025),
    0 1px 0 rgba(0, 0, 0, 0.35),
    0 6px 18px -12px rgba(0, 0, 0, 0.4);
}
.role-card::before {
  content: '';
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  height: 1px;
  background: linear-gradient(90deg, transparent, rgba(201, 162, 74, 0.14), transparent);
  opacity: 0;
  transition: opacity var(--duration-normal) var(--ease-out);
}
.panel[data-accent="wolf"] .role-card::before {
  background: linear-gradient(90deg, transparent, rgba(165, 50, 42, 0.25), transparent);
}
.panel[data-accent="good"] .role-card::before {
  background: linear-gradient(90deg, transparent, rgba(196, 179, 154, 0.22), transparent);
}
.role-card:hover {
  transform: translateY(-2px);
  box-shadow:
    inset 0 1px 0 rgba(201, 162, 74, 0.08),
    0 1px 0 rgba(201, 162, 74, 0.06),
    0 12px 28px -14px rgba(0, 0, 0, 0.6),
    0 0 0 1px rgba(201, 162, 74, 0.1);
}
.role-card:hover::before { opacity: 1; }
.panel[data-accent="wolf"] .role-card:hover {
  box-shadow:
    inset 0 1px 0 rgba(165, 50, 42, 0.1),
    0 1px 0 rgba(165, 50, 42, 0.08),
    0 12px 28px -14px rgba(0, 0, 0, 0.6),
    0 0 0 1px rgba(165, 50, 42, 0.16);
}
.role-card.is-editing {
  box-shadow:
    inset 0 1px 0 rgba(201, 162, 74, 0.14),
    0 1px 0 rgba(201, 162, 74, 0.08),
    0 12px 28px -14px rgba(0, 0, 0, 0.6),
    0 0 0 1px var(--color-gold-dim);
}
.role-card.is-editing::before {
  opacity: 1;
  background: linear-gradient(90deg, transparent, rgba(201, 162, 74, 0.5), transparent);
}

.role-card.is-off {
  opacity: 0.5;
  filter: grayscale(0.4);
}
.role-card.is-off:hover { opacity: 0.85; filter: grayscale(0); }
.rc-badge {
  position: absolute;
  top: 8px;
  right: 8px;
  padding: 2px 6px;
  font-family: var(--font-mono);
  font-size: 9px;
  letter-spacing: var(--tracking-mono-md);
  color: var(--color-blood-hover);
  background: rgba(139, 30, 26, 0.15);
  border: 1px solid rgba(139, 30, 26, 0.35);
  border-radius: 3px;
  text-transform: uppercase;
  z-index: 1;
}

/* ============ 立绘 slot(取代 rc-icon)============ */
.rc-portrait {
  position: relative;
  width: 100%;
  aspect-ratio: 5 / 3;  /* 立绘高度跟卡宽走 · 宽屏卡宽 → 立绘等比放大 · 不再固定 132 拉扁 */
  border-radius: 5px;
  overflow: hidden;
  background:
    radial-gradient(circle at 30% 30%, rgba(201, 162, 74, 0.12), transparent 65%),
    var(--color-surface-3);
  box-shadow:
    inset 0 1px 0 rgba(255, 255, 255, 0.03),
    inset 0 0 0 1px rgba(201, 162, 74, 0.1);
  filter: drop-shadow(0 2px 6px rgba(0, 0, 0, 0.4));
  transition: transform var(--duration-fast) var(--ease-out);
}
.rc-img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  object-position: center 22%;   /* 让人脸/顶部露出多一点 · 半身像头部靠上 */
  display: block;
  transition: transform var(--duration-normal) var(--ease-out);
}
.role-card:hover .rc-img { transform: scale(1.03); }
.rc-emoji {
  position: absolute;
  inset: 0;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 44px;
  line-height: 1;
  color: var(--color-text);
}
/* ---- 底部渐入暗色遮罩,让底部与卡片 body 过渡自然 ---- */
.rc-portrait-veil {
  position: absolute;
  left: 0; right: 0; bottom: 0;
  height: 40%;
  background: linear-gradient(180deg, transparent, rgba(28, 22, 20, 0.6));
  pointer-events: none;
}
.role-card:hover .rc-portrait { transform: translateY(-1px); }

.panel[data-accent="wolf"] .rc-portrait {
  background:
    radial-gradient(circle at 30% 30%, rgba(165, 50, 42, 0.14), transparent 65%),
    var(--color-surface-3);
  box-shadow:
    inset 0 1px 0 rgba(255, 255, 255, 0.03),
    inset 0 0 0 1px rgba(165, 50, 42, 0.16);
}
.panel[data-accent="good"] .rc-portrait {
  background:
    radial-gradient(circle at 30% 30%, rgba(196, 179, 154, 0.11), transparent 65%),
    var(--color-surface-3);
  box-shadow:
    inset 0 1px 0 rgba(255, 255, 255, 0.04),
    inset 0 0 0 1px rgba(196, 179, 154, 0.14);
}

.rc-body {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
}
.rc-name {
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: var(--text-md);
  color: var(--color-text);
  letter-spacing: var(--tracking-wider);
  line-height: 1.2;
}
.rc-code {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text-muted);
  text-transform: uppercase;
}
.rc-desc {
  margin-top: 2px;
  font-family: var(--font-serif-cjk);
  font-size: var(--text-xs);
  color: var(--color-text-2);
  line-height: var(--leading-relaxed);
  letter-spacing: var(--tracking-wide);
  display: -webkit-box;
  -webkit-line-clamp: 3;
  line-clamp: 3;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.rc-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}
.rc-tag {
  padding: 2px 6px;
  font-family: var(--font-mono);
  font-size: 9px;
  letter-spacing: var(--tracking-mono-sm);
  border-radius: 3px;
  background: var(--color-surface-3);
  color: var(--color-text-muted);
  border: 1px solid var(--color-border);
  white-space: nowrap;
}
.rc-tag-night { color: var(--color-moonlight); border-color: rgba(125, 138, 156, 0.3); }
.rc-tag-ok { color: var(--color-gold); border-color: rgba(201, 162, 74, 0.3); }
.rc-tag-dim { color: var(--color-text-dim); }
.rc-tag-wolf { color: var(--color-blood-hover); border-color: rgba(165, 50, 42, 0.3); }

.rc-hover-hint {
  position: absolute;
  right: var(--space-3);
  bottom: var(--space-3);
  display: inline-flex;
  align-items: center;
  gap: 3px;
  padding: 2px 6px;
  font-family: var(--font-mono);
  font-size: 9px;
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-gold);
  background: rgba(20, 16, 16, 0.85);
  border-radius: 3px;
  opacity: 0;
  transform: translateX(4px);
  transition: opacity var(--duration-fast) var(--ease-out),
              transform var(--duration-fast) var(--ease-out);
  pointer-events: none;
}
.rc-hover-hint svg { width: 10px; height: 10px; }
.role-card:hover .rc-hover-hint { opacity: 1; transform: translateX(0); }

.empty {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: var(--space-2);
  padding: var(--space-8);
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  color: var(--color-text-dim);
  letter-spacing: var(--tracking-wide);
}
.empty-mark { color: var(--color-gold-dim); }

/* ============ 编辑器抽屉 · inline expand ============ */
.editor-scroll-anchor {
  position: absolute;
  top: 0;
  height: 0;
  visibility: hidden;
}
.editor {
  position: relative;
  background:
    linear-gradient(180deg, rgba(255, 255, 255, 0.02) 0%, transparent 8%),
    var(--color-surface-1);
  border-radius: 8px;
  overflow: hidden;
  box-shadow:
    inset 0 1px 0 rgba(201, 162, 74, 0.1),
    0 1px 0 rgba(201, 162, 74, 0.06),
    0 16px 40px -18px rgba(0, 0, 0, 0.6),
    0 0 0 1px rgba(201, 162, 74, 0.14);
  animation: editorSlide 400ms cubic-bezier(0.22, 1, 0.36, 1);
}
.editor::before {
  content: '';
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  height: 2px;
  background: linear-gradient(90deg,
    transparent,
    rgba(201, 162, 74, 0.55) 30%,
    rgba(201, 162, 74, 0.55) 70%,
    transparent);
}
@keyframes editorSlide {
  from { opacity: 0; transform: translateY(-4px) scaleY(0.98); transform-origin: top; }
  to   { opacity: 1; transform: translateY(0) scaleY(1); }
}
.editor[data-mode="create"]::before {
  background: linear-gradient(90deg,
    transparent,
    rgba(165, 50, 42, 0.55) 30%,
    rgba(201, 162, 74, 0.55) 70%,
    transparent);
}

.editor-head {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  padding: var(--space-4) var(--space-5);
  background: linear-gradient(180deg, rgba(0, 0, 0, 0.2), transparent);
  position: relative;
}
.editor-head::after {
  content: '';
  position: absolute;
  left: var(--space-5);
  right: var(--space-5);
  bottom: 0;
  height: 1px;
  background: linear-gradient(90deg,
    rgba(201, 162, 74, 0.22),
    rgba(201, 162, 74, 0.06) 40%,
    transparent);
}
.editor-crumb {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-md);
  color: var(--color-gold);
  text-transform: uppercase;
}
.ec-num { color: var(--color-gold); font-weight: 500; }
.ec-sep { color: var(--color-border-strong); }
.ec-tag { color: var(--color-text-2); }
.editor-icon-preview {
  font-size: 20px;
  line-height: 1;
  margin-left: var(--space-2);
  filter: drop-shadow(0 1px 3px rgba(0, 0, 0, 0.4));
}
.editor-title {
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: var(--text-md);
  color: var(--color-text);
  letter-spacing: var(--tracking-wider);
}
.editor-x {
  margin-left: auto;
  width: 28px;
  height: 28px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  background: transparent;
  border: 1px solid var(--color-border);
  color: var(--color-text-muted);
  border-radius: 4px;
  cursor: pointer;
  transition: all var(--duration-fast) var(--ease-out);
}
.editor-x svg { width: 14px; height: 14px; }
.editor-x:hover { color: var(--color-blood-hover); border-color: rgba(165, 50, 42, 0.4); }

.editor-body {
  padding: var(--space-5);
  display: flex;
  flex-direction: column;
  gap: var(--space-5);
}

.editor-actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: var(--space-2);
  padding: var(--space-4) var(--space-5);
  background: linear-gradient(180deg, transparent, rgba(0, 0, 0, 0.2));
  border-top: var(--border-hair) solid var(--color-border);
}

.editor-meta {
  display: inline-flex;
  align-items: center;
  gap: var(--space-2);
  padding-top: var(--space-3);
  border-top: 1px dashed var(--color-border);
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text-dim);
}
.em-k { color: var(--color-text-muted); }
.em-v { color: var(--color-text-2); }

/* ============ Form ============ */
.form-grid {
  display: grid;
  gap: var(--space-4);
}
.form-grid-2 { grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); }
.form-grid-3 { grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); }
.form-grid-4 { grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); }

.fld { display: flex; flex-direction: column; gap: 6px; }
.fld-full { grid-column: 1 / -1; }
.fld-check {
  flex-direction: row;
  align-items: flex-start;
  gap: var(--space-3);
  padding: var(--space-2) 0;
}
.fld-check .cb {
  margin-top: 3px;
  width: 16px;
  height: 16px;
  accent-color: var(--color-gold);
  flex-shrink: 0;
}
.cb-body { display: flex; flex-direction: column; gap: 2px; }

.fk {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-md);
  color: var(--color-text-muted);
  text-transform: uppercase;
}
.fh {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text-dim);
}
.fh-inline {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-xs);
  color: var(--color-text-dim);
  letter-spacing: var(--tracking-wide);
}
.fh-req {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-xs);
  color: var(--color-blood-hover);
  letter-spacing: var(--tracking-wide);
  margin-left: var(--space-1);
}

.in {
  width: 100%;
  padding: 10px var(--space-4);
  background: linear-gradient(180deg, rgba(0, 0, 0, 0.25), rgba(0, 0, 0, 0.1));
  border: 1px solid transparent;
  border-radius: 5px;
  outline: none;
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  color: var(--color-text);
  letter-spacing: var(--tracking-wide);
  box-shadow:
    inset 0 1px 3px rgba(0, 0, 0, 0.35),
    inset 0 0 0 1px rgba(255, 255, 255, 0.02);
  transition: border-color var(--duration-normal) var(--ease-out),
              box-shadow var(--duration-normal) var(--ease-out);
}
.in.in-mono { font-family: var(--font-mono); letter-spacing: var(--tracking-mono-sm); }
.in.in-ta { resize: vertical; min-height: 60px; }
.in.in-locked {
  color: var(--color-text-muted);
  background: rgba(0, 0, 0, 0.35);
  cursor: not-allowed;
}
.in:hover:not(:focus):not(:disabled) {
  box-shadow:
    inset 0 1px 3px rgba(0, 0, 0, 0.4),
    inset 0 0 0 1px rgba(201, 162, 74, 0.06);
}
.in:focus {
  border-color: var(--color-gold-dim);
  box-shadow:
    inset 0 1px 3px rgba(0, 0, 0, 0.4),
    inset 0 0 0 1px rgba(201, 162, 74, 0.15),
    0 0 0 3px rgba(201, 162, 74, 0.08);
}
.in::placeholder {
  color: var(--color-text-dim);
  letter-spacing: var(--tracking-wide);
}

select.in {
  appearance: none;
  background-image: url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 12 12' fill='none' stroke='%238a7a63' stroke-width='1.5'><path d='M2 4l4 4 4-4'/></svg>");
  background-repeat: no-repeat;
  background-position: right var(--space-3) center;
  background-size: 12px;
  padding-right: var(--space-8);
  cursor: pointer;
}

/* ============ Prompt fold ============ */
.prompt-fold {
  border: 1px solid var(--color-border);
  border-radius: 5px;
  overflow: hidden;
  background: linear-gradient(180deg, rgba(0, 0, 0, 0.15), transparent);
}
.prompt-fold.is-open { border-color: var(--color-gold-dim); }
.pf-head {
  width: 100%;
  display: flex;
  align-items: center;
  gap: var(--space-3);
  padding: var(--space-3) var(--space-4);
  background: transparent;
  border: none;
  cursor: pointer;
  text-align: left;
  transition: background var(--duration-fast) var(--ease-out);
}
.pf-head:hover { background: rgba(201, 162, 74, 0.04); }
.pf-icon {
  display: inline-flex;
  color: var(--color-gold);
  transition: transform var(--duration-normal) var(--ease-out);
}
.prompt-fold.is-open .pf-icon { transform: rotate(90deg); }
.pf-icon svg { width: 12px; height: 12px; }
.pf-title {
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: var(--text-sm);
  color: var(--color-text);
  letter-spacing: var(--tracking-wider);
}
.pf-hint {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text-muted);
}
.pf-note {
  margin-left: auto;
  font-family: var(--font-serif-cjk);
  font-size: var(--text-xs);
  color: var(--color-text-dim);
  letter-spacing: var(--tracking-wide);
}
.pf-body {
  padding: var(--space-3) var(--space-4) var(--space-4);
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
  border-top: 1px dashed var(--color-border);
}
.pf-actions {
  display: flex;
  align-items: center;
  gap: var(--space-3);
}

/* ============ Buttons ============ */
.btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 7px var(--space-4);
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  letter-spacing: var(--tracking-wide);
  border: 1px solid transparent;
  background: transparent;
  color: var(--color-text-2);
  cursor: pointer;
  border-radius: 5px;
  transition: transform var(--duration-fast) var(--ease-out),
              box-shadow var(--duration-fast) var(--ease-out),
              background var(--duration-fast) var(--ease-out),
              border-color var(--duration-fast) var(--ease-out),
              color var(--duration-fast) var(--ease-out);
  white-space: nowrap;
  position: relative;
}
.btn svg { width: 14px; height: 14px; transition: transform var(--duration-fast) var(--ease-out); }
.btn:not(:disabled):active { transform: translateY(0); }
.btn:disabled { opacity: 0.4; cursor: not-allowed; }
.btn-sm { padding: 6px var(--space-3); font-size: var(--text-xs); border-radius: 4px; }

.btn-primary {
  background: linear-gradient(180deg,
    color-mix(in srgb, var(--color-gold) 100%, white 8%) 0%,
    var(--color-gold) 100%);
  color: var(--color-bg);
  border-color: color-mix(in srgb, var(--color-gold) 100%, black 12%);
  box-shadow:
    inset 0 1px 0 rgba(255, 255, 255, 0.15),
    0 1px 2px rgba(0, 0, 0, 0.3),
    0 4px 10px -4px rgba(201, 162, 74, 0.4);
}
.btn-primary:hover:not(:disabled) {
  transform: translateY(-1px);
  box-shadow:
    inset 0 1px 0 rgba(255, 255, 255, 0.2),
    0 1px 2px rgba(0, 0, 0, 0.35),
    0 8px 18px -6px rgba(201, 162, 74, 0.55);
}
.btn-primary:hover:not(:disabled) svg { transform: translateX(1px); }

.btn-ghost {
  background: linear-gradient(180deg, rgba(255, 255, 255, 0.02), transparent);
  color: var(--color-text-2);
  border-color: var(--color-border);
  box-shadow:
    inset 0 1px 0 rgba(255, 255, 255, 0.02),
    0 1px 2px rgba(0, 0, 0, 0.2);
}
.btn-ghost:hover:not(:disabled) {
  color: var(--color-gold);
  border-color: var(--color-gold-dim);
  background: linear-gradient(180deg, rgba(201, 162, 74, 0.08), rgba(201, 162, 74, 0.02));
  transform: translateY(-1px);
  box-shadow:
    inset 0 1px 0 rgba(201, 162, 74, 0.08),
    0 4px 10px -4px rgba(201, 162, 74, 0.25);
}

.btn-warn {
  background: linear-gradient(180deg, rgba(165, 50, 42, 0.16), rgba(165, 50, 42, 0.05));
  color: var(--color-blood-hover);
  border-color: rgba(165, 50, 42, 0.35);
}
.btn-warn:hover:not(:disabled) {
  background: linear-gradient(180deg, rgba(165, 50, 42, 0.28), rgba(165, 50, 42, 0.1));
  border-color: rgba(165, 50, 42, 0.5);
  color: var(--color-text);
  transform: translateY(-1px);
  box-shadow: 0 6px 14px -6px rgba(165, 50, 42, 0.4);
}

/* ============ 状态占位 ============ */
.stub-loading,
.stub-err {
  padding: var(--space-14) var(--space-6);
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  color: var(--color-text-muted);
  letter-spacing: var(--tracking-widest);
  text-align: center;
}
.stub-err { color: var(--color-blood-hover); }

/* ============ 编辑抽屉 · tab 切换器 ============ */
.editor-tabs {
  display: flex;
  align-items: stretch;
  gap: 0;
  padding: 0 var(--space-8);
  border-bottom: var(--border-hair) solid var(--color-border);
  background: var(--color-surface-3);
}
.et-tab {
  position: relative;
  padding: var(--space-4) var(--space-8);
  display: inline-flex;
  flex-direction: column;
  gap: 2px;
  border: 0;
  background: transparent;
  color: var(--color-text-muted);
  font-family: var(--font-serif-cjk);
  cursor: pointer;
  transition: color var(--duration-fast) var(--ease-out),
              background var(--duration-fast) var(--ease-out);
}
.et-tab:hover:not(:disabled) { color: var(--color-text-2); background: var(--color-surface-2); }
.et-tab.is-active {
  color: var(--color-gold);
  background: var(--color-surface-2);
  box-shadow: inset 0 -2px 0 var(--color-gold);
}
.et-tab:disabled { opacity: 0.35; cursor: not-allowed; }
.et-tab-key {
  font-size: var(--text-sm);
  letter-spacing: var(--tracking-wider);
  font-weight: 500;
}
.et-tab-sub {
  font-family: var(--font-mono);
  font-size: 9px;
  letter-spacing: var(--tracking-mono-md);
  color: var(--color-text-muted);
}
.et-tab.is-active .et-tab-sub { color: var(--color-gold-dim); }
.et-tab-badge {
  position: absolute;
  top: 6px;
  right: 6px;
  min-width: 16px;
  height: 16px;
  padding: 0 5px;
  background: var(--color-blood);
  color: var(--color-text);
  border-radius: 8px;
  font-family: var(--font-mono);
  font-size: 9px;
  font-weight: 500;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}

/* ============ 图库 tab pane ============ */
.editor-body-gallery {
  display: flex;
  flex-direction: column;
  gap: var(--space-8);
}
.gal-block {
  display: flex;
  flex-direction: column;
  gap: var(--space-4);
}
.gal-block-head {
  display: flex;
  align-items: baseline;
  gap: var(--space-4);
  padding-bottom: var(--space-2);
  border-bottom: var(--border-hair) solid var(--color-border);
}
.gal-block-title {
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: var(--text-lg);
  letter-spacing: var(--tracking-wider);
  color: var(--color-text);
}
.gal-block-sub {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-md);
  color: var(--color-text-muted);
}
.gal-count { color: var(--color-gold); }

/* Selected · by use 3 行 · thumb + body + actions */
.gal-selected-list {
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
}
.gal-selected-row {
  display: grid;
  grid-template-columns: 96px minmax(0, 1fr) auto;
  gap: var(--space-5);
  align-items: center;
  padding: var(--space-3);
  background: var(--color-surface-2);
  border-bottom: var(--border-hair) solid var(--color-border);
}
.gal-selected-row[data-empty="true"] {
  background: var(--color-surface-3);
  opacity: 0.65;
}
.gal-selected-thumb {
  width: 96px;
  height: 96px;
  border: var(--border-hair) solid var(--color-border);
  background: var(--color-bg);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  overflow: hidden;
}
.gal-selected-thumb img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  object-position: center 22%;
}
.gal-empty {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-md);
  color: var(--color-text-muted);
}
.gal-selected-body { display: flex; flex-direction: column; gap: 2px; }
.gal-selected-tag {
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: var(--text-base);
  color: var(--color-text);
}
.gal-selected-hint {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text-muted);
}
.gal-selected-meta {
  margin-top: 4px;
  display: inline-flex;
  gap: var(--space-2);
  font-family: var(--font-mono);
  font-size: 10px;
  color: var(--color-text-2);
}
.gal-sep { color: var(--color-gold-dim); }
.gal-selected-actions { align-self: center; }

/* 生 · 新:form-grid-4 复用 · 加底部 actions */
.gal-gen-actions {
  display: flex;
  align-items: center;
  gap: var(--space-4);
  margin-top: var(--space-2);
}
.gal-hint {
  font-family: var(--font-mono);
  font-size: 10px;
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text-muted);
}

/* 进 · 行 · 中:每 job 一行 */
.gal-jobs-list {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
}
.gal-job-row {
  display: grid;
  grid-template-columns: 100px minmax(0, 1fr) 100px auto;
  gap: var(--space-4);
  align-items: center;
  padding: var(--space-2) var(--space-3);
  background: var(--color-surface-3);
  font-family: var(--font-mono);
  font-size: 11px;
  letter-spacing: var(--tracking-mono-sm);
}
.gal-job-status {
  display: inline-flex;
  align-items: center;
  gap: var(--space-2);
  color: var(--color-text-2);
}
.gal-job-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--color-gold);
  animation: galPulse 1.5s ease-in-out infinite;
}
.gal-job-row[data-status="pending"] .gal-job-dot { background: var(--color-text-muted); }
.gal-job-row[data-status="running"] .gal-job-dot { background: var(--color-gold); }
@keyframes galPulse {
  0%, 100% { opacity: 0.4; }
  50% { opacity: 1; }
}
.gal-job-tag { color: var(--color-text); }
.gal-job-time { color: var(--color-text-muted); text-align: right; }

/* 候 · 选 · 池:grid · 缩略图 + meta + actions */
.gal-candidates-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(160px, 1fr));
  gap: var(--space-4);
}
.gal-cand-card {
  display: flex;
  flex-direction: column;
  background: var(--color-surface-2);
  overflow: hidden;
  transition: box-shadow var(--duration-fast) var(--ease-out);
}
.gal-cand-card:hover { box-shadow: var(--mat-edge-gold-hover); }
.gal-cand-thumb {
  width: 100%;
  aspect-ratio: 1 / 1;
  background: var(--color-bg);
  overflow: hidden;
}
.gal-cand-thumb img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  object-position: center 22%;
  display: block;
}
.gal-cand-meta {
  padding: var(--space-2) var(--space-3);
  display: flex;
  flex-direction: column;
  gap: 2px;
  border-top: var(--border-hair) solid var(--color-border);
}
.gal-cand-style {
  font-family: var(--font-serif-cjk);
  font-size: var(--text-sm);
  color: var(--color-text);
}
.gal-cand-time, .gal-cand-size {
  font-family: var(--font-mono);
  font-size: 9px;
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text-muted);
}
.gal-cand-actions {
  padding: var(--space-2);
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2);
  border-top: var(--border-hair) solid var(--color-border);
  background: var(--color-surface-3);
}
.gal-cand-set { flex: 1 1 auto; }

.gal-empty-panel {
  padding: var(--space-8);
  text-align: center;
  font-family: var(--font-mono);
  font-size: 11px;
  letter-spacing: var(--tracking-mono-md);
  color: var(--color-text-muted);
  background: var(--color-surface-3);
  border: var(--border-hair) dashed var(--color-border-strong);
}

/* ============ 响应式 · 主战场 ~975 px 分屏 · role-grid 走 :style 动态列 ============ */
@media (max-width: 900px) {
  .form-grid-2, .form-grid-3, .form-grid-4 { grid-template-columns: 1fr; }
  .rc-portrait { aspect-ratio: 5 / 3; }
  .rc-emoji { font-size: 36px; }
  .panel-hint { display: none; }
}
</style>
