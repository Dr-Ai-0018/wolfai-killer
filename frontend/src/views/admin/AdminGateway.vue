<script setup>
import { ref, onMounted, inject } from 'vue'
import { adminApi } from '@/api'
import { getErrorMessage, isUnauthorizedError } from '@/adminRequests'

const raw = ref(null)
const err = ref(null)
const loading = ref(true)
const bus = inject('adminBus', null)

async function load() {
  loading.value = true
  err.value = null
  try {
    const res = await adminApi.gateway.get()
    raw.value = res.data
  } catch (e) {
    if (isUnauthorizedError(e)) bus?.handleUnauthorized?.()
    err.value = getErrorMessage(e, '接口司 · 调档失败')
  } finally {
    loading.value = false
  }
}

onMounted(load)
</script>

<template>
  <section class="arc">
    <div class="arc-head">
      <span class="ah-num">#01</span>
      <h2 class="ah-title">接 口 司</h2>
      <span class="ah-rule" aria-hidden="true"></span>
      <span class="ah-tag"><em>STUB</em> · 骨架期</span>
      <span class="ah-latin">GATEWAY</span>
    </div>

    <div class="stub-meta">
      <span class="stub-meta-k">GET</span>
      <span class="stub-meta-v">/api/admin/gateway</span>
    </div>

    <pre v-if="raw" class="stub-json">{{ JSON.stringify(raw, null, 2) }}</pre>
    <div v-else-if="loading" class="stub-loading">调 档 中 …</div>
    <div v-else-if="err" class="stub-err">✦ {{ err }}</div>
  </section>
</template>
