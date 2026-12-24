/* Reusable form helpers: field errors, password toggles, policy checklist, countdowns. */

import { clear, el, icon } from "../ui.js";

export function evaluatePasswordPolicy(password) {
  const value = String(password || "");
  return [
    { key: "length", label: "12–128 characters", met: value.length >= 12 && value.length <= 128 },
    { key: "upper", label: "At least one uppercase letter", met: /[A-Z]/.test(value) },
    { key: "lower", label: "At least one lowercase letter", met: /[a-z]/.test(value) },
    { key: "digit", label: "At least one number", met: /[0-9]/.test(value) },
    { key: "special", label: "At least one special character", met: /[^A-Za-z0-9\s]/.test(value) },
  ];
}

export function isPasswordPolicyMet(password) {
  return evaluatePasswordPolicy(password).every((rule) => rule.met);
}

export function createPasswordPolicyChecklist(id) {
  const listEl = el("ul", { id, className: "ds-policy-list", "aria-live": "polite" });

  const update = (password) => {
    clear(listEl);
    for (const rule of evaluatePasswordPolicy(password)) {
      listEl.appendChild(
        el("li", { className: `ds-policy-item ${rule.met ? "is-met" : ""}` }, [
          icon(rule.met ? "check-circle-fill" : "circle"),
          el("span", {}, rule.label),
        ])
      );
    }
  };

  update("");
  return { element: listEl, update };
}

export function createPasswordField({
  id,
  name,
  label,
  autocomplete = "current-password",
  maxlength = 128,
  required = true,
  describedBy = "",
}) {
  const input = el("input", {
    id,
    name,
    type: "password",
    className: "form-control",
    autocomplete,
    maxlength,
    required,
    "aria-describedby": describedBy || undefined,
  });

  const toggleBtn = el(
    "button",
    {
      type: "button",
      className: "ds-password-toggle",
      "aria-label": "Show password",
      "aria-pressed": "false",
      on: {
        click: () => {
          const showing = input.type === "text";
          input.type = showing ? "password" : "text";
          toggleBtn.setAttribute("aria-pressed", showing ? "false" : "true");
          toggleBtn.setAttribute("aria-label", showing ? "Show password" : "Hide password");
          clear(toggleBtn);
          toggleBtn.appendChild(icon(showing ? "eye" : "eye-slash"));
        },
      },
    },
    [icon("eye")]
  );

  const errorEl = el("div", { id: `${id}-error`, className: "ds-field-error", role: "alert" });
  errorEl.hidden = true;

  const wrapper = el("div", { className: "mb-3" }, [
    el("label", { for: id, className: "form-label" }, label),
    el("div", { className: "ds-input-group-password" }, [input, toggleBtn]),
    errorEl,
  ]);

  return { wrapper, input, errorEl, toggleBtn };
}

export function showFieldError(input, errorEl, message) {
  if (input) input.setAttribute("aria-invalid", "true");
  if (errorEl) {
    errorEl.textContent = message;
    errorEl.hidden = false;
  }
}

export function clearFieldError(input, errorEl) {
  if (input) input.removeAttribute("aria-invalid");
  if (errorEl) {
    errorEl.textContent = "";
    errorEl.hidden = true;
  }
}

export function createAlertBox() {
  const box = el("div", { className: "ds-alert ds-alert-danger mb-3", role: "alert" });
  box.hidden = true;

  const show = (message, { variant = "danger", requestId = "", extra = null } = {}) => {
    clear(box);
    box.className = `ds-alert ds-alert-${variant} mb-3`;
    const iconName =
      variant === "info" ? "info-circle" : variant === "success" ? "check-circle" : "exclamation-triangle";
    const bodyChildren = [el("div", {}, message)];
    if (requestId) {
      bodyChildren.push(el("div", { className: "ds-mono ds-meta mt-1" }, `Request ID: ${requestId}`));
    }
    if (extra) bodyChildren.push(extra);
    box.appendChild(icon(iconName, "mt-1"));
    box.appendChild(el("div", {}, bodyChildren));
    box.hidden = false;
  };

  const hide = () => {
    clear(box);
    box.hidden = true;
  };

  return { element: box, show, hide };
}

export function applyServerErrors(error, fieldMap, alertBox) {
  let firstInvalidInput = null;
  let matchedAny = false;

  if (error && Array.isArray(error.details)) {
    for (const detail of error.details) {
      const target = fieldMap[detail.field];
      if (target) {
        showFieldError(target.input, target.errorEl, detail.message);
        if (!firstInvalidInput) firstInvalidInput = target.input;
        matchedAny = true;
      }
    }
  }

  if (firstInvalidInput) {
    firstInvalidInput.focus();
  } else if (alertBox && error) {
    alertBox.show(error.message || "Request failed.", {
      variant: "danger",
      requestId: error.requestId || "",
    });
  }
  return matchedAny;
}

export function startRetryCountdown(button, seconds, { alertBox, idleLabel, onDone } = {}) {
  let remaining = Math.max(1, Math.ceil(Number(seconds) || 60));
  button.disabled = true;

  const render = () => {
    button.textContent = `Try again in ${remaining}s`;
    if (alertBox) {
      alertBox.show(`Too many attempts. Please wait ${remaining} seconds before trying again.`, {
        variant: "danger",
      });
    }
  };

  render();
  const intervalId = window.setInterval(() => {
    remaining -= 1;
    if (remaining <= 0) {
      window.clearInterval(intervalId);
      button.disabled = false;
      button.textContent = idleLabel || "Submit";
      if (alertBox) alertBox.hide();
      if (typeof onDone === "function") onDone();
      return;
    }
    render();
  }, 1000);

  return () => window.clearInterval(intervalId);
}
