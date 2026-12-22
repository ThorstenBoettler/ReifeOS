// SPDX-License-Identifier: GPL-3.0-only
// Sets light or dark before the first paint, so a dark choice never flashes light while
// the app loads. The app keeps it up to date afterwards (src/stores/theme.ts, same key).
;(function () {
  let choice = null
  try {
    choice = localStorage.getItem('reifeos.theme')
  } catch {
    // private mode of some browsers
  }
  const dark =
    choice === 'dark' ||
    (choice !== 'light' && window.matchMedia('(prefers-color-scheme: dark)').matches)
  document.documentElement.dataset.theme = dark ? 'dark' : 'light'
})()
