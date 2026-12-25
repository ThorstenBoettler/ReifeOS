<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  The frame around every page after the login: on a wide screen the side bar of the
  mockup, on the phone a bar at the top and the five tabs at the bottom.
-->
<script setup lang="ts">
import { Bell, BookOpen, CircleUser, Cpu, LayoutGrid, LogOut, Tag } from '@lucide/vue'
import { computed, onMounted, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { RouterLink, RouterView, useRoute } from 'vue-router'

import AppLogo from '@/components/AppLogo.vue'
import DemoBanner from '@/components/DemoBanner.vue'
import LanguageSwitch from '@/components/LanguageSwitch.vue'
import ThemeSwitch from '@/components/ThemeSwitch.vue'
import { useHardwareName } from '@/composables/useHardwareName'
import { useLogout } from '@/composables/useLogout'
import { pagesFor } from '@/navigation'
import { useAuthStore } from '@/stores/auth'
import { useSystemStore } from '@/stores/system'

const route = useRoute()
const { t } = useI18n()
const system = useSystemStore()
const auth = useAuthStore()
const hardware = useHardwareName()
const logout = useLogout()

const pages = computed(() => pagesFor(auth.may))
const main = computed(() => pages.value.filter((page) => page.group === 'main'))
const settings = computed(() => pages.value.filter((page) => page.group === 'settings'))
const tabs = computed(() => pages.value.filter((page) => page.tab))

const title = computed(() => (route.meta.title ? t(route.meta.title) : ''))
const onOverview = computed(() => route.name === 'overview')
/** "Mehr" is the active tab for every page that has no tab of its own. */
const underMore = computed(() => !tabs.value.some((page) => page.name === route.name))

onMounted(() => void system.load())

// Switched to the simulated cabinet or back, here or in another browser: what the pages have
// loaded is about the other one.
watch(
  () => system.info && `${system.info.hardware} ${system.demo}`,
  (_, before) => {
    if (before) window.location.reload()
  },
)
</script>

<template>
  <div class="shell">
    <a class="skip btn" href="#content">{{ t('shell.skip') }}</a>

    <nav class="side" :aria-label="t('shell.navigation')">
      <RouterLink to="/" class="brand">
        <AppLogo />
        <span class="wordmark">{{ t('app.name') }}</span>
      </RouterLink>
      <ul>
        <li v-for="page in main" :key="page.name">
          <RouterLink :to="page.path" class="link" exact-active-class="active">
            <component :is="page.icon" aria-hidden="true" />
            {{ t(`pages.${page.name}.title`) }}
          </RouterLink>
        </li>
      </ul>
      <p v-if="settings.length" id="nav-settings" class="group">{{ t('shell.settings') }}</p>
      <ul v-if="settings.length" aria-labelledby="nav-settings">
        <li v-for="page in settings" :key="page.name">
          <RouterLink :to="page.path" class="link" exact-active-class="active">
            <component :is="page.icon" aria-hidden="true" />
            {{ t(`pages.${page.name}.title`) }}
          </RouterLink>
        </li>
      </ul>
      <div class="foot">
        <div class="switches">
          <ThemeSwitch />
          <LanguageSwitch />
        </div>
        <RouterLink
          v-if="auth.user"
          to="/account"
          class="row account"
          data-test="account-line"
          :title="t('pages.account.title')"
        >
          <CircleUser aria-hidden="true" />
          <span class="who">{{ auth.user.name }}</span>
          <span>{{ t(`roles.${auth.user.role}.name`) }}</span>
        </RouterLink>
        <RouterLink to="/manual" class="row manual" data-test="manual-line">
          <BookOpen aria-hidden="true" />
          <span>{{ t('pages.manual.title') }}</span>
        </RouterLink>
        <template v-if="system.info">
          <p class="row" data-test="hardware-name">
            <Cpu aria-hidden="true" />
            <span>{{ hardware }}</span>
          </p>
          <RouterLink
            to="/changelog"
            class="row version"
            data-test="version-line"
            :title="t('pages.changelog.title')"
          >
            <Tag aria-hidden="true" />
            <span>{{ t('shell.version', { version: system.info.version }) }}</span>
          </RouterLink>
        </template>
        <button type="button" class="row logout" @click="logout">
          <LogOut aria-hidden="true" />
          {{ t('shell.logout') }}
        </button>
      </div>
    </nav>

    <div class="main">
      <DemoBanner v-if="system.demo" />
      <header class="topbar">
        <h1>{{ title }}</h1>
        <!-- a page's own status and buttons (named view "actions" of its route) -->
        <RouterView name="actions" class="actions" />
      </header>

      <header class="appbar">
        <h1 v-if="onOverview" class="appbar-brand">
          <AppLogo />
          <span class="wordmark">{{ t('app.name') }}</span>
        </h1>
        <h1 v-else class="appbar-title">{{ title }}</h1>
        <RouterLink
          v-if="route.name !== 'events'"
          to="/events"
          class="round"
          :aria-label="t('pages.events.title')"
        >
          <Bell aria-hidden="true" />
        </RouterLink>
      </header>

      <main id="content" tabindex="-1">
        <slot />
      </main>
    </div>

    <nav class="tabs" :aria-label="t('shell.tabs')">
      <RouterLink
        v-for="page in tabs"
        :key="page.name"
        :to="page.path"
        class="tab"
        exact-active-class="active"
      >
        <component :is="page.icon" aria-hidden="true" />
        <span>{{ t(`pages.${page.name}.short`) }}</span>
      </RouterLink>
      <RouterLink v-slot="{ href, navigate }" to="/more" custom>
        <a
          :href="href"
          class="tab"
          :class="{ active: underMore }"
          :aria-current="underMore ? 'page' : undefined"
          @click="navigate"
        >
          <LayoutGrid aria-hidden="true" />
          <span>{{ t('pages.more.short') }}</span>
        </a>
      </RouterLink>
    </nav>
  </div>
</template>

<style scoped>
.skip {
  position: fixed;
  top: 8px;
  left: 8px;
  z-index: 10;
  transform: translateY(-200%);
}

.skip:focus {
  transform: none;
}

/* Wide screen: the side bar of the mockup */
.shell {
  display: grid;
  grid-template-columns: var(--nav-width) minmax(0, 1fr);
  min-height: 100dvh;
}

.side {
  position: sticky;
  top: 0;
  display: flex;
  flex-direction: column;
  height: 100dvh;
  overflow-y: auto;
  padding: 22px 14px 18px;
  border-right: 1px solid var(--line);
}

.brand {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 0 10px 26px;
  color: var(--ink);
  text-decoration: none;
}

.brand .wordmark {
  font-size: 22px;
}

.link {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 9px 12px;
  border-radius: var(--radius);
  color: var(--ink-2);
  font-size: 14.5px;
  font-weight: 500;
  text-decoration: none;
}

.link .lucide {
  color: var(--ink-3);
}

.link:hover {
  background: var(--surface-2);
  color: var(--ink);
}

.link.active {
  background: var(--surface);
  color: var(--ink);
  font-weight: 600;
  box-shadow: inset 3px 0 0 var(--accent);
}

.link.active .lucide {
  color: var(--accent);
}

.group {
  margin-top: 18px;
  padding: 0 12px 6px;
  font-size: 12px;
  color: var(--ink-2);
}

.foot {
  display: grid;
  gap: 8px;
  margin-top: auto;
  padding: 14px 12px 0;
  border-top: 1px solid var(--line);
  font-size: 12.5px;
  color: var(--ink-2);
}

.foot .row {
  display: flex;
  align-items: center;
  gap: 8px;
}

.switches {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.manual,
.version,
.account {
  color: inherit;
  text-decoration: none;
}

.manual:hover span,
.version:hover span,
.account:hover .who {
  text-decoration: underline;
}

.who {
  overflow: hidden;
  color: var(--ink);
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.foot .row .lucide {
  width: 15px;
  height: 15px;
  color: var(--ink-3);
}

.logout {
  padding: 0;
  border: 0;
  background: none;
  color: inherit;
  font: inherit;
  cursor: pointer;
}

.logout:hover {
  color: var(--ink);
}

.topbar {
  display: flex;
  align-items: center;
  gap: 16px;
  padding: 20px 32px 16px;
}

.actions {
  flex: 1;
  min-width: 0;
}

.topbar h1 {
  font-size: 26px;
  font-weight: 650;
  font-stretch: 108%;
  letter-spacing: -0.01em;
  line-height: 1.1;
}

main {
  padding: 4px 32px 28px;
}

main:focus {
  outline: none;
}

.appbar,
.tabs {
  display: none;
}

/* Phone: bar at the top, tabs at the bottom (mockup 3) */
@media (width < 900px) {
  .shell {
    display: block;
  }

  .side,
  .topbar {
    display: none;
  }

  .appbar {
    display: flex;
    align-items: center;
    gap: 10px;
    padding: max(12px, env(safe-area-inset-top)) 20px 10px;
  }

  /* the banner of the demo mode above it keeps clear of the notch */
  .demo ~ .appbar {
    padding-top: 12px;
  }

  .appbar h1 {
    flex: 1;
    min-width: 0;
    font-size: 19px;
    font-weight: 650;
    line-height: 1.2;
  }

  .appbar-brand {
    display: flex;
    align-items: center;
    gap: 10px;
  }

  .appbar-brand .logo {
    width: 18px;
    height: 26px;
  }

  .appbar-brand .wordmark {
    font-weight: 700;
  }

  .round {
    display: grid;
    place-items: center;
    width: 38px;
    height: 38px;
    border-radius: 50%;
    background: var(--surface);
    color: var(--ink);
  }

  main {
    padding: 0 16px calc(84px + env(safe-area-inset-bottom));
  }

  .tabs {
    position: fixed;
    inset: auto 0 0;
    z-index: 5;
    display: grid;
    grid-template-columns: repeat(5, minmax(0, 1fr));
    padding: 8px 8px max(10px, env(safe-area-inset-bottom));
    border-top: 1px solid var(--line);
    background: var(--surface);
  }

  .tab {
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 3px;
    padding: 2px 0;
    border-radius: var(--radius);
    color: var(--ink-2);
    font-size: 11px;
    font-weight: 550;
    text-decoration: none;
  }

  /* an uploaded language may have longer words */
  .tab span {
    overflow: hidden;
    max-width: 100%;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .tab .lucide {
    width: 22px;
    height: 22px;
    color: var(--ink-3);
  }

  .tab.active,
  .tab.active .lucide {
    color: var(--accent);
  }
}
</style>
