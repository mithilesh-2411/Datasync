/* P02 — Registration page controller (docs/phase-01/05-ui-blueprint.md §P02). */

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
import { clear, el } from "../ui.js";

export function mountRegister(root) {
  clear(root);
  let stopCountdown = null;
  const alertBox = createAlertBox();

  const fullNameInput = el("input", {
    id: "reg-full-name",
    name: "full_name",
    type: "text",
    className: "form-control",
    autocomplete: "name",
    maxlength: 150,
    required: true,
  });
  const fullNameError = el("div", { id: "reg-full-name-error", className: "ds-field-error", role: "alert" });
  fullNameError.hidden = true;

  const emailInput = el("input", {
    id: "reg-email",
    name: "email",
    type: "email",
    className: "form-control",
    autocomplete: "email",
    maxlength: 254,
    required: true,
  });
  const emailError = el("div", { id: "reg-email-error", className: "ds-field-error", role: "alert" });
  emailError.hidden = true;

  const orgInput = el("input", {
    id: "reg-org-name",
    name: "organization_name",
    type: "text",
    className: "form-control",
    autocomplete: "organization",
    maxlength: 150,
    required: true,
  });
  const orgError = el("div", { id: "reg-org-name-error", className: "ds-field-error", role: "alert" });
  orgError.hidden = true;

  const checklist = createPasswordPolicyChecklist("reg-password-policy");
  const passwordField = createPasswordField({
    id: "reg-password",
    name: "password",
    label: "Password",
    autocomplete: "new-password",
    maxlength: 128,
    required: true,
    describedBy: "reg-password-policy",
  });
  passwordField.wrapper.appendChild(checklist.element);
  passwordField.input.addEventListener("input", () => {
    checklist.update(passwordField.input.value);
  });

  const confirmField = createPasswordField({
    id: "reg-confirm-password",
    name: "confirm_password",
    label: "Confirm password",
    autocomplete: "new-password",
    maxlength: 128,
    required: true,
  });
  confirmField.input.addEventListener("blur", () => {
    if (confirmField.input.value && confirmField.input.value !== passwordField.input.value) {
      showFieldError(confirmField.input, confirmField.errorEl, "Passwords do not match.");
    } else {
      clearFieldError(confirmField.input, confirmField.errorEl);
    }
  });

  const submitBtn = el("button", { type: "submit", className: "btn ds-btn-primary w-100 py-2" }, "Create account");

  const fieldMap = {
    full_name: { input: fullNameInput, errorEl: fullNameError },
    email: { input: emailInput, errorEl: emailError },
    organization_name: { input: orgInput, errorEl: orgError },
    password: { input: passwordField.input, errorEl: passwordField.errorEl },
  };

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
          for (const target of Object.values(fieldMap)) {
            clearFieldError(target.input, target.errorEl);
          }
          clearFieldError(confirmField.input, confirmField.errorEl);

          const fullName = fullNameInput.value.trim();
          const email = emailInput.value.trim();
          const organizationName = orgInput.value.trim();
          const password = passwordField.input.value;
          const confirm = confirmField.input.value;

          let firstInvalid = null;
          if (fullName.length < 2) {
            showFieldError(fullNameInput, fullNameError, "Full name must be at least 2 characters.");
            firstInvalid = firstInvalid || fullNameInput;
          }
          if (!email || !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)) {
            showFieldError(emailInput, emailError, "Enter a valid work email address.");
            firstInvalid = firstInvalid || emailInput;
          }
          if (organizationName.length < 2) {
            showFieldError(orgInput, orgError, "Organization name must be at least 2 characters.");
            firstInvalid = firstInvalid || orgInput;
          }
          if (!isPasswordPolicyMet(password)) {
            showFieldError(passwordField.input, passwordField.errorEl, "Password does not meet all requirements.");
            firstInvalid = firstInvalid || passwordField.input;
          }
          if (password !== confirm) {
            showFieldError(confirmField.input, confirmField.errorEl, "Passwords do not match.");
            firstInvalid = firstInvalid || confirmField.input;
          }
          if (firstInvalid) {
            firstInvalid.focus();
            return;
          }

          submitBtn.disabled = true;
          submitBtn.textContent = "Creating workspace…";
          try {
            const authCtx = await apiRequest("POST", "/auth/register", {
              body: { full_name: fullName, email, organization_name: organizationName, password },
              skipUnauthorized: true,
            });
            passwordField.input.value = "";
            confirmField.input.value = "";
            if (authCtx && authCtx.memberships && authCtx.memberships[0]) {
              try {
                window.localStorage.setItem(
                  "datasync.active_organization_id",
                  String(authCtx.memberships[0].organization_id)
                );
              } catch (_err) {
                // Storage optional.
              }
            }
            window.location.assign("/index.html#/settings");
          } catch (err) {
            passwordField.input.value = "";
            confirmField.input.value = "";
            checklist.update("");
            if (err.status === 409 && err.code === "email_already_registered") {
              showFieldError(
                emailInput,
                emailError,
                "An account already uses this email. Sign in instead."
              );
              alertBox.show("An account already uses this email.", {
                variant: "danger",
                extra: el("a", { href: "/login.html" }, "Go to sign in"),
              });
              emailInput.focus();
            } else if (err.status === 429) {
              stopCountdown = startRetryCountdown(submitBtn, err.retryAfter || 60, {
                alertBox,
                idleLabel: "Create account",
              });
              return;
            } else {
              applyServerErrors(err, fieldMap, alertBox);
            }
            submitBtn.disabled = false;
            submitBtn.textContent = "Create account";
          }
        },
      },
    },
    [
      alertBox.element,
      el("div", { className: "mb-3" }, [
        el("label", { for: "reg-full-name", className: "form-label" }, "Full name"),
        fullNameInput,
        fullNameError,
      ]),
      el("div", { className: "mb-3" }, [
        el("label", { for: "reg-email", className: "form-label" }, "Work email"),
        emailInput,
        emailError,
      ]),
      el("div", { className: "mb-3" }, [
        el("label", { for: "reg-org-name", className: "form-label" }, "Organization name"),
        orgInput,
        orgError,
      ]),
      passwordField.wrapper,
      confirmField.wrapper,
      el(
        "p",
        { className: "ds-meta mb-3" },
        "No role selection is required. Super Admin is a platform role granted only by an existing Super Admin."
      ),
      submitBtn,
    ]
  );

  const card = el(
    "section",
    { className: "ds-auth-card ds-auth-card-wide", "aria-labelledby": "register-heading" },
    [
      el("div", { className: "ds-eyebrow" }, "Get started"),
      el("h1", { id: "register-heading", className: "mb-2" }, "Create your workspace"),
      el(
        "p",
        { className: "ds-meta mb-4" },
        "You'll be the Administrator of a new organization. You can invite teammates after your account exists."
      ),
      form,
      el("p", { className: "ds-meta mt-4 mb-0 text-center" }, [
        "Already have an account? ",
        el("a", { href: "/login.html" }, "Sign in"),
        ".",
      ]),
    ]
  );

  root.appendChild(card);
  fullNameInput.focus();

  return () => {
    if (stopCountdown) stopCountdown();
  };
}
