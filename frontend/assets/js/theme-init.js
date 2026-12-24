/* DataSync Enterprise — Early theme bootstrapper (CSP-safe external script).
 * Loaded in <head> before stylesheets to prevent a light/dark theme flash.
 * Reads localStorage.datasync.theme ("light" | "dark" | "system"); defaults to OS preference.
 * Never throws if storage or matchMedia is unavailable.
 */
(function applyInitialTheme() {
  "use strict";
  var STORAGE_KEY = "datasync.theme";
  var theme = null;

  try {
    var stored = window.localStorage ? window.localStorage.getItem(STORAGE_KEY) : null;
    if (stored === "light" || stored === "dark") {
      theme = stored;
    }
  } catch (_err) {
    // Storage may be blocked in restricted browsing contexts.
  }

  if (!theme) {
    var prefersDark = false;
    try {
      prefersDark =
        typeof window.matchMedia === "function" &&
        window.matchMedia("(prefers-color-scheme: dark)").matches;
    } catch (_err) {
      prefersDark = false;
    }
    theme = prefersDark ? "dark" : "light";
  }

  var root = document.documentElement;
  if (root) {
    root.setAttribute("data-theme", theme);
    root.setAttribute("data-bs-theme", theme);
  }
})();
