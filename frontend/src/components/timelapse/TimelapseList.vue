<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!-- Every timelapse with its latest picture: watch it, or delete it to make space. -->
<script setup lang="ts">
import { Camera, Play, Trash2 } from '@lucide/vue'
import { ref, shallowRef } from 'vue'
import { useI18n } from 'vue-i18n'

import { api, unwrap } from '@/api/client'
import ConfirmDialog from '@/components/form/ConfirmDialog.vue'
import { useAction } from '@/components/form/useAction'
import { useFormat } from '@/composables/useFormat'
import { useAuthStore } from '@/stores/auth'

import { pictureUrl, type Timelapse, type Timelapses } from './timelapse'

defineProps<{ state: Timelapses }>()
const emit = defineEmits<{ changed: [state: Timelapses]; watch: [timelapse: Timelapse] }>()

const { t } = useI18n()
const auth = useAuthStore()
const format = useFormat()

function when(timelapse: Timelapse): string {
  const from = format.date(timelapse.started_at)
  if (timelapse.ended_at === null) return t('timelapse.since', { from })
  const to = format.date(timelapse.ended_at)
  return to === from ? from : t('timelapse.span', { from, to })
}

const extent = (timelapse: Timelapse) => ({
  pictures: t('timelapse.pictures', timelapse.pictures),
  size: format.size(timelapse.bytes),
})

const leaving = shallowRef<Timelapse | null>(null)
const asking = ref(false)
const removing = useAction()

function ask(timelapse: Timelapse): void {
  leaving.value = timelapse
  removing.outcome.value = null
  asking.value = true
}

async function remove(): Promise<void> {
  const id = leaving.value?.id
  if (id === undefined) return
  const done = await removing.run(async () => {
    const path = { timelapse_id: id }
    emit(
      'changed',
      unwrap(await api.DELETE('/api/timelapses/{timelapse_id}', { params: { path } })),
    )
  })
  if (done) asking.value = false
}
</script>

<template>
  <section class="panel" aria-labelledby="timelapses-title">
    <div class="panel-h">
      <h2 id="timelapses-title">{{ t('timelapse.list') }}</h2>
    </div>
    <p class="hint about">
      {{ t('timelapse.listAbout', { free: format.size(state.free_bytes) }) }}
    </p>
    <p v-if="!state.timelapses.length" class="hint empty" data-test="timelapses-none">
      {{ auth.mayOperate ? t('timelapse.none') : t('timelapse.noneYet') }}
    </p>
    <ul data-test="timelapses">
      <li v-for="timelapse in state.timelapses" :key="timelapse.id" data-test="timelapse">
        <div class="picture">
          <img
            v-if="timelapse.last_number"
            :src="pictureUrl(timelapse.id, timelapse.last_number)"
            alt=""
            loading="lazy"
          />
          <Camera v-else aria-hidden="true" />
        </div>
        <div class="text">
          <h3>
            {{ timelapse.name }}
            <span v-if="timelapse.ended_at === null" class="badge">{{
              t('timelapse.running')
            }}</span>
          </h3>
          <p class="hint">{{ when(timelapse) }}</p>
          <p class="hint">
            {{ extent(timelapse).pictures
            }}<template v-if="timelapse.pictures">, {{ extent(timelapse).size }}</template>
          </p>
        </div>
        <div class="buttons">
          <button
            type="button"
            class="btn"
            :disabled="!timelapse.pictures"
            :aria-label="t('timelapse.watchOf', { name: timelapse.name })"
            data-test="timelapse-watch"
            @click="emit('watch', timelapse)"
          >
            <Play aria-hidden="true" /><span class="word">{{ t('timelapse.watch') }}</span>
          </button>
          <button
            v-if="auth.mayOperate"
            type="button"
            class="btn ghost"
            :disabled="timelapse.ended_at === null"
            :aria-label="t('timelapse.deleteOf', { name: timelapse.name })"
            :title="t('timelapse.delete')"
            data-test="timelapse-delete"
            @click="ask(timelapse)"
          >
            <Trash2 aria-hidden="true" />
          </button>
        </div>
      </li>
    </ul>
    <ConfirmDialog
      v-model:open="asking"
      :title="t('timelapse.deleteTitle', { name: leaving?.name ?? '' })"
      :text="leaving ? t('timelapse.deleteText', extent(leaving)) : ''"
      :confirm="t('timelapse.deleteConfirm')"
      :icon="Trash2"
      :busy="removing.busy.value"
      :problem="removing.outcome.value?.text"
      test-id="delete-timelapse"
      @confirm="remove"
    />
  </section>
</template>

<style scoped>
.panel {
  padding-bottom: 8px;
}

.about {
  max-width: 44rem;
  margin: 4px 20px 14px;
}

.empty {
  margin: 0 20px 12px;
}

li {
  display: flex;
  align-items: center;
  gap: 12px 16px;
  padding: 12px 20px;
  border-top: 1px solid var(--line);
}

.picture {
  display: grid;
  flex: none;
  place-items: center;
  width: 84px;
  aspect-ratio: 4 / 3;
  overflow: hidden;
  border-radius: 6px;
  background: var(--surface-2);
  color: var(--ink-3);
}

.picture img {
  display: block;
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.text {
  flex: 1;
  min-width: 0;
}

h3 {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 8px;
  font-size: 15px;
  font-weight: 600;
  overflow-wrap: anywhere;
}

.badge {
  padding: 1px 8px;
  border-radius: 10px;
  background: var(--accent-soft);
  color: var(--accent);
  font-size: 12px;
  font-weight: 600;
}

.buttons {
  display: flex;
  flex: none;
  gap: 4px;
}

.buttons .btn.ghost {
  padding: 0 11px;
}

@media (width < 560px) {
  .word {
    display: none;
  }

  .buttons .btn {
    padding: 0 11px;
  }
}
</style>
