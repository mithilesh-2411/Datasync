/* Theme manager supporting System (default), Light, and Dark preferences. */

const STORAGE_KEY = "datasync.theme";
let mediaQuery = null;

function systemPrefersDark() {
  try {
    return (
      typeof window.matchMedia === "function" &&
      window.matchMedia("(prefers-color-scheme: dark)").matches
    );
  } catch (_err) {
    return false;
  }
}

export function getThemePreference() {
  try {
    const stored = window.localStorage ? window.localStorage.getItem(STORAGE_KEY) : null;
    if (stored === "light" || stored === "dark") return stored;
  } catch (_err) {
    // Ignore storage access errors.
  }
  return "system";
}

export function getResolvedTheme(pref = getThemePreference()) {
  if (pref === "light" || pref === "dark") return pref;
  return systemPrefersDark() ? "dark" : "light";
}

function applyResolved(resolved) {
  const root = document.documentElement;
  root.setAttribute("data-theme", resolved);
  root.setAttribute("data-bs-theme", resolved);
  window.dispatchEvent(new CustomEvent("datasync:themechange", { detail: { theme: resolved } }));
}

export function setThemePreference(pref) {
  const normalized = pref === "light" || pref === "dark" ? pref : "system";
  try {
    if (window.localStorage) {
      if (normalized === "system") {
        window.localStorage.removeItem(STORAGE_KEY);
      } else {
        window.localStorage.setItem(STORAGE_KEY, normalized);
      }
    }
  } catch (_err) {
    // Ignore storage errors.
  }
  applyResolved(getResolvedTheme(normalized));
  return normalized;
}

export function toggleThemeLightDark() {
  const current = getResolvedTheme();
  return setThemePreference(current === "dark" ? "light" : "dark");
}

export function initThemeListener() {
  if (mediaQuery || typeof window.matchMedia !== "function") return;
  try {
    mediaQuery = window.matchMedia("(prefers-color-scheme: dark)");
    const handler = () => {
      if (getThemePreference() === "system") {
        applyResolved(getResolvedTheme("system"));
      }
    };
    if (typeof mediaQuery.addEventListener === "function") {
      mediaQuery.addEventListener("change", handler);
    }
  } catch (_err) {
    mediaQuery = null;
  }
}
