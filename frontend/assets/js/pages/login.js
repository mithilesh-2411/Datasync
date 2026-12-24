/* P01 — Login page controller (docs/phase-01/05-ui-blueprint.md §P01). */

import { apiRequest } from "../api.js";
import {
  clearFieldError,
  createAlertBox,
  createPasswordField,
  startRetryCountdown,
} from "../components/form.js";
import { isSafeInternalReturnTo } from "../format.js";
import { clear, el } from "../ui.js";

function targetAfterSignIn(params) {
  const returnTo = params.get("returnTo");
  if (isSafeInternalReturnTo(returnTo)) {
    return `/index.html${returnTo}`;
  }
  return "/index.html#/settings";
}

export function mountLogin(root) {
  clear(root);
  const params = new URLSearchParams(window.location.search);
  let stopCountdown = null;

  const alertBox = createAlertBox();
  const reason = params.get("reason");
  if (reason === "expired") {
    alertBox.show("Your session ended. Sign in again to continue.", { variant: "info" });
  } else if (reason === "password_changed") {
    alertBox.show("Your password was changed. Sign in again with your new password.", {
      variant: "info",
    });
  }

  const emailInput = el("input", {
    id: "login-email",
    name: "email",
    type: "email",
    className: "form-control",
    autocomplete: "username",
    maxlength: 254,
    required: true,
  });
  const emailError = el("div", { id: "login-email-error", className: "ds-field-error", role: "alert" });
  emailError.hidden = true;

  const passwordField = createPasswordField({
    id: "login-password",
    name: "password",
    label: "Password",
    autocomplete: "current-password",
    maxlength: 128,
    required: true,
  });

  const submitBtn = el("button", { type: "submit", className: "btn ds-btn-primary w-100 py-2" }, "Sign in");

  const form = el(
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
          alertBox.hide();
          clearFieldError(emailInput, emailError);
          clearFieldError(passwordField.input, passwordField.errorEl);

          const email = emailInput.value.trim();
          const password = passwordField.input.value;
          if (!email) {
            emailInput.setAttribute("aria-invalid", "true");
            emailError.textContent = "Enter your email address.";
            emailError.hidden = false;
            emailInput.focus();
            return;
          }
          if (!password) {
            passwordField.input.setAttribute("aria-invalid", "true");
            passwordField.errorEl.textContent = "Enter your password.";
            passwordField.errorEl.hidden = false;
            passwordField.input.focus();
            return;
          }

          submitBtn.disabled = true;
          submitBtn.textContent = "Signing in…";
          try {
            await apiRequest("POST", "/auth/login", {
              body: { email, password },
              skipUnauthorized: true,
            });
            passwordField.input.value = "";
            window.location.assign(targetAfterSignIn(params));
          } catch (err) {
            passwordField.input.value = "";
            if (err.status === 401 && err.code === "invalid_credentials") {
              emailInput.setAttribute("aria-invalid", "true");
              passwordField.input.setAttribute("aria-invalid", "true");
              alertBox.show("Email or password is incorrect.", { variant: "danger" });
              emailInput.focus();
            } else if (err.status === 429) {
              stopCountdown = startRetryCountdown(submitBtn, err.retryAfter || 60, {
                alertBox,
                idleLabel: "Sign in",
              });
              return;
            } else if (err.status === 403 && err.code === "origin_not_allowed") {
              alertBox.show("This page is not allowed to sign in from its current address.", {
                variant: "danger",
                requestId: err.requestId,
              });
            } else {
              alertBox.show(err.message || "Unable to sign in. Please try again.", {
                variant: "danger",
                requestId: err.requestId,
              });
            }
            submitBtn.disabled = false;
            submitBtn.textContent = "Sign in";
          }
        },
      },
    },
    [
      alertBox.element,
      el("div", { className: "mb-3" }, [
        el("label", { for: "login-email", className: "form-label" }, "Email"),
        emailInput,
        emailError,
      ]),
      passwordField.wrapper,
      submitBtn,
      el(
        "p",
        { className: "ds-auth-footer-note mb-0" },
        "Sessions are short-lived. Signing out ends this session on this device."
      ),
    ]
  );

  const card = el("section", { className: "ds-auth-card", "aria-labelledby": "login-heading" }, [
    el("div", { className: "ds-eyebrow" }, "Welcome back"),
    el("h1", { id: "login-heading", className: "mb-2" }, "Sign in to your workspace"),
    el(
      "p",
      { className: "ds-meta mb-4" },
      "Enter your work email and password to review reconciliations and exceptions."
    ),
    form,
    el("p", { className: "ds-meta mt-4 mb-0 text-center" }, [
      "New to DataSync? ",
      el("a", { href: "/register.html" }, "Create an organization account"),
      ".",
    ]),
  ]);

  root.appendChild(card);
  if (!emailInput.value) emailInput.focus();

  return () => {
    if (stopCountdown) stopCountdown();
  };
}
