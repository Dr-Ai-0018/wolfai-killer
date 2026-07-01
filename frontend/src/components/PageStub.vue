<script setup>
defineProps({
  chapter: { type: String, required: true },   // e.g. "§ 002"
  title:   { type: String, required: true },
  sub:     { type: String, default: '此页正在重塑中,骨架落地后回到这里继续。' },
})
</script>

<template>
  <section class="stub">
    <div class="stub-inner">
      <div class="stub-chapter">{{ chapter }} · WORK IN PROGRESS</div>
      <h1 class="stub-title">{{ title }}</h1>
      <p class="stub-sub">{{ sub }}</p>
      <router-link to="/" class="stub-back">← 返回首页</router-link>
    </div>
  </section>
</template>

<style scoped>
.stub {
  min-height: calc(100vh - 72px - 200px);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: var(--space-25) var(--page-pad-x);
  border-bottom: var(--border-hair) solid var(--color-border);
}
.stub-inner {
  max-width: 640px;
  text-align: center;
}
.stub-chapter {
  font-family: var(--font-mono);
  font-size: var(--text-sm);
  letter-spacing: var(--tracking-mono-xl);
  color: var(--color-gold);
  margin-bottom: var(--space-8);
}
.stub-title {
  font-family: var(--font-serif);
  font-weight: 500;
  font-size: var(--text-5xl);
  letter-spacing: var(--tracking-wide);
  color: var(--color-text);
  margin-bottom: var(--space-8);
}
.stub-sub {
  font-family: var(--font-sans);
  font-size: var(--text-lg);
  line-height: var(--leading-loose);
  color: var(--color-text-2);
  margin-bottom: var(--space-12);
}
.stub-back {
  display: inline-block;
  padding: var(--space-4) var(--space-8);
  border: var(--border-hair) solid var(--color-border-strong);
  font-family: var(--font-serif-cjk);
  font-size: var(--text-base);
  letter-spacing: var(--tracking-wider);
  color: var(--color-text);
  transition: border-color var(--duration-fast) var(--ease-out),
              color var(--duration-fast) var(--ease-out);
}
.stub-back:hover {
  border-color: var(--color-gold);
  color: var(--color-gold);
}
</style>
