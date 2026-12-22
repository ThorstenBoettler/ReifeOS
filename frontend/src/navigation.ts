// SPDX-License-Identifier: GPL-3.0-only
/** The pages: in the side bar on a wide screen, in the bottom bar and under "Mehr" on the phone. */
import {
  Bell,
  Camera,
  ChartSpline,
  Cpu,
  Gauge,
  ListChecks,
  Scale,
  Send,
  Server,
  SlidersHorizontal,
} from '@lucide/vue'
import type { Component } from 'vue'

export interface Page {
  /** Route name; its texts are under `pages.<name>`. */
  name: string
  path: string
  icon: Component
  group: 'main' | 'settings'
  /** In the bottom bar on the phone; the other pages are under "Mehr". */
  tab: boolean
}

export const PAGES = [
  { name: 'overview', path: '/', icon: Gauge, group: 'main', tab: true },
  { name: 'history', path: '/history', icon: ChartSpline, group: 'main', tab: true },
  { name: 'programs', path: '/programs', icon: ListChecks, group: 'main', tab: true },
  { name: 'scales', path: '/scales', icon: Scale, group: 'main', tab: false },
  { name: 'webcam', path: '/webcam', icon: Camera, group: 'main', tab: true },
  { name: 'events', path: '/events', icon: Bell, group: 'main', tab: false },
  {
    name: 'control',
    path: '/settings/control',
    icon: SlidersHorizontal,
    group: 'settings',
    tab: false,
  },
  {
    name: 'hardware',
    path: '/settings/hardware',
    icon: Cpu,
    group: 'settings',
    tab: false,
  },
  {
    name: 'notifications',
    path: '/settings/notifications',
    icon: Send,
    group: 'settings',
    tab: false,
  },
  {
    name: 'system',
    path: '/settings/system',
    icon: Server,
    group: 'settings',
    tab: false,
  },
] as const satisfies readonly Page[]

export type PageName = (typeof PAGES)[number]['name']

export function findPage(name: unknown): Page | undefined {
  return PAGES.find((page) => page.name === name)
}
