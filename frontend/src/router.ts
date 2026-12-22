// SPDX-License-Identifier: GPL-3.0-only
/** The pages; everything but the login needs a logged-in browser. */
import {
  createRouter,
  createWebHistory,
  type RouteComponent,
  type RouteLocationRaw,
  type RouteRecordRaw,
  type Router,
  type RouterHistory,
} from 'vue-router'

import ControlBar from '@/components/overview/ControlBar.vue'
import { PAGES, type PageName } from '@/navigation'
import { useAuthStore } from '@/stores/auth'
import OverviewView from '@/views/OverviewView.vue'

declare module 'vue-router' {
  interface RouteMeta {
    /** Reachable without login. */
    public?: boolean
    /** Key of the page's title in the translations. */
    title?: string
  }
}

/** A page's component, loaded with the app or on demand. */
type View = RouteComponent | (() => Promise<RouteComponent>)

/** Every page's content; all but the overview load when they are first opened. */
const VIEWS: Record<PageName, View> = {
  overview: OverviewView,
  history: () => import('@/views/HistoryView.vue'),
  programs: () => import('@/views/ProgramsView.vue'),
  control: () => import('@/views/ControlSettingsView.vue'),
  scales: () => import('@/views/ScalesView.vue'),
  hardware: () => import('@/views/HardwareView.vue'),
  notifications: () => import('@/views/NotificationsView.vue'),
  system: () => import('@/views/SystemView.vue'),
  webcam: () => import('@/views/WebcamView.vue'),
  events: () => import('@/views/EventsView.vue'),
}

/** What a page shows in the top bar beside its title (wide screens only). */
const ACTIONS: Partial<Record<PageName, View>> = {
  overview: ControlBar,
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
        meta: { public: true, title: 'login.title' },
      },
      ...PAGES.map((page): RouteRecordRaw => {
        const actions = ACTIONS[page.name]
        return {
          path: page.path,
          name: page.name,
          components: { default: VIEWS[page.name], ...(actions && { actions }) },
          meta: { title: `pages.${page.name}.title` },
        }
      }),
      {
        path: '/more',
        name: 'more',
        component: () => import('@/views/MoreView.vue'),
        meta: { title: 'pages.more.title' },
      },
      {
        path: '/changelog',
        name: 'changelog',
        component: () => import('@/views/ChangelogView.vue'),
        meta: { title: 'pages.changelog.title' },
      },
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
