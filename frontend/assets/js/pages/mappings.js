/* P07 — Column mappings list page (#/mappings). */

import { apiRequest } from "../api.js";
import { confirmDialog } from "../components/confirm-dialog.js";
import { createEmptyState, createErrorState, createLoadingState } from "../components/data-state.js";
import { createPagination } from "../components/pagination.js";
import { createBadge } from "../components/status-badge.js";
import { showToast } from "../components/toast.js";
import { formatDateTime, formatUtcTitle, SCENARIO_OPTIONS, scenarioMeta } from "../format.js";
import { canManageMappings } from "../permissions.js";
import { getState } from "../state.js";
import { clear, el, icon, setBusy } from "../ui.js";

export function openDuplicateMappingDialog({ mapping, onDuplicated }) {
  const modalEl = el(
    "div",
    {
      className: "modal fade",
      tabindex: "-1",
      role: "dialog",
      "aria-modal": "true",
      "aria-labelledby": "ds-dup-map-title",
    },
    []
  );
  const nameInput = el("input", {
    id: "ds-dup-map-name",
    type: "text",
    className: "form-control",
    value: `${mapping.name} copy`.slice(0, 150),
    maxlength: 150,
    required: true,
  });
  const errEl = el("div", { className: "ds-field-error mt-1", role: "alert" });
  errEl.hidden = true;
  const submitBtn = el("button", { type: "submit", className: "btn ds-btn-primary" }, "Duplicate mapping");

  const form = el(
    "form",
    {
      on: {
        submit: async (event) => {
          event.preventDefault();
          const newName = nameInput.value.trim();
          if (newName.length < 2 || newName.length > 150) {
            errEl.textContent = "Mapping name must be between 2 and 150 characters.";
            errEl.hidden = false;
            nameInput.focus();
            return;
          }
          errEl.hidden = true;
          setBusy(submitBtn, true, "Duplicating…", "Duplicate mapping");
          try {
            const created = await apiRequest("POST", `/mappings/${mapping.id}/duplicate`, {
              org: true,
              body: { name: newName },
            });
            showToast(`Created copy "${created.name}".`, { variant: "success" });
            if (bsModal) bsModal.hide();
            if (typeof onDuplicated === "function") onDuplicated(created);
          } catch (err) {
            errEl.textContent = err.message || "Could not duplicate mapping.";
            errEl.hidden = false;
            setBusy(submitBtn, false, "", "Duplicate mapping");
          }
        },
      },
    },
    [
      el("div", { className: "modal-body" }, [
        el("p", { className: "ds-meta mb-3" }, `Source mapping: ${mapping.name}`),
        el("div", { className: "mb-2" }, [
          el("label", { for: "ds-dup-map-name", className: "form-label" }, "New mapping name"),
          nameInput,
          errEl,
        ]),
      ]),
      el("div", { className: "modal-footer" }, [
        el("button", { type: "button", className: "btn ds-btn-secondary", "data-bs-dismiss": "modal" }, "Cancel"),
        submitBtn,
      ]),
    ]
  );

  modalEl.appendChild(
    el("div", { className: "modal-dialog modal-dialog-centered" }, [
      el("div", { className: "modal-content" }, [
        el("div", { className: "modal-header" }, [
          el("h2", { id: "ds-dup-map-title", className: "ds-card-heading" }, "Duplicate mapping"),
          el("button", { type: "button", className: "btn-close", "data-bs-dismiss": "modal", "aria-label": "Close" }),
        ]),
        form,
      ]),
    ])
  );

  document.body.appendChild(modalEl);
  const bsModal = window.bootstrap ? new window.bootstrap.Modal(modalEl) : null;
  modalEl.addEventListener("hidden.bs.modal", () => modalEl.remove());
  modalEl.addEventListener("shown.bs.modal", () => {
    nameInput.focus();
    nameInput.select();
  });
  if (bsModal) bsModal.show();
}

