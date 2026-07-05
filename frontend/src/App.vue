<script setup>
import { computed, ref, watch, onMounted, onBeforeUnmount, nextTick } from 'vue'
import { useRoute } from 'vue-router'
import AppToastStack from '@/components/AppToastStack.vue'
import AppConfirm from '@/components/AppConfirm.vue'
import { prefetchRoutes } from '@/router'

const route = useRoute()

const navItems = [
  { name: 'Home',       label: '首页',     path: '/' },
  { name: 'GameSetup',  label: '开始对局', path: '/setup' },
  { name: 'History',    label: '对局归档', path: '/history' },
  { name: 'Admin',      label: '后台',     path: '/admin' },
]

const currentRoute = computed(() => route.name)
/* /admin 及子路由都走独立控制台布局,不套外层叙事导航/页脚 —— 控制堂要密度,不要 hero */
const isConsole = computed(() => route.path.startsWith('/admin'))

/* 真实本地时区(此前写死 +08:00,在非中国时区机器上是假话) */
const utcLabel = (() => {
  const m = -new Date().getTimezoneOffset()
  const sign = m >= 0 ? '+' : '−'
  const abs = Math.abs(m)
  return `UTC ${sign}${String(Math.floor(abs / 60)).padStart(2, '0')}:${String(abs % 60).padStart(2, '0')}`
})()

/* ---- 滑轨指示:金线 + 菱花标滑到当前项下方 ---- */
const navWrap = ref(null)
const glider = ref({ x: 0, w: 0, o: 0 })

function updateGlider() {
  const wrap = navWrap.value
  if (!wrap) return
  const el = wrap.querySelector('.nav-item.is-active')
  if (!el) { glider.value = { ...glider.value, o: 0 }; return }
  glider.value = { x: el.offsetLeft, w: el.offsetWidth, o: 1 }
}

onMounted(() => {
  updateGlider()
  // 字体加载完成后宽度会变,重测一次
  document.fonts?.ready?.then(updateGlider)
  window.addEventListener('resize', updateGlider)

  /* 应用空闲时全量预取懒加载路由 chunk,消除切页时主区空白闪。
   * requestIdleCallback 优先 · fallback 到 setTimeout 500ms。
   * 已 loaded 的 chunk 命中 module cache,重复调用无成本。 */
  const warm = () => prefetchRoutes()
  if (typeof requestIdleCallback === 'function') requestIdleCallback(warm, { timeout: 2000 })
  else setTimeout(warm, 500)
})
onBeforeUnmount(() => window.removeEventListener('resize', updateGlider))
/* 首次加载时路由异步解析,fullPath 不会再变 —— 必须盯 name 才能等到首个激活项 */
watch(() => [route.name, route.fullPath], () => nextTick(updateGlider))
</script>

<template>
  <div class="app-shell" :class="{ 'is-console': isConsole }">
    <nav v-if="!isConsole" class="app-nav">
      <router-link to="/" class="brand">
        <span class="brand-mark" aria-hidden="true">
          <img src="/mark.png" alt="" />
        </span>
        <span class="brand-name">月夜狼人杀</span>
        <span class="brand-divider" aria-hidden="true"></span>
        <span class="brand-latin">MOONLIT&nbsp;INQUEST</span>
      </router-link>

      <div class="nav-pill" role="navigation" ref="navWrap">
        <router-link
          v-for="item in navItems"
          :key="item.name"
          :to="item.path"
          class="nav-item"
          :class="{ 'is-active': currentRoute === item.name || (item.name === 'History' && currentRoute === 'GameDetail') || (item.name === 'Admin' && route.path.startsWith('/admin')) }"
        >{{ item.label }}</router-link>
        <span
          class="nav-glider"
          aria-hidden="true"
          :style="{ transform: `translateX(${glider.x}px)`, width: glider.w + 'px', opacity: glider.o }"
        ><span class="ng-gem">✦</span></span>
      </div>

      <div class="nav-meta" aria-hidden="true">{{ utcLabel }}</div>
    </nav>

    <main class="app-main">
      <router-view v-slot="{ Component }">
        <transition name="page" mode="out-in">
          <component :is="Component" />
        </transition>
      </router-view>
    </main>

    <!-- 全局 UI 系统 · 挂 body 的 Teleport 组件 -->
    <AppToastStack />
    <AppConfirm />

    <footer v-if="!isConsole" class="app-footer">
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
  position: relative;
}

