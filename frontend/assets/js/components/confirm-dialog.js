/* Accessible confirmation dialog using Bootstrap Modal (text-only content). */

import { el } from "../ui.js";

export function confirmDialog({
  title,
  message,
  confirmLabel = "Confirm",
  cancelLabel = "Cancel",
  danger = false,
}) {
  return new Promise((resolve) => {
    const previouslyFocused = document.activeElement;
    let settled = false;

    const finish = (value) => {
      if (settled) return;
      settled = true;
      resolve(value);
      if (previouslyFocused && typeof previouslyFocused.focus === "function") {
        previouslyFocused.focus();
      }
    };

    const modalEl = el(
      "div",
      {
        className: "modal fade",
        tabindex: "-1",
        role: "dialog",
        "aria-modal": "true",
        "aria-labelledby": "ds-confirm-title",
      },
      [
        el("div", { className: "modal-dialog modal-dialog-centered" }, [
          el("div", { className: "modal-content" }, [
            el("div", { className: "modal-header" }, [
              el("h2", { id: "ds-confirm-title", className: "ds-card-heading" }, title),
              el("button", {
                type: "button",
                className: "btn-close",
                "data-bs-dismiss": "modal",
                "aria-label": "Close dialog",
              }),
            ]),
            el("div", { className: "modal-body" }, [el("p", { className: "mb-0" }, message)]),
            el("div", { className: "modal-footer" }, [
              el(
                "button",
                {
                  type: "button",
                  className: "btn ds-btn-secondary",
                  "data-bs-dismiss": "modal",
                },
                cancelLabel
              ),
              el(
                "button",
                {
                  type: "button",
                  className: danger ? "btn btn-danger" : "btn ds-btn-primary",
                  on: {
                    click: () => {
                      finish(true);
                      if (bsModal) bsModal.hide();
                    },
                  },
                },
                confirmLabel
              ),
            ]),
          ]),
        ]),
      ]
    );

    document.body.appendChild(modalEl);
    const bsModal = window.bootstrap ? new window.bootstrap.Modal(modalEl) : null;

    modalEl.addEventListener("hidden.bs.modal", () => {
      finish(false);
      modalEl.remove();
    });

    if (bsModal) {
      bsModal.show();
    } else {
      modalEl.remove();
      finish(window.confirm(message));
    }
  });
}
