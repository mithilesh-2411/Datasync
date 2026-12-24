/* P04 — Organization list and creation dialog (#/organizations). */

import { apiRequest } from "../api.js";
import { createEmptyState, createErrorState, createLoadingState } from "../components/data-state.js";
import {
  applyServerErrors,
  clearFieldError,
  createAlertBox,
  showFieldError,
} from "../components/form.js";
import { createPagination } from "../components/pagination.js";
import { createBadge } from "../components/status-badge.js";
import { showToast } from "../components/toast.js";
import { formatDateOnly, roleMeta } from "../format.js";
import { canCreateOrganization } from "../permissions.js";
import { getState } from "../state.js";
import { clear, el, icon } from "../ui.js";

function openCreateOrgModal({ onCreated }) {
  const alertBox = createAlertBox();
  const nameInput = el("input", {
    id: "create-org-name",
    name: "name",
    type: "text",
    className: "form-control",
    maxlength: 150,
    required: true,
  });
  const nameError = el("div", { id: "create-org-name-error", className: "ds-field-error", role: "alert" });
  nameError.hidden = true;

  const descInput = el("textarea", {
    id: "create-org-desc",
    name: "description",
    className: "form-control",
    rows: 3,
    maxlength: 500,
  });
  const descError = el("div", { id: "create-org-desc-error", className: "ds-field-error", role: "alert" });
  descError.hidden = true;
  const counter = el("div", { className: "ds-meta text-end mt-1" }, "0 / 500");
  descInput.addEventListener("input", () => {
    counter.textContent = `${descInput.value.length} / 500`;
  });

  const submitBtn = el("button", { type: "submit", className: "btn ds-btn-primary" }, "Create organization");
  let bsModal = null;

  const form = el(
    "form",
    {
      novalidate: true,
      on: {
        submit: async (event) => {
          event.preventDefault();
          alertBox.hide();
          clearFieldError(nameInput, nameError);
          clearFieldError(descInput, descError);
          const name = nameInput.value.trim();
          const description = descInput.value.trim() || null;
          if (name.length < 2) {
            showFieldError(nameInput, nameError, "Organization name must be at least 2 characters.");
            nameInput.focus();
            return;
          }
          submitBtn.disabled = true;
          submitBtn.textContent = "Creating…";
          try {
            const created = await apiRequest("POST", "/organizations", {
              body: { name, description },
            });
            if (bsModal) bsModal.hide();
            showToast("Organization created. You are its Administrator.", { variant: "success" });
            await onCreated(created);
          } catch (err) {
            applyServerErrors(
              err,
              {
                name: { input: nameInput, errorEl: nameError },
                description: { input: descInput, errorEl: descError },
              },
              alertBox
            );
            submitBtn.disabled = false;
            submitBtn.textContent = "Create organization";
          }
        },
      },
    },
    [
      el("div", { className: "modal-body" }, [
        alertBox.element,
        el("p", { className: "ds-meta mb-3" }, "The new organization gets a unique URL-safe slug automatically. You will be added as its Administrator."),
        el("div", { className: "mb-3" }, [
          el("label", { for: "create-org-name", className: "form-label" }, "Organization name"),
          nameInput,
          nameError,
        ]),
        el("div", { className: "mb-0" }, [
          el("label", { for: "create-org-desc", className: "form-label" }, "Description (optional)"),
          descInput,
          counter,
          descError,
        ]),
      ]),
      el("div", { className: "modal-footer" }, [
        el("button", { type: "button", className: "btn ds-btn-secondary", "data-bs-dismiss": "modal" }, "Cancel"),
        submitBtn,
      ]),
    ]
  );

  const modalEl = el(
    "div",
    {
      className: "modal fade",
      tabindex: "-1",
      role: "dialog",
      "aria-modal": "true",
      "aria-labelledby": "create-org-title",
    },
    [
      el("div", { className: "modal-dialog modal-dialog-centered" }, [
        el("div", { className: "modal-content" }, [
          el("div", { className: "modal-header" }, [
            el("h2", { id: "create-org-title", className: "ds-card-heading" }, "Create organization"),
            el("button", { type: "button", className: "btn-close", "data-bs-dismiss": "modal", "aria-label": "Close dialog" }),
          ]),
          form,
        ]),
      ]),
    ]
  );

  document.body.appendChild(modalEl);
  modalEl.addEventListener("hidden.bs.modal", () => modalEl.remove());
  modalEl.addEventListener("shown.bs.modal", () => nameInput.focus());
  bsModal = window.bootstrap ? new window.bootstrap.Modal(modalEl) : null;
  if (bsModal) bsModal.show();
}

