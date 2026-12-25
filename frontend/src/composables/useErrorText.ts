// SPDX-License-Identifier: GPL-3.0-only
import { useI18n } from 'vue-i18n'

import { ApiError, OfflineError } from '@/api/client'

import { useServiceText } from './useServiceText'

/** What went wrong, in words for the page: the service's own text where it sent one. */
export function useErrorText(): (error: unknown) => string {
  const { t } = useI18n()
  const serviceText = useServiceText()
  return (error) => {
    if (error instanceof OfflineError) return t('errors.offline')
    if (error instanceof ApiError) return serviceText(error.message, error.english)
    return t('errors.unknown', { message: String(error) })
  }
}
