# Vendored Frontend Assets

All third-party frontend dependencies are pinned and stored locally so the UI runs
completely offline under a strict same-origin Content Security Policy (no CDN URLs,
no build step, no npm runtime).

| Package | Version | Files | License |
|---|---|---|---|
| Bootstrap | `5.3.3` | `bootstrap/bootstrap.min.css`, `bootstrap/bootstrap.bundle.min.js` | MIT (`bootstrap/LICENSE`) |
| Bootstrap Icons | `1.11.3` | `bootstrap-icons/bootstrap-icons.min.css`, `bootstrap-icons/fonts/*` | MIT (`bootstrap-icons/LICENSE`) |
| Chart.js | `4.4.8` | `chart.js/chart.umd.js` | MIT (`chart.js/LICENSE.md`) |
| Manrope (`@fontsource/manrope`) | `5.1.1` | `fonts/manrope/manrope-latin-{400,500,600,700}-normal.woff2` | OFL-1.1 (`fonts/manrope/LICENSE`) |
| JetBrains Mono (`@fontsource/jetbrains-mono`) | `5.1.1` | `fonts/jetbrains-mono/jetbrains-mono-latin-{400,500,600}-normal.woff2` | OFL-1.1 (`fonts/jetbrains-mono/LICENSE`) |

## CSP-Compatible Loading Order

Pages added in Phase 4+ must load assets strictly from same-origin paths in this order:

1. `<script src="/assets/js/theme-init.js"></script>` (classic external script in `<head>` before CSS to avoid theme flash)
2. `/assets/vendor/bootstrap/bootstrap.min.css`
3. `/assets/vendor/bootstrap-icons/bootstrap-icons.min.css`
4. `/assets/css/tokens.css`
5. `/assets/css/base.css`
6. Additional layout/component/page CSS (added in Phase 4+)
7. `/assets/vendor/bootstrap/bootstrap.bundle.min.js` and `/assets/vendor/chart.js/chart.umd.js` before the page ES module.
