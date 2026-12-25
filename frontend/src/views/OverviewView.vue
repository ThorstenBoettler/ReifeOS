<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!--
  The overview (mockups 1 and 3): on a wide screen the cabinet with everything at its
  place, on the phone the values, the program, the relays as tiles and the scales.
  Everything comes live over the WebSocket. On a wide screen the control bar sits in the
  top bar (router.ts, ACTIONS); on the phone it is the first line here.
-->
<script setup lang="ts">
import { computed, defineAsyncComponent } from 'vue'
import { useI18n } from 'vue-i18n'

import GoalCards from '@/components/goals/GoalCards.vue'
import CabinetGraphic from '@/components/overview/CabinetGraphic.vue'
import ControlBar from '@/components/overview/ControlBar.vue'
import MeasurementList from '@/components/overview/MeasurementList.vue'
import NoticeList from '@/components/overview/NoticeList.vue'
import OutsideNote from '@/components/overview/OutsideNote.vue'
import ProgramCard from '@/components/overview/ProgramCard.vue'
import ProgramPanel from '@/components/overview/ProgramPanel.vue'
import ReadoutCard from '@/components/overview/ReadoutCard.vue'
import RelayTiles from '@/components/overview/RelayTiles.vue'
import SetpointDialog from '@/components/overview/SetpointDialog.vue'
import { useFormat } from '@/composables/useFormat'
import { useAuthStore } from '@/stores/auth'
import { useLive } from '@/stores/live'
import { useWeightGoals } from '@/stores/weightGoals'

// the charts (uPlot) load after the rest of the page
const HistoryCharts = defineAsyncComponent(() => import('@/components/history/HistoryCharts.vue'))

const live = useLive()
const goals = useWeightGoals()
const auth = useAuthStore()
const { t } = useI18n()
const format = useFormat()

const stale = computed(() => live.state !== 'open')
const measured = computed(() => {
  const at = live.status?.measured_at
  return at ? t('overview.measured', { time: format.dayTime(at) }) : ''
})
</script>

<template>
  <div class="overview">
    <ControlBar class="phone-only" compact />
    <NoticeList :status="live.status" :connection="live.state" />

    <div class="columns">
      <div class="wide-only cabinet-column">
        <CabinetGraphic :status="live.status" :stale="stale" />
        <MeasurementList :status="live.status" beside-drawing />
        <OutsideNote :status="live.status" />
        <p v-if="measured" class="measured">{{ measured }}</p>
      </div>

      <div class="side">
        <ReadoutCard class="phone-only" :status="live.status" :stale="stale" />
        <div v-if="live.state === 'open' && auth.mayOperate" class="phone-only setpoint-button">
          <SetpointDialog />
        </div>
        <ProgramPanel class="wide-only" :status="live.status" />
        <HistoryCharts
          class="panel wide-only"
          compact
          :kinds="['temperature', 'humidity', 'relays']"
        />
        <GoalCards class="wide-only" :status="live.status" :goals="goals.goals" />
        <ProgramCard class="phone-only" :status="live.status" />
        <RelayTiles class="phone-only" :status="live.status" />
        <GoalCards class="phone-only" :status="live.status" :goals="goals.goals" />
        <MeasurementList
          class="phone-only"
          :status="live.status"
          :without-scales="goals.goals.map((goal) => goal.number)"
        />
        <OutsideNote class="phone-only" :status="live.status" />
      </div>
    </div>
  </div>
</template>

<style scoped>
.setpoint-button {
  display: grid;
}

.overview {
  display: grid;
  gap: 18px;
}

.columns {
  display: grid;
  grid-template-columns: minmax(260px, 400px) minmax(340px, 1fr);
  align-items: start;
  gap: 30px;
}

.cabinet-column {
  display: grid;
  gap: 12px;
}

.side {
  display: grid;
  gap: 18px;
}

.measured {
  color: var(--ink-3);
  font-size: 12.5px;
}

@media (width >= 900px) {
  .phone-only {
    display: none;
  }
}

@media (width < 900px) {
  .overview {
    gap: 12px;
  }

  .columns {
    display: block;
  }

  .wide-only {
    display: none;
  }

  .side {
    gap: 12px;
  }
}
</style>
