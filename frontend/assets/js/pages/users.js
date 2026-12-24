/* P12 — Platform User Management page (#/users, Super Admin only). */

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
import { formatDateOnly, formatDateTime, roleMeta } from "../format.js";
import { isSuperAdmin } from "../permissions.js";
import { getState } from "../state.js";
import { clear, el, icon } from "../ui.js";

function openManageUserModal(user, { onSaved }) {
  const alertBox = createAlertBox();
  const warningBox = createAlertBox();

  const nameInput = el("input", {
    id: "manage-user-name",
    type: "text",
    className: "form-control",
    value: user.full_name,
    maxlength: 150,
    required: true,
  });
  const nameError = el("div", { id: "manage-user-name-error", className: "ds-field-error", role: "alert" });
  nameError.hidden = true;

  const roleSelect = el(
    "select",
    { id: "manage-user-role", className: "form-select" },
    [
      el("option", { value: "user", selected: user.system_role === "user" }, "User"),
      el("option", { value: "super_admin", selected: user.system_role === "super_admin" }, "Super Admin"),
    ]
  );

  const activeInput = el("input", {
    id: "manage-user-active",
    type: "checkbox",
    className: "form-check-input",
    checked: user.is_active,
  });

  const saveBtn = el("button", { type: "submit", className: "btn ds-btn-primary", disabled: true }, "Save changes");

  const syncState = () => {
    const changed =
      nameInput.value.trim() !== user.full_name ||
      roleSelect.value !== user.system_role ||
      activeInput.checked !== user.is_active;
    saveBtn.disabled = !changed;

    if (roleSelect.value === "super_admin" && user.system_role !== "super_admin") {
      warningBox.show(
        "Super Admin grants access to every organization, including platform audit logs and user management.",
        { variant: "danger" }
      );
    } else if (!activeInput.checked && user.is_active) {
      warningBox.show(
        "This signs the user out everywhere and blocks future sign-in until reactivated.",
        { variant: "danger" }
      );
    } else {
      warningBox.hide();
    }
  };

  nameInput.addEventListener("input", syncState);
  roleSelect.addEventListener("change", syncState);
  activeInput.addEventListener("change", syncState);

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
          const payload = {};
          const nextName = nameInput.value.trim();
          if (nextName.length < 2) {
            showFieldError(nameInput, nameError, "Full name must be at least 2 characters.");
            nameInput.focus();
            return;
          }
          if (nextName !== user.full_name) payload.full_name = nextName;
          if (roleSelect.value !== user.system_role) payload.system_role = roleSelect.value;
          if (activeInput.checked !== user.is_active) payload.is_active = activeInput.checked;

          saveBtn.disabled = true;
          saveBtn.textContent = "Saving…";
          try {
            const updated = await apiRequest("PATCH", `/users/${user.id}`, { body: payload });
            if (bsModal) bsModal.hide();
            showToast("User updated.", { variant: "success" });
            await onSaved(updated);
          } catch (err) {
            applyServerErrors(err, { full_name: { input: nameInput, errorEl: nameError } }, alertBox);
            saveBtn.disabled = false;
            saveBtn.textContent = "Save changes";
          }
        },
      },
    },
    [
      el("div", { className: "modal-body" }, [
        alertBox.element,
        warningBox.element,
        el("div", { className: "mb-3" }, [
          el("div", { className: "fw-semibold" }, user.full_name),
          el("div", { className: "ds-meta" }, user.email),
        ]),
        el("div", { className: "mb-3" }, [
          el("label", { for: "manage-user-name", className: "form-label" }, "Full name"),
          nameInput,
          nameError,
        ]),
        el("div", { className: "mb-3" }, [
          el("label", { for: "manage-user-role", className: "form-label" }, "System role"),
          roleSelect,
        ]),
        el("div", { className: "form-check form-switch" }, [
          activeInput,
          el("label", { for: "manage-user-active", className: "form-check-label" }, "Active account"),
          el(
            "div",
            { className: "ds-meta mt-1" },
            "Inactive users cannot sign in or use API tokens. Deactivating also invalidates every existing session."
          ),
        ]),
      ]),
      el("div", { className: "modal-footer" }, [
        el("button", { type: "button", className: "btn ds-btn-secondary", "data-bs-dismiss": "modal" }, "Cancel"),
        saveBtn,
      ]),
    ]
  );

  const modalEl = el(
    "div",
    { className: "modal fade", tabindex: "-1", role: "dialog", "aria-modal": "true", "aria-labelledby": "manage-user-title" },
    [
      el("div", { className: "modal-dialog modal-dialog-centered" }, [
        el("div", { className: "modal-content" }, [
          el("div", { className: "modal-header" }, [
            el("h2", { id: "manage-user-title", className: "ds-card-heading" }, "Manage user"),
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

export function mountUsers({ root, refreshSession }) {
  clear(root);
  const currentUser = getState().user;
  if (!isSuperAdmin(currentUser)) {
    root.appendChild(
      el("section", { className: "ds-panel" }, [
        createErrorState({
          title: "Access forbidden",
          message: "Super Admin privileges are required to view platform users.",
        }),
      ])
    );
    return () => {};
  }

  const controller = new AbortController();
  const query = { q: "", system_role: "", is_active: "", sort_by: "full_name", sort_order: "asc", page: 1, page_size: 20 };

  const header = el("header", { className: "ds-page-header" }, [
    el("div", { className: "ds-eyebrow" }, "Administration / Users"),
    el("h1", { id: "page-heading", tabindex: "-1" }, "User management"),
    el(
      "p",
      { className: "ds-page-subtitle mb-0" },
      "Platform accounts and global roles. Organization roles are managed inside each organization's member list."
    ),
  ]);

  const callout = el("div", { className: "ds-alert ds-alert-info mb-4", role: "note" }, [
    icon("info-circle", "mt-1"),
    el(
      "span",
      {},
      "Super Admin is a platform role that can enter every organization. Administrator, Analyst, and Viewer are organization roles."
    ),
  ]);

  const searchInput = el("input", {
    type: "search",
    className: "form-control form-control-sm",
    placeholder: "Search name or email…",
    "aria-label": "Search users",
  });
  const roleFilter = el(
    "select",
    { className: "form-select form-select-sm", "aria-label": "Filter by system role" },
    [
      el("option", { value: "" }, "All system roles"),
      el("option", { value: "user" }, "User"),
      el("option", { value: "super_admin" }, "Super Admin"),
    ]
  );
  const statusFilter = el(
    "select",
    { className: "form-select form-select-sm", "aria-label": "Filter by active status" },
    [
      el("option", { value: "" }, "All statuses"),
      el("option", { value: "true" }, "Active"),
      el("option", { value: "false" }, "Inactive"),
    ]
  );
  const sortSelect = el(
    "select",
    { className: "form-select form-select-sm", "aria-label": "Sort users" },
    [
      el("option", { value: "full_name:asc" }, "Name (A–Z)"),
      el("option", { value: "email:asc" }, "Email (A–Z)"),
      el("option", { value: "created_at:desc" }, "Newest created"),
      el("option", { value: "last_login_at:desc" }, "Recently signed in"),
    ]
  );

  const listArea = el("div", {});

  const load = async () => {
    clear(listArea);
    listArea.appendChild(createLoadingState("Loading users…"));
    try {
      const data = await apiRequest("GET", "/users", { query, signal: controller.signal });
      clear(listArea);
      if (!data.items || data.items.length === 0) {
        listArea.appendChild(
          createEmptyState({
            title: "No users found",
            description: "Try clearing filters to view all platform accounts.",
            iconName: "people",
          })
        );
        return;
      }

      const tbody = el("tbody", {});
      for (const user of data.items) {
        const meta = roleMeta(user.system_role);
        tbody.appendChild(
          el("tr", {}, [
            el("td", {}, [
              el("div", { className: "fw-semibold" }, user.full_name),
              el("div", { className: "ds-meta" }, user.email),
            ]),
            el("td", {}, createBadge({ label: meta.label, tone: meta.tone, iconName: meta.icon })),
            el(
              "td",
              {},
              createBadge({
                label: user.is_active ? "Active" : "Inactive",
                tone: user.is_active ? "success" : "danger",
                iconName: user.is_active ? "check-circle" : "slash-circle",
              })
            ),
            el("td", { className: "ds-meta ds-tabular" }, user.last_login_at ? formatDateTime(user.last_login_at) : "Never"),
            el("td", { className: "ds-meta ds-tabular" }, formatDateOnly(user.created_at)),
            el("td", { className: "text-end" }, [
              el(
                "button",
                {
                  type: "button",
                  className: "btn ds-btn-secondary btn-sm",
                  on: {
                    click: () =>
                      openManageUserModal(user, {
                        onSaved: async (updated) => {
                          if (updated.id === getState().user?.id && typeof refreshSession === "function") {
                            await refreshSession();
                            if (updated.system_role !== "super_admin") {
                              window.location.hash = "#/settings";
                              return;
                            }
                          }
                          await load();
                        },
                      }),
                  },
                },
                "Manage user"
              ),
            ]),
          ])
        );
      }

      listArea.appendChild(
        el("div", { className: "ds-table-wrap" }, [
          el("table", { className: "ds-table" }, [
            el("thead", {}, [
              el("tr", {}, [
                el("th", {}, "User"),
                el("th", {}, "System role"),
                el("th", {}, "Status"),
                el("th", {}, "Last sign-in"),
                el("th", {}, "Created"),
                el("th", { className: "text-end" }, "Actions"),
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
        createErrorState({ message: err.message, requestId: err.requestId, onRetry: load })
      );
    }
  };

  let timer = null;
  searchInput.addEventListener("input", () => {
    window.clearTimeout(timer);
    timer = window.setTimeout(() => {
      query.q = searchInput.value.trim();
      query.page = 1;
      load();
    }, 250);
  });
  roleFilter.addEventListener("change", () => {
    query.system_role = roleFilter.value;
    query.page = 1;
    load();
  });
  statusFilter.addEventListener("change", () => {
    query.is_active = statusFilter.value;
    query.page = 1;
    load();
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
      roleFilter,
      statusFilter,
      sortSelect,
    ]),
    listArea,
  ]);

  root.appendChild(header);
  root.appendChild(callout);
  root.appendChild(panel);
  load();

  return () => {
    window.clearTimeout(timer);
    controller.abort();
  };
}
