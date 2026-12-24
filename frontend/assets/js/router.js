/* Hash router with guards, dirty-leave confirmation, focus, and title management.
 * In Phase 4, the authenticated default route is #/settings.
 */

import { confirmDialog } from "./components/confirm-dialog.js";
import { mountSettings } from "./pages/settings.js";
import { clear, el } from "./ui.js";

const ROUTES = [
  { path: "/settings", title: "Account settings", mount: mountSettings },
];

export function createRouter({ contentRoot, onRouteChange, onLogout }) {
  let activeCleanup = null;
  let isDirty = false;
  let currentPath = "/settings";

  const setDirty = (flag) => {
    isDirty = Boolean(flag);
  };

  const renderNotFound = () => {
    clear(contentRoot);
    contentRoot.appendChild(
      el("section", { className: "ds-panel" }, [
        el("div", { className: "ds-state-block" }, [
          el("h1", { id: "page-heading", tabindex: "-1" }, "Page not found"),
          el("p", { className: "ds-meta mt-2" }, "The requested view is not available."),
          el("a", { href: "#/settings", className: "btn ds-btn-primary btn-sm mt-2" }, "Go to Account settings"),
        ]),
      ])
    );
    document.title = "Not found — DataSync Enterprise";
  };

  const navigateTo = async (force = false) => {
    const rawHash = window.location.hash || "#/settings";
    const path = rawHash.startsWith("#") ? rawHash.slice(1).split("?")[0] : "/settings";
    const normalized = path || "/settings";

    if (!force && isDirty && normalized !== currentPath) {
      const ok = await confirmDialog({
        title: "Discard unsaved changes?",
        message: "You have unsaved profile changes. Leaving this page will discard them.",
        confirmLabel: "Discard changes",
        danger: true,
      });
      if (!ok) {
        window.history.replaceState(null, "", `#${currentPath}`);
        return;
      }
      isDirty = false;
    }

    if (typeof activeCleanup === "function") {
      activeCleanup();
      activeCleanup = null;
    }

    if (normalized === "/") {
      window.location.hash = "#/settings";
      return;
    }

    const match = ROUTES.find((r) => r.path === normalized);
    currentPath = normalized;
    if (!match) {
      renderNotFound();
      if (typeof onRouteChange === "function") onRouteChange(normalized);
      return;
    }

    document.title = `${match.title} — DataSync Enterprise`;
    activeCleanup = match.mount({ root: contentRoot, setDirty, onLogout }) || null;
    if (typeof onRouteChange === "function") onRouteChange(normalized);

    const heading = document.getElementById("page-heading");
    if (heading && typeof heading.focus === "function") {
      heading.focus();
    }
  };

  const onHashChange = () => navigateTo(false);
  window.addEventListener("hashchange", onHashChange);

  const onBeforeUnload = (event) => {
    if (isDirty) {
      event.preventDefault();
      event.returnValue = "";
    }
  };
  window.addEventListener("beforeunload", onBeforeUnload);

  return {
    start: () => navigateTo(true),
    destroy: () => {
      window.removeEventListener("hashchange", onHashChange);
      window.removeEventListener("beforeunload", onBeforeUnload);
      if (typeof activeCleanup === "function") activeCleanup();
    },
  };
}
