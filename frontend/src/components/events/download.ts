// SPDX-License-Identifier: GPL-3.0-only
/** Files the browser saves: made here (the log) or fetched (a webcam picture, a report). */

/** 2026-12-22-2130, for file names. */
export function stamp(date: Date = new Date()): string {
  const two = (n: number) => String(n).padStart(2, '0')
  return (
    `${date.getFullYear()}-${two(date.getMonth() + 1)}-${two(date.getDate())}-` +
    `${two(date.getHours())}${two(date.getMinutes())}`
  )
}

/** The name the service gave a file (`Content-Disposition`), if there is one. */
export function nameFrom(response: Response): string | null {
  const header = response.headers.get('content-disposition') ?? ''
  const name = /filename\*=UTF-8''([^;]+)/.exec(header) ?? /filename="([^"]+)"/.exec(header)
  return name ? decodeURIComponent(name[1]!) : null
}

/** Lets the browser save `blob` as `name`, as a click on a download link would. */
export function save(blob: Blob, name: string): void {
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = name
  document.body.append(link)
  link.click()
  link.remove()
  // the browser has taken the file once the click is handled
  setTimeout(() => URL.revokeObjectURL(url), 0)
}
