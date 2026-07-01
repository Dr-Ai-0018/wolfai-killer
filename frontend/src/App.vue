<script setup>
import { computed } from 'vue'
import { useRoute } from 'vue-router'

const route = useRoute()

const navItems = [
  { name: 'Home',       label: '首页',     path: '/' },
  { name: 'GameSetup',  label: '开始对局', path: '/setup' },
  { name: 'History',    label: '对局归档', path: '/history' },
  { name: 'Admin',      label: '后台',     path: '/admin' },
]

const currentRoute = computed(() => route.name)
</script>

<template>
  <div class="app-shell">
    <nav class="app-nav">
      <router-link to="/" class="brand">
        <span class="brand-mark" aria-hidden="true">
          <img src="/mark.png" alt="" />
        </span>
        <span class="brand-name">月夜狼人杀</span>
        <span class="brand-divider" aria-hidden="true"></span>
        <span class="brand-latin">MOONLIT&nbsp;INQUEST</span>
      </router-link>

      <div class="nav-pill" role="navigation">
        <router-link
          v-for="item in navItems"
          :key="item.name"
          :to="item.path"
          class="nav-item"
          :class="{ 'is-active': currentRoute === item.name || (item.name === 'History' && currentRoute === 'GameDetail') }"
        >{{ item.label }}</router-link>
      </div>

      <div class="nav-meta" aria-hidden="true">UTC +08:00</div>
    </nav>

    <main class="app-main">
      <router-view />
    </main>

    <footer class="app-footer">
      <span class="footer-rule"></span>
      <span class="footer-mark">✦</span>
      <span class="footer-text">MOONLIT · 月 夜 狼 人 杀 · MMXXVI</span>
      <span class="footer-mark">✦</span>
      <span class="footer-rule"></span>
    </footer>
  </div>
</template>

<style scoped>
.app-shell {
  min-height: 100vh;
  display: flex;
  flex-direction: column;
  background: var(--color-bg);
}

/* ============ Nav ============ */
.app-nav {
  height: 72px;
  padding: 0 var(--page-pad-x);
  border-bottom: var(--border-hair) solid var(--color-border);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-8);
  background: var(--color-bg);
  position: sticky;
  top: 0;
  z-index: var(--z-nav);
}

.brand {
  display: flex;
  align-items: center;
  gap: var(--space-4);
  color: var(--color-text);
  text-decoration: none;
}

.brand-mark {
  width: 34px;
  height: 34px;
  border: var(--border-hair) solid var(--color-gold);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  padding: 2px;
}
.brand-mark img {
  width: 100%;
  height: 100%;
  object-fit: contain;
}

.brand-name {
  font-family: var(--font-serif-cjk);
  font-weight: 500;
  font-size: var(--text-xl);
  letter-spacing: var(--tracking-wider);
  color: var(--color-text);
}

.brand-divider {
  width: 1px;
  height: 16px;
  background: var(--color-border-strong);
}

.brand-latin {
  font-family: var(--font-serif-latin);
  font-weight: 500;
  font-size: var(--text-lg);
  letter-spacing: var(--tracking-wider);
  color: var(--color-text-2);
}

/* Pill segmented nav */
.nav-pill {
  display: flex;
  align-items: center;
  border: var(--border-hair) solid var(--color-border-strong);
  font-family: var(--font-mono);
  font-size: var(--text-xs);
  letter-spacing: var(--tracking-mono-md);
}

.nav-item {
  padding: 10px 22px;
  color: var(--color-text-muted);
  text-decoration: none;
  border-right: var(--border-hair) solid var(--color-border-strong);
  transition: color var(--duration-fast) var(--ease-out),
              background var(--duration-fast) var(--ease-out);
  font-family: var(--font-serif-cjk);
  font-size: var(--text-base);
  letter-spacing: var(--tracking-wider);
}
.nav-item:last-child { border-right: none; }
.nav-item:hover { color: var(--color-text-2); }
.nav-item.is-active {
  color: var(--color-text);
  background: var(--color-surface-2);
}

.nav-meta {
  font-family: var(--font-mono);
  font-size: var(--text-xs);
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text-muted);
}

/* ============ Main ============ */
.app-main {
  flex: 1 0 auto;
  width: 100%;
}

/* ============ Footer ============ */
.app-footer {
  padding: var(--space-18) var(--page-pad-x) var(--space-12);
  display: flex;
  align-items: center;
  justify-content: center;
  gap: var(--space-5);
  color: var(--color-gold);
  font-family: var(--font-mono);
  font-size: var(--text-xs);
  letter-spacing: var(--tracking-mono-lg);
  border-top: var(--border-hair) solid var(--color-border);
}

.footer-rule {
  width: 80px;
  height: 1px;
  background: var(--color-border-strong);
}
.footer-mark { color: var(--color-gold); }
.footer-text { color: var(--color-gold); }
</style>
