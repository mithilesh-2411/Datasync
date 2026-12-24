/* P14 — Account Settings page (docs/phase-01/05-ui-blueprint.md §P14). */

import { apiRequest } from "../api.js";
import {
  applyServerErrors,
  clearFieldError,
  createAlertBox,
  createPasswordField,
  createPasswordPolicyChecklist,
  isPasswordPolicyMet,
  showFieldError,
  startRetryCountdown,
} from "../components/form.js";
import { createBadge } from "../components/status-badge.js";
import { showToast } from "../components/toast.js";
import { formatDateOnly, roleMeta } from "../format.js";
import { clearSession, getState, setActiveOrganization, setAuthContext } from "../state.js";
import { getThemePreference, setThemePreference } from "../theme.js";
import { clear, el, icon } from "../ui.js";

export function mountSettings({ root, setDirty, onLogout }) {
  clear(root);
  const current = getState();
  const user = current.user;
  let stopCountdown = null;

  const header = el("header", { className: "ds-page-header" }, [
    el("div", { className: "ds-eyebrow" }, "Account"),
    el("h1", { id: "page-heading", tabindex: "-1" }, "Account settings"),
    el(
      "p",
      { className: "ds-page-subtitle mb-0" },
      "Manage your profile, appearance, password, and workspace memberships."
    ),
  ]);

  // --- Profile panel ---
  const profileAlert = createAlertBox();
  const fullNameInput = el("input", {
    id: "profile-full-name",
    name: "full_name",
    type: "text",
    className: "form-control",
    value: user ? user.full_name : "",
    maxlength: 150,
    required: true,
  });
  const fullNameError = el("div", { id: "profile-full-name-error", className: "ds-field-error", role: "alert" });
  fullNameError.hidden = true;

  const saveProfileBtn = el("button", { type: "submit", className: "btn ds-btn-primary", disabled: true }, "Save changes");
  const syncProfileDirty = () => {
    const latest = getState().user;
    const trimmed = fullNameInput.value.trim();
    const changed = Boolean(latest && trimmed !== latest.full_name);
    const valid = trimmed.length >= 2 && trimmed.length <= 150;
    saveProfileBtn.disabled = !(changed && valid);
    if (typeof setDirty === "function") setDirty(changed);
  };
  fullNameInput.addEventListener("input", syncProfileDirty);

  const profileForm = el(
    "form",
    {
      novalidate: true,
      on: {
        submit: async (event) => {
          event.preventDefault();
          profileAlert.hide();
          clearFieldError(fullNameInput, fullNameError);
          const trimmed = fullNameInput.value.trim();
          if (trimmed.length < 2) {
            showFieldError(fullNameInput, fullNameError, "Full name must be at least 2 characters.");
            fullNameInput.focus();
            return;
          }
          saveProfileBtn.disabled = true;
          saveProfileBtn.textContent = "Saving…";
          try {
            const updated = await apiRequest("PATCH", "/auth/me", { body: { full_name: trimmed } });
            setAuthContext(updated, { preferredOrgId: getState().activeOrganizationId });
            fullNameInput.value = updated.user.full_name;
            if (typeof setDirty === "function") setDirty(false);
            showToast("Profile updated.", { variant: "success" });
          } catch (err) {
            applyServerErrors(err, { full_name: { input: fullNameInput, errorEl: fullNameError } }, profileAlert);
          } finally {
            saveProfileBtn.textContent = "Save changes";
            syncProfileDirty();
          }
        },
      },
    },
    [
      el("div", { className: "ds-panel-body" }, [
        profileAlert.element,
        el("div", { className: "mb-3" }, [
          el("div", { className: "form-label" }, "Email address"),
          el("div", { className: "ds-mono" }, user ? user.email : "—"),
          el(
            "div",
            { className: "ds-meta mt-1" },
            "Email addresses cannot be changed in v1. Ask a Super Admin if your account must be recreated."
          ),
        ]),
        el("div", { className: "mb-3" }, [
          el("div", { className: "form-label" }, "Account type"),
          createBadge({
            label: roleMeta(user ? user.system_role : "user").label,
            tone: roleMeta(user ? user.system_role : "user").tone,
            iconName: roleMeta(user ? user.system_role : "user").icon,
          }),
          el(
            "div",
            { className: "ds-meta mt-1" },
            "Organization-level roles are listed under Memberships."
          ),
        ]),
        el("div", { className: "mb-3" }, [
          el("label", { for: "profile-full-name", className: "form-label" }, "Full name"),
          fullNameInput,
          fullNameError,
        ]),
        el("div", { className: "ds-meta" }, `Member since ${formatDateOnly(user ? user.created_at : null)}`),
      ]),
      el("div", { className: "ds-panel-footer" }, [
        el(
          "button",
          {
            type: "button",
            className: "btn ds-btn-secondary btn-sm",
            on: { click: () => onLogout && onLogout() },
          },
          [icon("box-arrow-right", "me-1"), "Sign out"]
        ),
        saveProfileBtn,
      ]),
    ]
  );

  const profilePanel = el("section", { className: "ds-panel", "aria-labelledby": "profile-heading" }, [
    el("div", { className: "ds-panel-header" }, [
      el("h2", { id: "profile-heading", className: "ds-card-heading" }, "Profile"),
    ]),
    profileForm,
  ]);

  // --- Password panel ---
  const pwdAlert = createAlertBox();
  const currentPwd = createPasswordField({
    id: "pwd-current",
    name: "current_password",
    label: "Current password",
    autocomplete: "current-password",
  });
  const checklist = createPasswordPolicyChecklist("pwd-policy-list");
  const newPwd = createPasswordField({
    id: "pwd-new",
    name: "new_password",
    label: "New password",
    autocomplete: "new-password",
    describedBy: "pwd-policy-list",
  });
  newPwd.wrapper.appendChild(checklist.element);
  newPwd.input.addEventListener("input", () => checklist.update(newPwd.input.value));

  const confirmPwd = createPasswordField({
    id: "pwd-confirm",
    name: "confirm_new_password",
    label: "Confirm new password",
    autocomplete: "new-password",
  });

  const changePwdBtn = el("button", { type: "submit", className: "btn ds-btn-primary" }, "Change password");
  const clearPasswords = () => {
    currentPwd.input.value = "";
    newPwd.input.value = "";
    confirmPwd.input.value = "";
    checklist.update("");
  };

  const pwdForm = el(
    "form",
    {
      novalidate: true,
      on: {
        submit: async (event) => {
          event.preventDefault();
          if (stopCountdown) {
            stopCountdown();
            stopCountdown = null;
          }
          pwdAlert.hide();
          clearFieldError(currentPwd.input, currentPwd.errorEl);
          clearFieldError(newPwd.input, newPwd.errorEl);
          clearFieldError(confirmPwd.input, confirmPwd.errorEl);

          const curVal = currentPwd.input.value;
          const newVal = newPwd.input.value;
          const confVal = confirmPwd.input.value;

          let firstInvalid = null;
          if (!curVal) {
            showFieldError(currentPwd.input, currentPwd.errorEl, "Enter your current password.");
            firstInvalid = firstInvalid || currentPwd.input;
          }
          if (!isPasswordPolicyMet(newVal)) {
            showFieldError(newPwd.input, newPwd.errorEl, "New password does not meet all requirements.");
            firstInvalid = firstInvalid || newPwd.input;
          } else if (newVal === curVal) {
            showFieldError(
              newPwd.input,
              newPwd.errorEl,
              "New password must be different from your current password."
            );
            firstInvalid = firstInvalid || newPwd.input;
          }
          if (newVal !== confVal) {
            showFieldError(confirmPwd.input, confirmPwd.errorEl, "Passwords do not match.");
            firstInvalid = firstInvalid || confirmPwd.input;
          }
          if (firstInvalid) {
            firstInvalid.focus();
            return;
          }

          changePwdBtn.disabled = true;
          changePwdBtn.textContent = "Changing password…";
          try {
            await apiRequest("POST", "/auth/change-password", {
              body: { current_password: curVal, new_password: newVal },
              skipUnauthorized: true,
            });
            clearPasswords();
            if (typeof setDirty === "function") setDirty(false);
            clearSession();
            window.location.assign("/login.html?reason=password_changed");
          } catch (err) {
            clearPasswords();
            if (err.status === 400 && err.code === "current_password_invalid") {
              showFieldError(currentPwd.input, currentPwd.errorEl, "Current password is incorrect.");
              currentPwd.input.focus();
            } else if (err.status === 429) {
              stopCountdown = startRetryCountdown(changePwdBtn, err.retryAfter || 60, {
                alertBox: pwdAlert,
                idleLabel: "Change password",
              });
              return;
            } else if (err.status === 401) {
              clearSession();
              window.location.assign("/login.html?reason=expired");
              return;
            } else {
              applyServerErrors(
                err,
                {
                  current_password: { input: currentPwd.input, errorEl: currentPwd.errorEl },
                  new_password: { input: newPwd.input, errorEl: newPwd.errorEl },
                },
                pwdAlert
              );
            }
            changePwdBtn.disabled = false;
            changePwdBtn.textContent = "Change password";
          }
        },
      },
    },
    [
      el("div", { className: "ds-panel-body" }, [
        pwdAlert.element,
        el("p", { className: "ds-meta mb-3" }, "Changing your password signs you out everywhere."),
        currentPwd.wrapper,
        newPwd.wrapper,
        confirmPwd.wrapper,
      ]),
      el("div", { className: "ds-panel-footer justify-content-end" }, [changePwdBtn]),
    ]
  );

  const passwordPanel = el("section", { className: "ds-panel", "aria-labelledby": "password-heading" }, [
    el("div", { className: "ds-panel-header" }, [
      el("h2", { id: "password-heading", className: "ds-card-heading" }, "Password"),
    ]),
    pwdForm,
  ]);

  // --- Appearance panel ---
  const themeButtons = [];
  const renderThemeButtons = () => {
    const activePref = getThemePreference();
    for (const item of themeButtons) {
      const selected = item.pref === activePref;
      item.btn.classList.toggle("is-selected", selected);
      item.btn.setAttribute("aria-checked", selected ? "true" : "false");
    }
  };
  for (const [pref, label, swatchClass] of [
    ["system", "System", "ds-theme-swatch-system"],
    ["light", "Light", "ds-theme-swatch-light"],
    ["dark", "Dark", "ds-theme-swatch-dark"],
  ]) {
    const btn = el(
      "button",
      {
        type: "button",
        role: "radio",
        className: "ds-theme-option",
        "aria-checked": "false",
        on: {
          click: () => {
            setThemePreference(pref);
            renderThemeButtons();
          },
        },
      },
      [el("span", { className: `ds-theme-swatch ${swatchClass}`, "aria-hidden": "true" }), label]
    );
    themeButtons.push({ pref, btn });
  }
  renderThemeButtons();

  const appearancePanel = el("section", { className: "ds-panel", "aria-labelledby": "appearance-heading" }, [
    el("div", { className: "ds-panel-header" }, [
      el("h2", { id: "appearance-heading", className: "ds-card-heading" }, "Appearance"),
    ]),
    el("div", { className: "ds-panel-body" }, [
      el("div", { role: "radiogroup", "aria-labelledby": "appearance-heading", className: "ds-theme-options" },
        themeButtons.map((t) => t.btn)
      ),
      el(
        "p",
        { className: "ds-meta mt-3 mb-0" },
        "Appearance is stored only in this browser. Reduce motion follows your operating system setting."
      ),
    ]),
  ]);

  // --- Memberships panel ---
  const membershipList = el("div", { className: "ds-membership-list" });
  const renderMemberships = () => {
    clear(membershipList);
    const st = getState();
    if (!st.memberships.length) {
      membershipList.appendChild(
        el("p", { className: "ds-meta mb-0" }, "No organization memberships found for this account.")
      );
      return;
    }
    for (const m of st.memberships) {
      const isActive = m.organization_id === st.activeOrganizationId;
      const meta = roleMeta(m.role);
      membershipList.appendChild(
        el("div", { className: "ds-membership-item" }, [
          el("div", { className: "d-flex align-items-center justify-content-between gap-2" }, [
            el("strong", {}, m.organization_name),
            isActive ? createBadge({ label: "Active", tone: "success", iconName: "check2" }) : null,
          ]),
          el("div", { className: "ds-mono ds-meta" }, m.organization_slug),
          el("div", { className: "d-flex align-items-center justify-content-between gap-2 mt-1 flex-wrap" }, [
            createBadge({ label: meta.label, tone: meta.tone, iconName: meta.icon }),
            el("div", { className: "d-flex align-items-center gap-2" }, [
              el(
                "a",
                { href: `#/organizations/${m.organization_id}`, className: "btn ds-btn-secondary btn-sm" },
                "Open"
              ),
              !isActive
                ? el(
                    "button",
                    {
                      type: "button",
                      className: "btn ds-btn-secondary btn-sm",
                      on: {
                        click: () => {
                          setActiveOrganization(m.organization_id);
                          renderMemberships();
                          showToast(`Working in ${m.organization_name}.`, { variant: "success" });
                        },
                      },
                    },
                    "Use organization"
                  )
                : null,
            ]),
          ]),
        ])
      );
    }
  };
  renderMemberships();

  const refreshBtn = el(
    "button",
    {
      type: "button",
      className: "btn ds-btn-secondary btn-sm",
      on: {
        click: async () => {
          refreshBtn.disabled = true;
          try {
            const [fresh, orgsPage] = await Promise.all([
              apiRequest("GET", "/auth/me"),
              apiRequest("GET", "/organizations", { query: { page_size: 100 } }),
            ]);
            const memberships = (orgsPage && Array.isArray(orgsPage.items) ? orgsPage.items : []).map((org) => ({
              organization_id: org.id,
              organization_name: org.name,
              organization_slug: org.slug,
              role: org.role,
            }));
            setAuthContext(
              { user: fresh.user, memberships },
              { preferredOrgId: getState().activeOrganizationId }
            );
            renderMemberships();
            showToast("Memberships refreshed.", { variant: "info" });
          } catch (err) {
            showToast(err.message || "Unable to refresh memberships.", { variant: "danger" });
          } finally {
            refreshBtn.disabled = false;
          }
        },
      },
    },
    [icon("arrow-clockwise", "me-1"), "Refresh"]
  );

  const membershipsPanel = el("section", { className: "ds-panel", "aria-labelledby": "memberships-heading" }, [
    el("div", { className: "ds-panel-header" }, [
      el("h2", { id: "memberships-heading", className: "ds-card-heading" }, "Memberships"),
      refreshBtn,
    ]),
    el("div", { className: "ds-panel-body" }, [membershipList]),
  ]);

  const grid = el("div", { className: "ds-settings-grid" }, [
    el("div", { className: "ds-settings-stack" }, [profilePanel, passwordPanel]),
    el("div", { className: "ds-settings-stack" }, [appearancePanel, membershipsPanel]),
  ]);

  root.appendChild(header);
  root.appendChild(grid);

  return () => {
    if (stopCountdown) stopCountdown();
    if (typeof setDirty === "function") setDirty(false);
  };
}
