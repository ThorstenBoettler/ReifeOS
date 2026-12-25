// SPDX-License-Identifier: GPL-3.0-only
/** The pages; everything but the login needs a logged-in browser. */
import {
  START_LOCATION,
  createRouter,
  createWebHistory,
  type RouteComponent,
  type RouteLocationRaw,
  type RouteRecordRaw,
  type Router,
  type RouterHistory,
} from 'vue-router'

import ControlBar from '@/components/overview/ControlBar.vue'
import { PAGES, type Page, type PageName } from '@/navigation'
import { setupPending } from '@/setup'
import { useAuthStore, type Role } from '@/stores/auth'
import OverviewView from '@/views/OverviewView.vue'

declare module 'vue-router' {
  interface RouteMeta {
    /** Reachable without login. */
    public?: boolean
    /** Shown without the bars and the menu, like the login. */
    plain?: boolean
    /** Key of the page's title in the translations. */
    title?: string
    /** The lowest role that may open it; without one everyone who is logged in. */
    role?: Role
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
  users: () => import('@/views/UsersView.vue'),
}

/** What a page shows in the top bar beside its title (wide screens only). */
const ACTIONS: Partial<Record<PageName, View>> = {
  overview: ControlBar,
}

/** Only a path on this Pi, never another site (`//evil.example`). */
export function safeNext(next: unknown): string {
  return typeof next === 'string' && next.startsWith('/') && !next.startsWith('//') ? next : '/'
}

/**
 * ``more``: pages the tests add. ``shown``: the app is on the page; the first navigation is
 * through before that, when there is nothing to scroll yet.
 */
export function makeRouter(
  history: RouterHistory = createWebHistory(),
  more: RouteRecordRaw[] = [],
  shown: Promise<void> = Promise.resolve(),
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
      ...PAGES.map((page: Page & { name: PageName }): RouteRecordRaw => {
        const actions = ACTIONS[page.name]
        return {
          path: page.path,
          name: page.name,
          components: { default: VIEWS[page.name], ...(actions && { actions }) },
          meta: { title: `pages.${page.name}.title`, ...(page.role && { role: page.role }) },
        }
      }),
      {
        path: '/more',
        name: 'more',
        component: () => import('@/views/MoreView.vue'),
        meta: { title: 'pages.more.title' },
      },
      {
        path: '/account',
        name: 'account',
        component: () => import('@/views/AccountView.vue'),
        meta: { title: 'pages.account.title' },
      },
      {
        path: '/setup',
        name: 'setup',
        component: () => import('@/views/SetupView.vue'),
        meta: { title: 'setup.title', role: 'admin', plain: true },
      },
      {
        path: '/changelog',
        name: 'changelog',
        component: () => import('@/views/ChangelogView.vue'),
        meta: { title: 'pages.changelog.title' },
      },
      {
        path: '/manual/:chapter(.*)*',
        name: 'manual',
        component: () => import('@/views/ManualView.vue'),
        meta: { title: 'pages.manual.title' },
      },
      ...more,
      { path: '/:unknown(.*)*', redirect: '/' },
    ],
    // a new page starts at its top or at the heading of the link, "back" where it was
    async scrollBehavior(to, from, saved) {
      if (from === START_LOCATION) await shown
      if (saved) return saved
      if (to.hash) return { el: to.hash, top: 16 }
      return to.path === from.path ? false : { top: 0 }
    },
  })

  router.beforeEach(async (to, from): Promise<boolean | RouteLocationRaw> => {
    const auth = useAuthStore()
    // The login asks again after a logout: whether it needs the name may have changed since.
    if (!auth.known || (to.name === 'login' && from !== START_LOCATION)) {
      try {
        await auth.refresh()
      } catch {
        // the login page says what is wrong and offers to try again
        return to.name === 'login' ? true : { name: 'login' }
      }
    }
    if (to.name === 'login') return auth.loggedIn ? safeNext(to.query.next) : true
    // a page of another role, e.g. from a bookmark
    if (auth.loggedIn && to.meta.role && !auth.may(to.meta.role)) return { path: '/' }
    // back on the hotspot of the first start, e.g. after a WLAN that did not come
    if (from === START_LOCATION && auth.loggedIn && to.name !== 'setup' && (await setupPending()))
      return { name: 'setup' }
    if (to.meta.public || auth.loggedIn) return true
    return { name: 'login', query: to.fullPath === '/' ? {} : { next: to.fullPath } }
  })
  return router
}
