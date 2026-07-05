import { createRouter, createWebHistory } from 'vue-router'

/* 用变量存 dynamic import 工厂,便于 prefetch 时统一触发。
 * 保留 lazy() 语义:首屏 bundle 仍不含次级路由,idle 时再取。 */
const lazy = (loader) => loader

const routes = [
  {
    path: '/',
    name: 'Home',
    component: lazy(() => import('@/views/Home.vue')),
  },
  {
    path: '/setup',
    name: 'GameSetup',
    component: lazy(() => import('@/views/GameSetup.vue')),
  },
  {
    // seat 可选:单真人时由 GameSetup 自动带上;多真人时 GamePlay 显示选座
    path: '/game/:gameId/:seat?',
    name: 'GamePlay',
    component: lazy(() => import('@/views/GamePlay.vue')),
    props: true,
  },
  {
    path: '/history',
    name: 'History',
    component: lazy(() => import('@/views/History.vue')),
  },
  {
    path: '/history/:gameId',
    name: 'GameDetail',
    component: lazy(() => import('@/views/GameDetail.vue')),
    props: true,
  },
  {
    path: '/admin',
    component: lazy(() => import('@/views/Admin.vue')),
    children: [
      { path: '', redirect: '/admin/gateway' },
      { path: 'gateway',   name: 'AdminGateway',   component: lazy(() => import('@/views/admin/AdminGateway.vue')) },
      { path: 'roles',     name: 'AdminRoles',     component: lazy(() => import('@/views/admin/AdminRoles.vue')) },
      { path: 'tempers',   name: 'AdminTempers',   component: lazy(() => import('@/views/admin/AdminTempers.vue')) },
      { path: 'tactics',   name: 'AdminTactics',   component: lazy(() => import('@/views/admin/AdminTactics.vue')) },
      { path: 'rules',     name: 'AdminRules',     component: lazy(() => import('@/views/admin/AdminRules.vue')) },
      { path: 'archives',  name: 'AdminArchives',  component: lazy(() => import('@/views/admin/AdminArchives.vue')) },
      { path: 'telemetry', name: 'AdminTelemetry', component: lazy(() => import('@/views/admin/AdminTelemetry.vue')) },
    ],
  },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
})

/**
 * prefetchRoutes · idle 阶段预取所有路由 chunk
 * -------
 * 用户从首页切"对局归档"、"后台"时,如果 chunk 未到,主区会空白一小段。
 * App 挂载后在 requestIdleCallback / setTimeout 500ms 触发一次全量预取,
 * 之后所有导航都能秒切。
 *
 * 已经 loaded 过的 chunk 会命中 module cache,再触发无成本。
 */
export function prefetchRoutes() {
  const collect = (rs) => {
    rs.forEach((r) => {
      if (typeof r.component === 'function') {
        try { r.component() } catch { /* 单个失败不影响其他 */ }
      }
      if (r.children) collect(r.children)
    })
  }
  collect(routes)
}

export default router
