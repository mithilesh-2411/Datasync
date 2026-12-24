/* DataSync Enterprise — Application entrypoint for login, register, and index. */

import { apiRequest, setUnauthorizedHandler } from "./api.js";
import { showToast } from "./components/toast.js";
import { mountLogin } from "./pages/login.js";
import { mountRegister } from "./pages/register.js";
import { createRouter } from "./router.js";
import { clearSession, getActiveOrganization, getState, setAuthContext, subscribe } from "./state.js";
import { getResolvedTheme, initThemeListener, toggleThemeLightDark } from "./theme.js";
import { clear, el, icon, initialsForName } from "./ui.js";

function redirectToLogin(reason = "") {
  clearSession();
  const params = new URLSearchParams();
  if (reason) params.set("reason", reason);
  if (window.location.pathname.endsWith("/index.html") && window.location.hash.startsWith("#/")) {
    params.set("returnTo", window.location.hash);
  }
  const qs = params.toString();
  window.location.assign(qs ? `/login.html?${qs}` : "/login.html");
}

function mountAuthenticatedShell(shellRoot) {
  clear(shellRoot);
  let mobileOpen = false;

  const backdrop = el("div", { className: "ds-rail-backdrop" });
  const railName = el("div", { className: "ds-rail-user-name" });
  const railEmail = el("div", { className: "ds-rail-user-email" });
  const workspaceLabel = el("div", { className: "ds-workspace-label" });
  const avatarInitials = el("span", { className: "ds-avatar-initials" });
  const avatarName = el("span", { className: "d-none d-sm-inline" });

  const settingsLink = el(
    "a",
    { href: "#/settings", className: "ds-rail-link is-active" },
    [icon("person-gear"), el("span", {}, "Account settings")]
  );

  const rail = el("aside", { className: "ds-rail", "aria-label": "Primary navigation" }, [
    el("a", { href: "#/settings", className: "ds-rail-brand" }, [
      el("img", { src: "/assets/img/brand-mark.svg", alt: "", width: 28, height: 28 }),
      el("span", {}, "DataSync Enterprise"),
    ]),
    el("nav", { className: "ds-rail-nav" }, [
      el("div", { className: "ds-rail-section-label" }, "Account"),
      settingsLink,
    ]),
    el("div", { className: "ds-rail-footer" }, [railName, railEmail]),
  ]);

  const setMobileOpen = (open) => {
    mobileOpen = open;
    rail.classList.toggle("is-open", open);
    backdrop.classList.toggle("is-open", open);
  };
  backdrop.addEventListener("click", () => setMobileOpen(false));

  const themeBtn = el(
    "button",
    {
      type: "button",
      className: "btn ds-btn-secondary btn-sm",
      "aria-label": "Toggle color theme",
      on: {
        click: () => {
          toggleThemeLightDark();
          updateThemeButton();
        },
      },
    },
    []
  );
  const updateThemeButton = () => {
    const isDark = getResolvedTheme() === "dark";
    clear(themeBtn);
    themeBtn.appendChild(icon(isDark ? "sun" : "moon-stars"));
    themeBtn.setAttribute("aria-pressed", isDark ? "true" : "false");
    themeBtn.setAttribute("aria-label", isDark ? "Switch to light theme" : "Switch to dark theme");
  };
  updateThemeButton();
  window.addEventListener("datasync:themechange", updateThemeButton);

  const performLogout = async () => {
    try {
      await apiRequest("POST", "/auth/logout", { skipUnauthorized: true });
      clearSession();
      window.location.assign("/login.html");
    } catch (err) {
      showToast(err.message || "Could not sign out. Please try again.", { variant: "danger" });
    }
  };

  const userDropdown = el("div", { className: "dropdown" }, [
    el(
      "button",
      {
        type: "button",
        className: "ds-avatar-btn dropdown-toggle",
        "data-bs-toggle": "dropdown",
        "aria-expanded": "false",
      },
      [avatarInitials, avatarName]
    ),
    el("ul", { className: "dropdown-menu dropdown-menu-end" }, [
      el("li", {}, [
        el("a", { className: "dropdown-item", href: "#/settings" }, [
          icon("person-gear", "me-2"),
          "Account settings",
        ]),
      ]),
      el("li", {}, [el("hr", { className: "dropdown-divider" })]),
      el("li", {}, [
        el(
          "button",
          {
            type: "button",
            className: "dropdown-item",
            on: { click: performLogout },
          },
          [icon("box-arrow-right", "me-2"), "Sign out"]
        ),
      ]),
    ]),
  ]);

  const topbar = el("header", { className: "ds-topbar" }, [
    el("div", { className: "ds-topbar-left" }, [
      el(
        "button",
        {
          type: "button",
          className: "btn ds-btn-secondary btn-sm ds-mobile-nav-btn",
          "aria-label": "Open navigation menu",
          on: { click: () => setMobileOpen(!mobileOpen) },
        },
        [icon("list")]
      ),
      workspaceLabel,
    ]),
    el("div", { className: "ds-topbar-right" }, [themeBtn, userDropdown]),
  ]);

  const mainContent = el("main", { id: "main-content", className: "ds-content" });
  const mainColumn = el("div", { className: "ds-main-column" }, [topbar, mainContent]);

  shellRoot.appendChild(backdrop);
  shellRoot.appendChild(rail);
  shellRoot.appendChild(mainColumn);

  const syncIdentity = (st) => {
    if (!st.user) return;
    railName.textContent = st.user.full_name;
    railEmail.textContent = st.user.email;
    avatarInitials.textContent = initialsForName(st.user.full_name);
    avatarName.textContent = st.user.full_name;
    const activeOrg = getActiveOrganization();
    workspaceLabel.textContent = activeOrg
      ? activeOrg.organization_name
      : st.user.system_role === "super_admin"
      ? "Platform Administration"
      : "No workspace";
  };
  syncIdentity(getState());
  const unsubscribe = subscribe(syncIdentity);

  const router = createRouter({
    contentRoot: mainContent,
    onRouteChange: (path) => {
      settingsLink.classList.toggle("is-active", path === "/settings");
      setMobileOpen(false);
    },
    onLogout: performLogout,
  });
  router.start();

  return () => {
    unsubscribe();
    router.destroy();
    window.removeEventListener("datasync:themechange", updateThemeButton);
  };
}

