import { createRouter, createWebHistory } from 'vue-router'

const routes = [
  {
    path: '/',
    name: 'Home',
    component: () => import('@/views/Home.vue')
  },
  {
    path: '/setup',
    name: 'GameSetup',
    component: () => import('@/views/GameSetup.vue')
  },
  {
    // seat 可选：单真人时由 GameSetup 自动带上；多真人时 GamePlay 显示选座
    path: '/game/:gameId/:seat?',
    name: 'GamePlay',
    component: () => import('@/views/GamePlay.vue'),
    props: true
  },
  {
    path: '/history',
    name: 'History',
    component: () => import('@/views/History.vue')
  },
  {
    path: '/history/:gameId',
    name: 'GameDetail',
    component: () => import('@/views/GameDetail.vue'),
    props: true
  },
  {
    path: '/admin',
    component: () => import('@/views/Admin.vue'),
    children: [
      { path: '', redirect: '/admin/gateway' },
      { path: 'gateway',   name: 'AdminGateway',   component: () => import('@/views/admin/AdminGateway.vue') },
      { path: 'roles',     name: 'AdminRoles',     component: () => import('@/views/admin/AdminRoles.vue') },
      { path: 'tempers',   name: 'AdminTempers',   component: () => import('@/views/admin/AdminTempers.vue') },
      { path: 'tactics',   name: 'AdminTactics',   component: () => import('@/views/admin/AdminTactics.vue') },
      { path: 'rules',     name: 'AdminRules',     component: () => import('@/views/admin/AdminRules.vue') },
      { path: 'archives',  name: 'AdminArchives',  component: () => import('@/views/admin/AdminArchives.vue') },
      { path: 'telemetry', name: 'AdminTelemetry', component: () => import('@/views/admin/AdminTelemetry.vue') },
    ],
  }
]

const router = createRouter({
  history: createWebHistory(),
  routes
})

export default router
