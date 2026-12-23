// SPDX-License-Identifier: GPL-3.0-only
/** What the parts of the page "Timelapse" share: types, how often, how long, how big. */
import { useI18n } from 'vue-i18n'

import type { components } from '@/api/schema'

export type Timelapse = components['schemas']['TimelapseOut']
export type Timelapses = components['schemas']['TimelapsesOut']
export type Picture = components['schemas']['PictureOut']

/** Minutes between two pictures to choose from; the service takes any from 1 to 1440. */
export const INTERVALS = [5, 10, 15, 30, 60, 120, 180, 240, 360, 720, 1440] as const
/** The light relay clicks twice for every picture: more often than this wears it out. */
export const OFTEN_MIN = 15
/** Pictures a second in the film to choose from. */
export const SPEEDS = [10, 20, 30] as const
export type Speed = (typeof SPEEDS)[number]
export const DEFAULT_SPEED: Speed = 20
/** The last picture stands still this long at the end of a video. */
export const END_HOLD_S = 1.5

const DAY_S = 86_400
/** A lit picture with 640 x 480, for the estimate while there is none yet. */
const TYPICAL_BYTES = 50_000

export function pictureUrl(id: number, number: number): string {
  return `/api/timelapses/${id}/pictures/${number}`
}

/** Pictures in `days` days, with one every `minutes`. */
export function picturesIn(days: number, minutes: number): number {
  return Math.floor((days * 1440) / minutes)
}

/** How big a picture is on average, from the newest timelapse that has some. */
export function typicalBytes(timelapses: readonly Timelapse[]): number {
  const known = timelapses.find((timelapse) => timelapse.pictures > 0)
  return known ? known.bytes / known.pictures : TYPICAL_BYTES
}

/** The day of the curing, from 1, for a picture of a timelapse that began at `start`. */
export function dayOf(start: number, takenAt: number): number {
  // before the start only if the Pi's clock was wrong for a while
  return Math.max(0, Math.floor((takenAt - start) / DAY_S)) + 1
}

export function useTimelapseText() {
  const { t } = useI18n()
  return {
    /** "jede Stunde", "alle 30 Minuten" */
    interval(minutes: number): string {
      if (minutes % 60) return t('timelapse.everyMinutes', minutes)
      return t('timelapse.everyHours', minutes / 60)
    },
    /** "34 Sekunden", "1:24 Minuten" */
    length(seconds: number): string {
      const whole = Math.max(1, Math.round(seconds))
      if (whole < 90) return t('timelapse.seconds', whole)
      const rest = String(whole % 60).padStart(2, '0')
      return t('timelapse.minutes', { time: `${Math.floor(whole / 60)}:${rest}` })
    },
  }
}

/** The name of the video file, without what file systems refuse. */
export function fileName(timelapse: Timelapse, extension: string): string {
  const name = timelapse.name

    .replace(/[\\/:*?"<>|\u0000-\u001f\u007f]+/g, ' ')
    .replace(/\s+/g, ' ')
    .trim()
  const day = new Date(timelapse.started_at * 1000)
  const two = (n: number) => String(n).padStart(2, '0')
  const date = `${day.getFullYear()}-${two(day.getMonth() + 1)}-${two(day.getDate())}`
  return ['Timelapse', name, date].filter(Boolean).join(' ') + `.${extension}`
}
