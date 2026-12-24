/* Accessible toast notifications with polite/assertive regions and cleanup. */

import { el, icon } from "../ui.js";

const timers = new Set();

function getRegion() {
  let region = document.getElementById("ds-toast-region");
  if (!region) {
    region = el("div", {
      id: "ds-toast-region",
      className: "ds-toast-region",
      "aria-live": "polite",
      "aria-atomic": "true",
    });
    document.body.appendChild(region);
  }
  return region;
}

export function clearAllToasts() {
  for (const timer of timers) {
    window.clearTimeout(timer);
  }
  timers.clear();
  const region = document.getElementById("ds-toast-region");
  if (region) {
    while (region.firstChild) region.removeChild(region.firstChild);
  }
}

export function showToast(message, { variant = "info", durationMs = null } = {}) {
  const region = getRegion();
  const isError = variant === "danger";
  const timeout = durationMs ?? (isError ? 8000 : 5000);
  const iconName =
    variant === "success" ? "check-circle" : isError ? "exclamation-triangle" : "info-circle";

  let timerId = null;
  const dismiss = () => {
    if (timerId !== null) {
      window.clearTimeout(timerId);
      timers.delete(timerId);
      timerId = null;
    }
    if (toast.parentNode) toast.parentNode.removeChild(toast);
  };

  const toast = el(
    "div",
    {
      className: `ds-toast ${variant === "danger" ? "ds-toast-danger" : variant === "success" ? "ds-toast-success" : ""}`,
      role: isError ? "alert" : "status",
      "aria-live": isError ? "assertive" : "polite",
    },
    [
      el("div", { className: "d-flex align-items-start gap-2" }, [
        icon(iconName, "mt-1"),
        el("span", {}, message),
      ]),
      el(
        "button",
        {
          type: "button",
          className: "btn-close btn-sm",
          "aria-label": "Dismiss notification",
          on: { click: dismiss },
        },
        []
      ),
    ]
  );

  region.appendChild(toast);
  if (timeout > 0) {
    timerId = window.setTimeout(dismiss, timeout);
    timers.add(timerId);
  }
  return dismiss;
}