/* 全局暗噪点纹理:压掉"平板数字感",给深色底一层布面质感。
 * 注意:不能用 mix-blend-mode —— fixed 全屏层 + 混合模式会让滚动时整个
 * 视口每帧重混合,渲染器直接卡死(实测截图超时)。纯低透明度即可。 */
.app-shell::after {
  content: '';
  position: fixed;
  inset: 0;
  z-index: 2000;
  pointer-events: none;
  opacity: 0.035;
  background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='240' height='240'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='0.85' numOctaves='2' stitchTiles='stitch'/%3E%3C/filter%3E%3Crect width='100%25' height='100%25' filter='url(%23n)'/%3E%3C/svg%3E");
}

/* 控制堂不要环境叙事色 —— 顶部余晖/噪点全隐,给密度让位 */
.app-shell.is-console::before,
.app-shell.is-console::after { display: none; }

/* 顶部血月余晖:整页从上方渗入一点暖色,避免纯黑死板 */
.app-shell::before {
  content: '';
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  height: 640px;
  pointer-events: none;
  background: radial-gradient(ellipse 70% 100% at 72% -10%,
    rgba(139, 30, 26, 0.10) 0%,
    rgba(139, 30, 26, 0.04) 45%,
    transparent 70%);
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
  white-space: nowrap;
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

/* ---- 滑轨导航:去方框,金线+菱花标在导航底缘滑行 ---- */
.nav-pill {
  position: relative;
  display: flex;
  align-items: stretch;
  align-self: stretch;
}

.nav-item {
  display: inline-flex;
  align-items: center;
  white-space: nowrap;
  padding: 0 22px;
  color: var(--color-text-muted);
  text-decoration: none;
  font-family: var(--font-serif-cjk);
  font-size: var(--text-base);
  letter-spacing: var(--tracking-wider);
  transition: color var(--duration-normal) var(--ease-out);
}
.nav-item:hover { color: var(--color-text); }
.nav-item.is-active { color: var(--color-gold); }

/* 金线滑轨:压在 app-nav 底部 1px 分隔线上,像轨道被点亮一段 */
.nav-glider {
  position: absolute;
  bottom: -1px;
  left: 0;
  height: 1px;
  background: var(--color-gold);
  box-shadow: 0 0 14px rgba(201, 162, 74, 0.55);
  transition: transform var(--duration-slow) cubic-bezier(0.22, 1, 0.36, 1),
              width var(--duration-slow) cubic-bezier(0.22, 1, 0.36, 1),
              opacity var(--duration-normal) var(--ease-out);
  pointer-events: none;
}
.ng-gem {
  position: absolute;
  left: 50%;
  top: 50%;
  transform: translate(-50%, -50%);
  color: var(--color-gold);
  font-size: 9px;
  line-height: 1;
  background: var(--color-bg);
  padding: 0 5px;
  text-shadow: 0 0 8px rgba(201, 162, 74, 0.8);
}

.nav-meta {
  font-family: var(--font-mono);
  font-size: var(--text-xs);
  letter-spacing: var(--tracking-mono-sm);
  color: var(--color-text-muted);
  white-space: nowrap;
}

/* 窄窗:先丢弃装饰信息(拉丁副名、UTC),再压紧导航,保证单行不折 */
@media (max-width: 1240px) {
  .brand-latin, .brand-divider { display: none; }
  .nav-item { padding: 0 14px; }
}
@media (max-width: 900px) {
  .nav-meta { display: none; }
  .app-nav { gap: var(--space-4); }
  .nav-item { padding: 0 10px; font-size: var(--text-sm); }
}

/* ============ Main ============ */
.app-main {
  flex: 1 0 auto;
  width: 100%;
}

/* Route transition · 短暂 fade 挡住极少数首次导航时 chunk 未命中的空隙 */
.page-enter-active,
.page-leave-active {
  transition: opacity 180ms cubic-bezier(0.22, 1, 0.36, 1);
}
.page-enter-from,
.page-leave-to { opacity: 0; }
.page-enter-to,
.page-leave-from { opacity: 1; }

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
