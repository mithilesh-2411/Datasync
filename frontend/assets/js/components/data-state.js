/* Empty, loading, and error state blocks. */

import { el, icon } from "../ui.js";

export function createLoadingState(label = "Loading…") {
  return el("div", { className: "ds-state-block", role: "status", "aria-live": "polite" }, [
    el("div", { className: "spinner-border spinner-border-sm text-secondary", "aria-hidden": "true" }),
    el("div", { className: "mt-2 ds-meta" }, label),
  ]);
}

export function createEmptyState({ title, description = "", action = null, iconName = "inbox" }) {
  return el("div", { className: "ds-state-block", role: "status" }, [
    icon(iconName, "fs-3"),
    el("div", { className: "ds-state-title" }, title),
    description ? el("p", { className: "ds-meta mt-1 mb-0" }, description) : null,
    action ? el("div", { className: "mt-3" }, action) : null,
  ]);
}

export function createErrorState({ title = "Unable to load content", message, requestId = "", onRetry = null }) {
  const children = [
    icon("exclamation-triangle", "fs-3"),
    el("div", { className: "ds-state-title" }, title),
    el("p", { className: "ds-meta mt-1 mb-0" }, message),
  ];
  if (requestId) {
    children.push(el("div", { className: "ds-mono ds-meta mt-2" }, `Request ID: ${requestId}`));
  }
  if (typeof onRetry === "function") {
    children.push(
      el("div", { className: "mt-3" }, [
        el("button", { type: "button", className: "btn ds-btn-secondary btn-sm", on: { click: onRetry } }, "Retry"),
      ])
    );
  }
  return el("div", { className: "ds-state-block", role: "alert" }, children);
}
