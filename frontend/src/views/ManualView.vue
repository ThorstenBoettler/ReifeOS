<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  The user manual from `docs/handbuch/`: the first page with all chapters, and the chapters, in
  German or in English like the interface. It is part of the app, so it is there without
  internet, and in the window of the installed app the way back is there too.
-->
<script setup lang="ts">
import { ChevronLeft, ChevronRight } from '@lucide/vue'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { RouterLink, useRoute } from 'vue-router'

import ChapterList from '@/components/manual/ChapterList.vue'
import ChapterText from '@/components/manual/ChapterText.vue'
import { chapterOf, manualLanguage, prepareChapter, slugOf } from '@/components/manual/chapters'

defineOptions({ beforeRouteEnter: prepareChapter, beforeRouteUpdate: prepareChapter })

const route = useRoute()
const { t, locale } = useI18n()

const slug = computed(() => slugOf(route))
const language = computed(() => manualLanguage(locale.value))
const chapter = computed(() => chapterOf(slug.value, language.value))
const groups = computed(() => chapterOf('', language.value)?.groups ?? [])
const order = computed(() => groups.value.flatMap((group) => group.chapters))
const place = computed(() => order.value.findIndex((entry) => entry.slug === slug.value))
const previous = computed(() => order.value[place.value - 1])
const next = computed(() => order.value[place.value + 1])
</script>

<template>
  <div v-if="chapter" class="manual">
    <article class="panel page" data-test="manual">
      <RouterLink v-if="slug" to="/manual" class="up" data-test="manual-up">
        <ChevronLeft aria-hidden="true" />{{ t('manual.all') }}
      </RouterLink>
      <div :lang="language">
        <h2 v-if="slug" class="title">{{ chapter.title }}</h2>
        <ChapterText :key="`${language}/${slug}`" :html="chapter.html" />
      </div>
      <nav v-if="previous || next" class="pager" :aria-label="t('manual.pager')">
        <RouterLink v-if="slug && previous" :to="`/manual/${previous.slug}`" rel="prev">
          <ChevronLeft aria-hidden="true" /><span :lang="language">{{ previous.title }}</span>
        </RouterLink>
        <RouterLink v-if="next" :to="`/manual/${next.slug}`" class="next" rel="next">
          <span :lang="language">{{ next.title }}</span><ChevronRight aria-hidden="true" />
        </RouterLink>
      </nav>
    </article>
    <ChapterList class="list" :groups="groups" :lang="language" />
  </div>
</template>

<style scoped>
.manual {
  display: grid;
  grid-template-columns: minmax(0, 50rem) 15rem;
  gap: 24px;
  align-items: start;
}

.page {
  padding: 20px 28px 24px;
}

.up {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  margin: 0 0 10px -4px;
  font-size: 13.5px;
  font-weight: 550;
  text-decoration: none;
}

.title {
  margin-bottom: 14px;
  font-size: 23px;
  font-weight: 650;
  line-height: 1.2;
}

.pager {
  display: flex;
  justify-content: space-between;
  gap: 16px;
  margin-top: 30px;
  padding-top: 16px;
  border-top: 1px solid var(--line);
  font-weight: 550;
}

.pager a {
  display: flex;
  align-items: center;
  gap: 4px;
  min-height: 32px;
  text-decoration: none;
}

.next {
  margin-left: auto;
  text-align: right;
}

@media (width < 1200px) {
  .manual {
    grid-template-columns: minmax(0, 50rem);
  }

  .list {
    display: none;
  }
}

@media (width < 900px) {
  .page {
    padding: 16px 16px 20px;
  }
}
</style>