export function mountMappings({ root }) {
  clear(root);
  const st = getState();
  const canEdit = canManageMappings(st.activeRole);
  const controller = new AbortController();
  const query = {
    q: "",
    scenario: "",
    sort_by: "updated_at",
    sort_order: "desc",
    page: 1,
    page_size: 20,
  };

  const headerActions = canEdit
    ? [
        el("a", { href: "#/mappings/new", className: "btn ds-btn-primary" }, [
          icon("plus-lg", "me-1"),
          "New mapping",
        ]),
      ]
    : [];

  const header = el(
    "header",
    { className: "ds-page-header d-flex align-items-start justify-content-between gap-3 flex-wrap" },
    [
      el("div", {}, [
        el("div", { className: "ds-eyebrow" }, "Workspace"),
        el("h1", { id: "page-heading", tabindex: "-1" }, "Column mappings"),
        el(
          "p",
          { className: "ds-page-subtitle mb-0" },
          "Mappings describe how two exports relate. Jobs keep a snapshot, so editing a mapping never rewrites history."
        ),
      ]),
      el("div", {}, headerActions),
    ]
  );

  const searchInput = el("input", {
    type: "search",
    className: "form-control form-control-sm",
    placeholder: "Search name or description…",
    "aria-label": "Search mappings",
  });
  const scenarioFilter = el(
    "select",
    { className: "form-select form-select-sm", "aria-label": "Filter by scenario" },
    [
      el("option", { value: "" }, "All scenarios"),
      ...SCENARIO_OPTIONS.map((opt) => el("option", { value: opt.value }, opt.label)),
    ]
  );
  const sortSelect = el(
    "select",
    { className: "form-select form-select-sm", "aria-label": "Sort mappings" },
    [
      el("option", { value: "updated_at:desc" }, "Recently updated"),
      el("option", { value: "name:asc" }, "Name (A–Z)"),
      el("option", { value: "created_at:desc" }, "Newest"),
    ]
  );

  const clearFilters = () => {
    query.q = "";
    query.scenario = "";
    query.page = 1;
    searchInput.value = "";
    scenarioFilter.value = "";
    load();
  };

  const listArea = el("div", {});

  const load = async () => {
    clear(listArea);
    listArea.appendChild(createLoadingState("Loading column mappings…"));
    try {
      const data = await apiRequest("GET", "/mappings", {
        org: true,
        query,
        signal: controller.signal,
      });
      clear(listArea);
      if (!data.items || data.items.length === 0) {
        const hasFilters = Boolean(query.q || query.scenario);
        listArea.appendChild(
          createEmptyState({
            title: hasFilters ? "No mappings match these filters" : "No mappings yet",
            description: hasFilters
              ? "Try adjusting your search or scenario filter."
              : canEdit
              ? "Create a mapping profile to define key fields and comparison rules for two datasets."
              : "No column mappings have been created in this organization yet.",
            iconName: "diagram-2",
            action: hasFilters
              ? el("button", { type: "button", className: "btn ds-btn-secondary btn-sm", on: { click: clearFilters } }, "Clear filters")
              : canEdit
              ? el("a", { href: "#/mappings/new", className: "btn ds-btn-primary btn-sm" }, "New mapping")
              : null,
          })
        );
        return;
      }

      const tbody = el("tbody", {});
      for (const m of data.items) {
        const keys = Array.isArray(m.key_fields) ? m.key_fields : [];
        const visibleKeys = keys.slice(0, 3);
        const extraKeys = keys.length - visibleKeys.length;
        const keyCell = el("div", { className: "d-flex flex-wrap gap-1 align-items-center" }, [
          ...visibleKeys.map((k) => el("span", { className: "ds-key-chip", title: k }, k)),
          extraKeys > 0 ? el("span", { className: "ds-meta" }, `+${extraKeys}`) : null,
        ]);

        const rowHref = canEdit ? `#/mappings/${m.id}/edit` : `#/mappings/${m.id}`;
        const menuItems = [
          el("li", {}, [
            el("a", { className: "dropdown-item", href: `#/mappings/${m.id}` }, [
              icon("eye", "me-2"),
              "View details",
            ]),
          ]),
        ];
        if (canEdit) {
          menuItems.push(
            el("li", {}, [
              el("a", { className: "dropdown-item", href: `#/mappings/${m.id}/edit` }, [
                icon("pencil", "me-2"),
                "Edit",
              ]),
            ]),
            el("li", {}, [
              el(
                "button",
                {
                  type: "button",
                  className: "dropdown-item",
                  on: {
                    click: () =>
                      openDuplicateMappingDialog({
                        mapping: m,
                        onDuplicated: (created) => {
                          window.location.hash = `#/mappings/${created.id}`;
                        },
                      }),
                  },
                },
                [icon("copy", "me-2"), "Duplicate"]
              ),
            ]),
            el("li", {}, [el("hr", { className: "dropdown-divider" })]),
            el("li", {}, [
              el(
                "button",
                {
                  type: "button",
                  className: "dropdown-item text-danger",
                  on: {
                    click: async () => {
                      const ok = await confirmDialog({
                        title: `Delete "${m.name}"?`,
                        message:
                          "Existing reconciliation jobs keep their saved configuration and are not affected. Only this reusable mapping is removed.",
                        confirmLabel: "Delete mapping",
                        danger: true,
                      });
                      if (!ok) return;
                      try {
                        await apiRequest("DELETE", `/mappings/${m.id}`, { org: true });
                        showToast(`Deleted mapping "${m.name}".`, { variant: "success" });
                        load();
                      } catch (err) {
                        showToast(err.message || "Could not delete mapping.", { variant: "danger" });
                      }
                    },
                  },
                },
                [icon("trash", "me-2"), "Delete"]
              ),
            ])
          );
        }

        tbody.appendChild(
          el("tr", {}, [
            el("td", {}, [
              el("a", { href: rowHref, className: "fw-semibold text-decoration-none" }, m.name),
              m.description
                ? el("div", { className: "ds-meta text-truncate", title: m.description }, m.description)
                : null,
            ]),
            el("td", {}, [createBadge({ label: scenarioMeta(m.scenario).label, tone: "neutral" })]),
            el("td", { className: "ds-tabular" }, String(m.field_count)),
            el("td", {}, keyCell),
            el("td", {}, m.created_by ? m.created_by.full_name : "—"),
            el("td", { className: "ds-tabular", title: formatUtcTitle(m.updated_at) }, formatDateTime(m.updated_at)),
            el("td", { className: "text-end" }, [
              el("div", { className: "dropdown" }, [
                el(
                  "button",
                  {
                    type: "button",
                    className: "btn ds-btn-secondary btn-sm",
                    "data-bs-toggle": "dropdown",
                    "aria-expanded": "false",
                    "aria-label": `Actions for ${m.name}`,
                  },
                  [icon("three-dots-vertical")]
                ),
                el("ul", { className: "dropdown-menu dropdown-menu-end" }, menuItems),
              ]),
            ]),
          ])
        );
      }

      const table = el("div", { className: "table-responsive" }, [
        el("table", { className: "table ds-table mb-0" }, [
          el("thead", {}, [
            el("tr", {}, [
              el("th", { scope: "col" }, "Mapping"),
              el("th", { scope: "col" }, "Scenario"),
              el("th", { scope: "col" }, "Fields"),
              el("th", { scope: "col" }, "Key fields"),
              el("th", { scope: "col" }, "Created by"),
              el("th", { scope: "col" }, "Updated"),
              el("th", { scope: "col", className: "text-end" }, "Actions"),
            ]),
          ]),
          tbody,
        ]),
      ]);

      listArea.appendChild(el("div", { className: "ds-panel p-0 overflow-hidden" }, [table]));
      listArea.appendChild(
        createPagination({
          page: data.page,
          pageSize: data.page_size,
          total: data.total,
          pages: data.pages,
          onPageChange: (nextPage) => {
            query.page = nextPage;
            load();
          },
        })
      );
    } catch (err) {
      if (err && err.name === "AbortError") return;
      clear(listArea);
      listArea.appendChild(
        createErrorState({
          title: "Unable to load column mappings",
          message: err.message || "Please try again.",
          requestId: err.requestId,
          onRetry: load,
        })
      );
    }
  };

  let searchTimer = null;
  searchInput.addEventListener("input", () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => {
      query.q = searchInput.value.trim();
      query.page = 1;
      load();
    }, 250);
  });
  scenarioFilter.addEventListener("change", () => {
    query.scenario = scenarioFilter.value;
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

  const filterBar = el(
    "div",
    { className: "ds-panel p-3 mb-3 d-flex flex-wrap gap-2 align-items-center justify-content-between" },
    [
      el("div", { className: "d-flex flex-wrap gap-2 align-items-center flex-grow-1" }, [
        el("div", { className: "ds-filter-search" }, [searchInput]),
        el("div", {}, [scenarioFilter]),
        el("div", {}, [sortSelect]),
      ]),
      el(
        "button",
        { type: "button", className: "btn ds-btn-secondary btn-sm", on: { click: load } },
        [icon("arrow-clockwise", "me-1"), "Refresh"]
      ),
    ]
  );

  root.appendChild(header);
  root.appendChild(filterBar);
  root.appendChild(listArea);
  load();

  return () => {
    clearTimeout(searchTimer);
    controller.abort();
  };
}