export function mountOrganizations({ root, refreshSession }) {
  clear(root);
  const st = getState();
  const canCreate = canCreateOrganization(st.user, st.memberships);

  const controller = new AbortController();
  const query = { q: "", sort_by: "name", sort_order: "asc", page: 1, page_size: 20 };

  const headerActions = [];
  if (canCreate) {
    headerActions.push(
      el(
        "button",
        {
          type: "button",
          className: "btn ds-btn-primary",
          on: {
            click: () =>
              openCreateOrgModal({
                onCreated: async (created) => {
                  if (typeof refreshSession === "function") {
                    await refreshSession({ preferredOrgId: created.id });
                  }
                  window.location.hash = `#/organizations/${created.id}`;
                },
              }),
          },
        },
        [icon("plus-lg", "me-1"), "Create organization"]
      )
    );
  }

  const header = el(
    "header",
    { className: "ds-page-header d-flex align-items-start justify-content-between gap-3 flex-wrap" },
    [
      el("div", {}, [
        el("div", { className: "ds-eyebrow" }, "Workspace"),
        el("h1", { id: "page-heading", tabindex: "-1" }, "Organizations"),
        el(
          "p",
          { className: "ds-page-subtitle mb-0" },
          "Each organization is a separate workspace with its own data, members, and audit trail."
        ),
      ]),
      el("div", {}, headerActions),
    ]
  );

  const searchInput = el("input", {
    type: "search",
    className: "form-control form-control-sm",
    placeholder: "Search organizations…",
    "aria-label": "Search organizations",
    style: undefined,
  });
  const sortSelect = el(
    "select",
    {
      className: "form-select form-select-sm",
      "aria-label": "Sort organizations",
    },
    [
      el("option", { value: "name:asc" }, "Name (A–Z)"),
      el("option", { value: "created_at:desc" }, "Newest first"),
    ]
  );

  const listArea = el("div", {});

  const load = async () => {
    clear(listArea);
    listArea.appendChild(createLoadingState("Loading organizations…"));
    try {
      const data = await apiRequest("GET", "/organizations", {
        query,
        signal: controller.signal,
      });
      clear(listArea);
      if (!data.items || data.items.length === 0) {
        listArea.appendChild(
          createEmptyState({
            title: query.q ? "No matching organizations" : "No workspace assigned",
            description: query.q
              ? "Try a different search term."
              : "You are not a member of any organization yet. Ask an organization Administrator to add your email, or contact a Super Admin.",
            iconName: "building",
          })
        );
        return;
      }

      const tbody = el("tbody", {});
      for (const org of data.items) {
        const meta = roleMeta(org.role);
        tbody.appendChild(
          el("tr", {}, [
            el("td", {}, [
              el("a", { href: `#/organizations/${org.id}`, className: "fw-semibold" }, org.name),
              org.description
                ? el("div", { className: "ds-meta text-truncate" }, org.description)
                : null,
            ]),
            el("td", {}, el("span", { className: "ds-key-chip" }, org.slug)),
            el("td", {}, createBadge({ label: meta.label, tone: meta.tone, iconName: meta.icon })),
            el("td", { className: "ds-meta ds-tabular" }, formatDateOnly(org.created_at)),
            el("td", { className: "ds-meta ds-tabular" }, formatDateOnly(org.updated_at)),
          ])
        );
      }

      listArea.appendChild(
        el("div", { className: "ds-table-wrap" }, [
          el("table", { className: "ds-table" }, [
            el("thead", {}, [
              el("tr", {}, [
                el("th", {}, "Organization"),
                el("th", {}, "Slug"),
                el("th", {}, "Your role"),
                el("th", {}, "Created"),
                el("th", {}, "Updated"),
              ]),
            ]),
            tbody,
          ]),
        ])
      );
      listArea.appendChild(
        createPagination({
          page: data.page,
          pageSize: data.page_size,
          total: data.total,
          pages: data.pages,
          onPageChange: (p) => {
            query.page = p;
            load();
          },
        })
      );
    } catch (err) {
      if (err && err.name === "AbortError") return;
      clear(listArea);
      listArea.appendChild(
        createErrorState({
          message: err.message || "Unable to load organizations.",
          requestId: err.requestId,
          onRetry: load,
        })
      );
    }
  };

  let searchTimer = null;
  searchInput.addEventListener("input", () => {
    window.clearTimeout(searchTimer);
    searchTimer = window.setTimeout(() => {
      query.q = searchInput.value.trim();
      query.page = 1;
      load();
    }, 250);
  });
  sortSelect.addEventListener("change", () => {
    const [sortBy, sortOrder] = sortSelect.value.split(":");
    query.sort_by = sortBy;
    query.sort_order = sortOrder;
    query.page = 1;
    load();
  });

  const panel = el("section", { className: "ds-panel" }, [
    el("div", { className: "ds-filter-bar" }, [
      el("div", { className: "flex-grow-1" }, searchInput),
      el("div", {}, sortSelect),
    ]),
    listArea,
  ]);

  root.appendChild(header);
  root.appendChild(panel);
  load();

  return () => {
    window.clearTimeout(searchTimer);
    controller.abort();
  };
}
