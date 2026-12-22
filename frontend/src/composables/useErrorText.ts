// SPDX-License-Identifier: GPL-3.0-only
import { useI18n } from 'vue-i18n'

import { ApiError, OfflineError } from '@/api/client'

/** What went wrong, in words for the page: the service's own text where it sent one. */
export function useErrorText(): (error: unknown) => string {
  const { t } = useI18n()
  return (error) => {
    if (error instanceof OfflineError) return t('errors.offline')
    if (error instanceof ApiError) return error.message
    return t('errors.unknown', { message: String(error) })
  }
}
