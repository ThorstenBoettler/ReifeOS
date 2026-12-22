// SPDX-License-Identifier: GPL-3.0-only
/** The pages; everything but the login needs a logged-in browser. */
import {
  createRouter,
  createWebHistory,
  type RouteLocationRaw,
  type RouteRecordRaw,
  type Router,
  type RouterHistory,
} from 'vue-router'

import { useAuthStore } from '@/stores/auth'
import HomeView from '@/views/HomeView.vue'

declare module 'vue-router' {
  interface RouteMeta {
    /** Reachable without login. */
    public?: boolean
  }
}

/** Only a path on this Pi, never another site (`//evil.example`). */
export function safeNext(next: unknown): string {
  return typeof next === 'string' && next.startsWith('/') && !next.startsWith('//') ? next : '/'
}

/** ``more``: pages the tests add, before the next steps bring their own. */
export function makeRouter(
  history: RouterHistory = createWebHistory(),
  more: RouteRecordRaw[] = [],
): Router {
  const router = createRouter({
    history,
    routes: [
      {
        path: '/login',
        name: 'login',
        component: () => import('@/views/LoginView.vue'),
        meta: { public: true },
      },
      { path: '/', name: 'home', component: HomeView },
      ...more,
      { path: '/:unknown(.*)*', redirect: '/' },
    ],
  })

  router.beforeEach(async (to): Promise<boolean | RouteLocationRaw> => {
    const auth = useAuthStore()
    if (!auth.known) {
      try {
        await auth.refresh()
      } catch {
        // the login page says what is wrong and offers to try again
        return to.name === 'login' ? true : { name: 'login' }
      }
    }
    if (to.name === 'login') return auth.loggedIn ? safeNext(to.query.next) : true
    if (to.meta.public || auth.loggedIn) return true
    return { name: 'login', query: to.fullPath === '/' ? {} : { next: to.fullPath } }
  })
  return router
}
