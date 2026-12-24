/* P04 — Organization detail, profile edit, and membership management (#/organizations/:orgId). */

import { apiRequest } from "../api.js";
import { confirmDialog } from "../components/confirm-dialog.js";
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
import { getState, setActiveOrganization } from "../state.js";
import { clear, el, icon } from "../ui.js";

function openEditOrgModal(org, { onSaved }) {
  const alertBox = createAlertBox();
  const nameInput = el("input", {
    id: "edit-org-name",
    type: "text",
    className: "form-control",
    value: org.name,
    maxlength: 150,
    required: true,
  });
  const nameError = el("div", { id: "edit-org-name-error", className: "ds-field-error", role: "alert" });
  nameError.hidden = true;

  const descInput = el("textarea", {
    id: "edit-org-desc",
    className: "form-control",
    rows: 3,
    maxlength: 500,
  });
  descInput.value = org.description || "";
  const descError = el("div", { id: "edit-org-desc-error", className: "ds-field-error", role: "alert" });
  descError.hidden = true;

  const saveBtn = el("button", { type: "submit", className: "btn ds-btn-primary" }, "Save changes");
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
          const payload = {};
          const nextName = nameInput.value.trim();
          const nextDesc = descInput.value.trim() || null;
          if (nextName !== org.name) payload.name = nextName;
          if (nextDesc !== (org.description || null)) payload.description = nextDesc;
          if (Object.keys(payload).length === 0) {
            if (bsModal) bsModal.hide();
            return;
          }
          saveBtn.disabled = true;
          saveBtn.textContent = "Saving…";
          try {
            const updated = await apiRequest("PATCH", `/organizations/${org.id}`, { body: payload });
            if (bsModal) bsModal.hide();
            showToast("Organization profile updated.", { variant: "success" });
            await onSaved(updated);
          } catch (err) {
            applyServerErrors(
              err,
              {
                name: { input: nameInput, errorEl: nameError },
                description: { input: descInput, errorEl: descError },
              },
              alertBox
            );
            saveBtn.disabled = false;
            saveBtn.textContent = "Save changes";
          }
        },
      },
    },
    [
      el("div", { className: "modal-body" }, [
        alertBox.element,
        el("div", { className: "mb-3" }, [
          el("label", { for: "edit-org-name", className: "form-label" }, "Organization name"),
          nameInput,
          nameError,
        ]),
        el("div", {}, [
          el("label", { for: "edit-org-desc", className: "form-label" }, "Description"),
          descInput,
          descError,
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
    { className: "modal fade", tabindex: "-1", role: "dialog", "aria-modal": "true", "aria-labelledby": "edit-org-title" },
    [
      el("div", { className: "modal-dialog modal-dialog-centered" }, [
        el("div", { className: "modal-content" }, [
          el("div", { className: "modal-header" }, [
            el("h2", { id: "edit-org-title", className: "ds-card-heading" }, "Edit organization profile"),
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

function openAddMemberModal(orgId, { onAdded }) {
  const alertBox = createAlertBox();
  const emailInput = el("input", {
    id: "add-member-email",
    type: "email",
    className: "form-control",
    maxlength: 254,
    required: true,
  });
  const emailError = el("div", { id: "add-member-email-error", className: "ds-field-error", role: "alert" });
  emailError.hidden = true;

  const roleSelect = el(
    "select",
    { id: "add-member-role", className: "form-select" },
    [
      el("option", { value: "viewer" }, "Viewer — read-only access"),
      el("option", { value: "analyst", selected: true }, "Analyst — upload, reconcile, investigate, report"),
      el("option", { value: "administrator" }, "Administrator — manage settings, members, and audit logs"),
    ]
  );

  const submitBtn = el("button", { type: "submit", className: "btn ds-btn-primary" }, "Add member");
  let bsModal = null;

  const form = el(
    "form",
    {
      novalidate: true,
      on: {
        submit: async (event) => {
          event.preventDefault();
          alertBox.hide();
          clearFieldError(emailInput, emailError);
          const email = emailInput.value.trim();
          if (!email) {
            showFieldError(emailInput, emailError, "Enter a registered email address.");
            emailInput.focus();
            return;
          }
          submitBtn.disabled = true;
          submitBtn.textContent = "Adding…";
          try {
            const added = await apiRequest("POST", `/organizations/${orgId}/members`, {
              body: { email, role: roleSelect.value },
            });
            if (bsModal) bsModal.hide();
            showToast(`${added.full_name} added as ${roleMeta(added.role).label}.`, { variant: "success" });
            await onAdded();
          } catch (err) {
            if (err.code === "user_not_found") {
              showFieldError(emailInput, emailError, "No registered account uses this email. Ask them to register first.");
              emailInput.focus();
            } else {
              applyServerErrors(err, { email: { input: emailInput, errorEl: emailError } }, alertBox);
            }
            submitBtn.disabled = false;
            submitBtn.textContent = "Add member";
          }
        },
      },
    },
    [
      el("div", { className: "modal-body" }, [
        alertBox.element,
        el("p", { className: "ds-meta mb-3" }, "The person must already have a DataSync account. No email invitation is sent."),
        el("div", { className: "mb-3" }, [
          el("label", { for: "add-member-email", className: "form-label" }, "Account email"),
          emailInput,
          emailError,
        ]),
        el("div", {}, [
          el("label", { for: "add-member-role", className: "form-label" }, "Role"),
          roleSelect,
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
    { className: "modal fade", tabindex: "-1", role: "dialog", "aria-modal": "true", "aria-labelledby": "add-member-title" },
    [
      el("div", { className: "modal-dialog modal-dialog-centered" }, [
        el("div", { className: "modal-content" }, [
          el("div", { className: "modal-header" }, [
            el("h2", { id: "add-member-title", className: "ds-card-heading" }, "Add member"),
            el("button", { type: "button", className: "btn-close", "data-bs-dismiss": "modal", "aria-label": "Close dialog" }),
          ]),
          form,
        ]),
      ]),
    ]
  );

  document.body.appendChild(modalEl);
  modalEl.addEventListener("hidden.bs.modal", () => modalEl.remove());
  modalEl.addEventListener("shown.bs.modal", () => emailInput.focus());
  bsModal = window.bootstrap ? new window.bootstrap.Modal(modalEl) : null;
  if (bsModal) bsModal.show();
}

function openChangeRoleModal(orgId, member, { onSaved }) {
  const alertBox = createAlertBox();
  const roleSelect = el(
    "select",
    { id: "change-member-role", className: "form-select" },
    [
      el("option", { value: "viewer", selected: member.role === "viewer" }, "Viewer"),
      el("option", { value: "analyst", selected: member.role === "analyst" }, "Analyst"),
      el("option", { value: "administrator", selected: member.role === "administrator" }, "Administrator"),
    ]
  );
  const saveBtn = el("button", { type: "submit", className: "btn ds-btn-primary" }, "Save role");
  let bsModal = null;

  const form = el(
    "form",
    {
      on: {
        submit: async (event) => {
          event.preventDefault();
          alertBox.hide();
          saveBtn.disabled = true;
          saveBtn.textContent = "Saving…";
          try {
            await apiRequest("PATCH", `/organizations/${orgId}/members/${member.user_id}`, {
              body: { role: roleSelect.value },
            });
            if (bsModal) bsModal.hide();
            showToast(`Updated role for ${member.full_name}.`, { variant: "success" });
            await onSaved(member.user_id);
          } catch (err) {
            alertBox.show(err.message || "Unable to change role.", {
              variant: "danger",
              requestId: err.requestId,
            });
            saveBtn.disabled = false;
            saveBtn.textContent = "Save role";
          }
        },
      },
    },
    [
      el("div", { className: "modal-body" }, [
        alertBox.element,
        el("div", { className: "mb-3" }, [
          el("div", { className: "fw-semibold" }, member.full_name),
          el("div", { className: "ds-meta" }, member.email),
        ]),
        el("div", {}, [
          el("label", { for: "change-member-role", className: "form-label" }, "Organization role"),
          roleSelect,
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
    { className: "modal fade", tabindex: "-1", role: "dialog", "aria-modal": "true", "aria-labelledby": "change-role-title" },
    [
      el("div", { className: "modal-dialog modal-dialog-centered" }, [
        el("div", { className: "modal-content" }, [
          el("div", { className: "modal-header" }, [
            el("h2", { id: "change-role-title", className: "ds-card-heading" }, "Change member role"),
            el("button", { type: "button", className: "btn-close", "data-bs-dismiss": "modal", "aria-label": "Close dialog" }),
          ]),
          form,
        ]),
      ]),
    ]
  );

  document.body.appendChild(modalEl);
  modalEl.addEventListener("hidden.bs.modal", () => modalEl.remove());
  bsModal = window.bootstrap ? new window.bootstrap.Modal(modalEl) : null;
  if (bsModal) bsModal.show();
}

export function mountOrganizationDetail({ root, params, refreshSession }) {
  clear(root);
  const orgId = Number(params.orgId);
  const controller = new AbortController();
  const memberQuery = { q: "", role: "", is_active: "", sort_by: "full_name", sort_order: "asc", page: 1, page_size: 20 };

  const container = el("div", {}, [createLoadingState("Loading organization…")]);
  root.appendChild(container);

  const renderPage = async () => {
    try {
      const org = await apiRequest("GET", `/organizations/${orgId}`, { signal: controller.signal });
      const canManage = org.role === "super_admin" || org.role === "administrator";
      const isCurrent = getState().activeOrganizationId === org.id;

      clear(container);
      const headerActions = [];
      if (!isCurrent) {
        headerActions.push(
          el(
            "button",
            {
              type: "button",
              className: "btn ds-btn-secondary btn-sm",
              on: {
                click: () => {
                  setActiveOrganization(org.id);
                  showToast(`Working in ${org.name}.`, { variant: "success" });
                  renderPage();
                },
              },
            },
            "Switch to this organization"
          )
        );
      }
      if (canManage) {
        headerActions.push(
          el(
            "button",
            {
              type: "button",
              className: "btn ds-btn-primary btn-sm",
              on: {
                click: () =>
                  openEditOrgModal(org, {
                    onSaved: async () => {
                      if (typeof refreshSession === "function") await refreshSession({ preferredOrgId: org.id });
                      await renderPage();
                    },
                  }),
              },
            },
            "Edit profile"
          )
        );
      }

      container.appendChild(
        el("header", { className: "ds-page-header" }, [
          el("div", { className: "ds-breadcrumb" }, [
            el("a", { href: "#/organizations" }, "Organizations"),
            "/",
            el("span", {}, org.name),
          ]),
          el("div", { className: "d-flex align-items-start justify-content-between gap-3 flex-wrap" }, [
            el("div", {}, [
              el("h1", { id: "page-heading", tabindex: "-1" }, org.name),
              el("div", { className: "d-flex align-items-center gap-2 flex-wrap mt-2" }, [
                el("span", { className: "ds-key-chip" }, org.slug),
                isCurrent ? createBadge({ label: "Active organization", tone: "success", iconName: "check2" }) : null,
                createBadge({
                  label: roleMeta(org.role).label,
                  tone: roleMeta(org.role).tone,
                  iconName: roleMeta(org.role).icon,
                }),
              ]),
            ]),
            el("div", { className: "d-flex align-items-center gap-2" }, headerActions),
          ]),
        ])
      );

      container.appendChild(
        el("section", { className: "ds-panel mb-4" }, [
          el("div", { className: "ds-panel-header" }, [
            el("h2", { className: "ds-card-heading" }, "Profile"),
          ]),
          el("div", { className: "ds-panel-body row g-3" }, [
            el("div", { className: "col-md-6" }, [
              el("div", { className: "ds-meta" }, "Description"),
              el("div", {}, org.description || "No description"),
            ]),
            el("div", { className: "col-md-3" }, [
              el("div", { className: "ds-meta" }, "Created by"),
              el("div", {}, org.created_by ? org.created_by.full_name : "—"),
            ]),
            el("div", { className: "col-md-3" }, [
              el("div", { className: "ds-meta" }, "Members"),
              el("div", { className: "ds-mono fw-semibold" }, String(org.member_count)),
            ]),
            el("div", { className: "col-md-6" }, [
              el("div", { className: "ds-meta" }, "Created"),
              el("div", { className: "ds-meta" }, formatDateTime(org.created_at)),
            ]),
            el("div", { className: "col-md-6" }, [
              el("div", { className: "ds-meta" }, "Updated"),
              el("div", { className: "ds-meta" }, formatDateTime(org.updated_at)),
            ]),
          ]),
        ])
      );

      // Members section
      const membersBody = el("div", {});
      const loadMembers = async () => {
        clear(membersBody);
        membersBody.appendChild(createLoadingState("Loading members…"));
        try {
          const data = await apiRequest("GET", `/organizations/${org.id}/members`, {
            query: memberQuery,
            signal: controller.signal,
          });
          clear(membersBody);
          if (!data.items || data.items.length === 0) {
            membersBody.appendChild(
              createEmptyState({
                title: "No members found",
                description: "Adjust filters or add an existing DataSync user.",
                iconName: "people",
              })
            );
            return;
          }

          const tbody = el("tbody", {});
          for (const member of data.items) {
            const meta = roleMeta(member.role);
            const actionsCell = canManage
              ? el("td", { className: "text-end" }, [
                  el("div", { className: "d-inline-flex gap-1" }, [
                    el(
                      "button",
                      {
                        type: "button",
                        className: "btn ds-btn-secondary btn-sm",
                        on: {
                          click: () =>
                            openChangeRoleModal(org.id, member, {
                              onSaved: async (changedUserId) => {
                                if (changedUserId === getState().user?.id && typeof refreshSession === "function") {
                                  await refreshSession({ preferredOrgId: org.id });
                                }
                                await renderPage();
                              },
                            }),
                        },
                      },
                      "Change role"
                    ),
                    el(
                      "button",
                      {
                        type: "button",
                        className: "btn ds-btn-secondary btn-sm",
                        on: {
                          click: async () => {
                            const ok = await confirmDialog({
                              title: `Remove ${member.full_name}?`,
                              message: `${member.email} will lose access on their next request. Historical comments, exception history, and audit entries remain.`,
                              confirmLabel: "Remove member",
                              danger: true,
                            });
                            if (!ok) return;
                            try {
                              await apiRequest("DELETE", `/organizations/${org.id}/members/${member.user_id}`);
                              showToast(`${member.full_name} removed from ${org.name}.`, { variant: "success" });
                              if (member.user_id === getState().user?.id) {
                                if (typeof refreshSession === "function") await refreshSession();
                                window.location.hash = "#/organizations";
                                return;
                              }
                              await renderPage();
                            } catch (err) {
                              showToast(err.message || "Unable to remove member.", { variant: "danger" });
                            }
                          },
                        },
                      },
                      "Remove"
                    ),
                  ]),
                ])
              : el("td", {});

            tbody.appendChild(
              el("tr", {}, [
                el("td", {}, [
                  el("div", { className: "fw-semibold" }, member.full_name),
                  el("div", { className: "ds-meta" }, member.email),
                ]),
                el("td", {}, createBadge({ label: meta.label, tone: meta.tone, iconName: meta.icon })),
                el(
                  "td",
                  {},
                  createBadge({
                    label: member.is_active ? "Active" : "Inactive",
                    tone: member.is_active ? "success" : "danger",
                    iconName: member.is_active ? "check-circle" : "slash-circle",
                  })
                ),
                el("td", { className: "ds-meta ds-tabular" }, formatDateOnly(member.created_at)),
                actionsCell,
              ])
            );
          }

          membersBody.appendChild(
            el("div", { className: "ds-table-wrap" }, [
              el("table", { className: "ds-table" }, [
                el("thead", {}, [
                  el("tr", {}, [
                    el("th", {}, "Member"),
                    el("th", {}, "Role"),
                    el("th", {}, "Status"),
                    el("th", {}, "Joined"),
                    el("th", { className: "text-end" }, canManage ? "Actions" : ""),
                  ]),
                ]),
                tbody,
              ]),
            ])
          );
          membersBody.appendChild(
            createPagination({
              page: data.page,
              pageSize: data.page_size,
              total: data.total,
              pages: data.pages,
              onPageChange: (p) => {
                memberQuery.page = p;
                loadMembers();
              },
            })
          );
        } catch (err) {
          if (err && err.name === "AbortError") return;
          clear(membersBody);
          membersBody.appendChild(
            createErrorState({ message: err.message, requestId: err.requestId, onRetry: loadMembers })
          );
        }
      };

      const searchInput = el("input", {
        type: "search",
        className: "form-control form-control-sm",
        placeholder: "Search members…",
        "aria-label": "Search members",
      });
      const roleFilter = el(
        "select",
        { className: "form-select form-select-sm", "aria-label": "Filter by role" },
        [
          el("option", { value: "" }, "All roles"),
          el("option", { value: "administrator" }, "Administrator"),
          el("option", { value: "analyst" }, "Analyst"),
          el("option", { value: "viewer" }, "Viewer"),
        ]
      );
      const statusFilter = el(
        "select",
        { className: "form-select form-select-sm", "aria-label": "Filter by status" },
        [
          el("option", { value: "" }, "All statuses"),
          el("option", { value: "true" }, "Active"),
          el("option", { value: "false" }, "Inactive"),
        ]
      );

      let timer = null;
      searchInput.addEventListener("input", () => {
        window.clearTimeout(timer);
        timer = window.setTimeout(() => {
          memberQuery.q = searchInput.value.trim();
          memberQuery.page = 1;
          loadMembers();
        }, 250);
      });
      roleFilter.addEventListener("change", () => {
        memberQuery.role = roleFilter.value;
        memberQuery.page = 1;
        loadMembers();
      });
      statusFilter.addEventListener("change", () => {
        memberQuery.is_active = statusFilter.value;
        memberQuery.page = 1;
        loadMembers();
      });

      const addBtn = canManage
        ? el(
            "button",
            {
              type: "button",
              className: "btn ds-btn-primary btn-sm",
              on: { click: () => openAddMemberModal(org.id, { onAdded: renderPage }) },
            },
            [icon("person-plus", "me-1"), "Add member"]
          )
        : null;

      container.appendChild(
        el("section", { className: "ds-panel" }, [
          el("div", { className: "ds-panel-header" }, [
            el("h2", { className: "ds-card-heading" }, `Members (${org.member_count})`),
            addBtn,
          ]),
          el("div", { className: "ds-filter-bar" }, [
            el("div", { className: "flex-grow-1" }, searchInput),
            roleFilter,
            statusFilter,
          ]),
          membersBody,
        ])
      );

      await loadMembers();
    } catch (err) {
      if (err && err.name === "AbortError") return;
      clear(container);
      container.appendChild(
        createErrorState({
          title: err.status === 404 ? "Organization not found" : "Unable to load organization",
          message: err.message,
          requestId: err.requestId,
          onRetry: err.status === 404 ? null : renderPage,
        })
      );
    }
  };

  renderPage();
  return () => controller.abort();
}