async function init() {
  initThemeListener();
  const page = document.body.dataset.page || "";

  if (page === "login" || page === "register") {
    // Redirect already-authenticated visitors into the workspace.
    try {
      const existing = await apiRequest("GET", "/auth/me", { skipUnauthorized: true });
      if (existing && existing.user) {
        window.location.replace("/index.html#/settings");
        return;
      }
    } catch (_err) {
      // Expected when signed out.
    }
    const root = document.getElementById("main-content");
    if (page === "login") mountLogin(root);
    else mountRegister(root);
    return;
  }

  setUnauthorizedHandler(() => redirectToLogin("expired"));
  const shellRoot = document.getElementById("app-shell");
  try {
    const authCtx = await apiRequest("GET", "/auth/me", { skipUnauthorized: true });
    setAuthContext(authCtx);
    mountAuthenticatedShell(shellRoot);
  } catch (err) {
    if (err.status === 401) {
      redirectToLogin("expired");
    } else {
      clear(shellRoot);
      shellRoot.appendChild(
        el("main", { className: "ds-auth-main w-100" }, [
          el("section", { className: "ds-auth-card", role: "alert" }, [
            el("h1", { className: "mb-2" }, "Unable to start workspace"),
            el("p", { className: "ds-meta mb-3" }, err.message || "Please try again."),
            el("button", { type: "button", className: "btn ds-btn-primary", on: { click: () => window.location.reload() } }, "Retry"),
          ]),
        ])
      );
    }
  }
}

document.addEventListener("DOMContentLoaded", init);
