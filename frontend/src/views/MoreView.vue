<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!-- "Mehr" on the phone: the pages without a tab, the light or dark switch and the logout. -->
<script setup lang="ts">
import { ChevronRight, LogOut } from '@lucide/vue'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { RouterLink } from 'vue-router'

import LanguageSwitch from '@/components/LanguageSwitch.vue'
import ThemeSwitch from '@/components/ThemeSwitch.vue'
import { useLogout } from '@/composables/useLogout'
import { pagesFor } from '@/navigation'
import { useAuthStore } from '@/stores/auth'

const { t } = useI18n()
const logout = useLogout()
const auth = useAuthStore()
const groups = computed(() => {
  const pages = pagesFor(auth.may)
  return [
    { key: 'main', title: '', pages: pages.filter((page) => page.group === 'main' && !page.tab) },
    {
      key: 'settings',
      title: 'shell.settings',
      pages: pages.filter((page) => page.group === 'settings'),
    },
  ].filter((group) => group.pages.length > 0)
})
</script>

<template>
  <div class="more">
    <section v-for="group in groups" :key="group.key">
      <h2 v-if="group.title" class="heading">{{ t(group.title) }}</h2>
      <ul class="panel list">
        <li v-for="page in group.pages" :key="page.name">
          <RouterLink :to="page.path" class="entry">
            <component :is="page.icon" aria-hidden="true" />
            <span>{{ t(`pages.${page.name}.title`) }}</span>
            <ChevronRight class="chevron" aria-hidden="true" />
          </RouterLink>
        </li>
      </ul>
    </section>

    <section>
      <h2 class="heading">{{ t('theme.label') }}</h2>
      <ThemeSwitch labelled />
    </section>

    <section>
      <h2 class="heading">{{ t('language.label') }}</h2>
      <LanguageSwitch labelled />
    </section>

    <RouterLink to="/manual" class="panel news" data-test="more-manual">
      <span>{{ t('pages.manual.title') }}</span>
      <ChevronRight class="chevron" aria-hidden="true" />
    </RouterLink>

    <RouterLink to="/changelog" class="panel news" data-test="more-changelog">
      <span>{{ t('pages.changelog.title') }}</span>
      <ChevronRight class="chevron" aria-hidden="true" />
    </RouterLink>

    <RouterLink v-if="auth.user" to="/account" class="panel news" data-test="more-account">
      <span>
        {{ t('pages.account.title') }}
        <span class="hint who">
          {{ auth.user.name }}, {{ t(`roles.${auth.user.role}.name`) }}
        </span>
      </span>
      <ChevronRight class="chevron" aria-hidden="true" />
    </RouterLink>

    <button type="button" class="btn logout" @click="logout">
      <LogOut aria-hidden="true" />
      {{ t('shell.logout') }}
    </button>
  </div>
</template>

<style scoped>
.more {
  display: grid;
  gap: 20px;
  max-width: 32rem;
}

.heading {
  padding: 0 4px 8px;
  font-size: 13px;
  font-weight: 600;
  color: var(--ink-2);
}

.list {
  overflow: hidden;
}

.list li + li {
  border-top: 1px solid var(--line);
}

.entry {
  display: flex;
  align-items: center;
  gap: 14px;
  min-height: 52px;
  padding: 0 16px;
  color: var(--ink);
  font-size: 15px;
  font-weight: 550;
  text-decoration: none;
}

.entry:hover {
  background: var(--surface-2);
  color: var(--ink);
}

.entry .lucide {
  color: var(--ink-3);
}

.entry span {
  flex: 1;
}

.news {
  display: flex;
  align-items: center;
  min-height: 52px;
  padding: 0 16px;
  color: var(--ink);
  font-size: 15px;
  font-weight: 550;
  text-decoration: none;
}

.news > span {
  flex: 1;
  min-width: 0;
  padding: 8px 0;
}

.who {
  display: block;
  overflow: hidden;
  font-weight: 450;
  text-overflow: ellipsis;
}

.news .lucide {
  color: var(--ink-3);
}

.logout {
  height: 46px;
}
</style>
