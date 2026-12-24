/* P05 — Dataset list page (#/datasets). */

import { apiRequest } from "../api.js";
import { confirmDialog } from "../components/confirm-dialog.js";
import { createEmptyState, createErrorState, createLoadingState } from "../components/data-state.js";
import { createPagination } from "../components/pagination.js";
import { createBadge } from "../components/status-badge.js";
import { showToast } from "../components/toast.js";
import { formatBytes, formatDateTime } from "../format.js";
import { canUploadDatasets } from "../permissions.js";
import { getState } from "../state.js";
import { clear, el, icon } from "../ui.js";

function showDatasetInUseModal(err) {
  const details = Array.isArray(err.details) ? err.details : [];
  const modalEl = el(
    "div",
    { className: "modal fade", tabindex: "-1", role: "dialog", "aria-modal": "true", "aria-labelledby": "ds-in-use-title" },
    [
      el("div", { className: "modal-dialog modal-dialog-centered" }, [
        el("div", { className: "modal-content" }, [
          el("div", { className: "modal-header" }, [
            el("h2", { id: "ds-in-use-title", className: "ds-card-heading" }, "Dataset cannot be deleted"),
            el("button", { type: "button", className: "btn-close", "data-bs-dismiss": "modal", "aria-label": "Close" }),
          ]),
          el("div", { className: "modal-body" }, [
            el(
              "p",
              { className: "mb-2" },
              "This dataset is used by reconciliation jobs and cannot be deleted. Jobs reference the dataset and its evidence file."
            ),
            details.length
              ? el(
                  "ul",
                  { className: "mb-0 ds-meta" },
                  details.map((d) => el("li", {}, d.message))
                )
              : null,
          ]),
          el("div", { className: "modal-footer" }, [
            el("button", { type: "button", className: "btn ds-btn-primary", "data-bs-dismiss": "modal" }, "Close"),
          ]),
        ]),
      ]),
    ]
  );
  document.body.appendChild(modalEl);
  modalEl.addEventListener("hidden.bs.modal", () => modalEl.remove());
  if (window.bootstrap) new window.bootstrap.Modal(modalEl).show();
}

export function mountDatasets({ root }) {
  clear(root);
  const st = getState();
  const canEdit = canUploadDatasets(st.activeRole);
  const controller = new AbortController();
  const query = { q: "", file_format: "", sort_by: "created_at", sort_order: "desc", page: 1, page_size: 20 };

  const headerActions = canEdit
    ? [
        el("a", { href: "#/datasets/upload", className: "btn ds-btn-primary" }, [
          icon("cloud-arrow-up", "me-1"),
          "Upload dataset",
        ]),
      ]
    : [];

  const header = el(
    "header",
    { className: "ds-page-header d-flex align-items-start justify-content-between gap-3 flex-wrap" },
    [
      el("div", {}, [
        el("div", { className: "ds-eyebrow" }, "Workspace"),
        el("h1", { id: "page-heading", tabindex: "-1" }, "Datasets"),
        el(
          "p",
          { className: "ds-page-subtitle mb-0" },
          "Two files in, one controlled reconciliation out. Uploaded files are kept unchanged."
        ),
      ]),
      el("div", {}, headerActions),
    ]
  );

  const searchInput = el("input", {
    type: "search",
    className: "form-control form-control-sm",
    placeholder: "Search name or filename…",
    "aria-label": "Search datasets",
  });
  const formatFilter = el(
    "select",
    { className: "form-select form-select-sm", "aria-label": "Filter by format" },
    [
      el("option", { value: "" }, "All formats"),
      el("option", { value: "csv" }, "CSV"),
      el("option", { value: "xlsx" }, "XLSX"),
    ]
  );
  const sortSelect = el(
    "select",
    { className: "form-select form-select-sm", "aria-label": "Sort datasets" },
    [
      el("option", { value: "created_at:desc" }, "Newest uploaded"),
      el("option", { value: "name:asc" }, "Name (A–Z)"),
      el("option", { value: "row_count:desc" }, "Most rows"),
      el("option", { value: "file_size_bytes:desc" }, "Largest file"),
    ]
  );

  const listArea = el("div", {});

  const load = async () => {
    clear(listArea);
    listArea.appendChild(createLoadingState("Loading datasets…"));
    try {
      const data = await apiRequest("GET", "/datasets", {
        org: true,
        query,
        signal: controller.signal,
      });
      clear(listArea);
      if (!data.items || data.items.length === 0) {
        const hasFilters = Boolean(query.q || query.file_format);
        listArea.appendChild(
          createEmptyState({
            title: hasFilters ? "No datasets match these filters" : "No datasets yet",
            description: hasFilters
              ? "Try adjusting your search or format filter."
              : canEdit
              ? "Upload a CSV or XLSX file to inspect its columns and prepare for reconciliation."
              : "No datasets have been uploaded in this organization.",
            iconName: "file-earmark-spreadsheet",
            action:
              !hasFilters && canEdit
                ? el("a", { href: "#/datasets/upload", className: "btn ds-btn-primary btn-sm" }, "Upload dataset")
                : null,
          })
        );
        return;
      }

      const tbody = el("tbody", {});
      for (const ds of data.items) {
        const actions = canEdit
          ? el("td", { className: "text-end" }, [
              el(
                "button",
                {
                  type: "button",
                  className: "btn ds-btn-secondary btn-sm",
                  on: {
                    click: async () => {
                      const ok = await confirmDialog({
                        title: `Delete ${ds.name}?`,
                        message: `The stored file (${ds.original_filename}) and its column profile will be permanently deleted. This cannot be undone.`,
                        confirmLabel: "Delete dataset",
                        danger: true,
                      });
                      if (!ok) return;
                      try {
                        await apiRequest("DELETE", `/datasets/${ds.id}`, { org: true });
                        showToast("Dataset deleted.", { variant: "success" });
                        if (data.items.length === 1 && query.page > 1) query.page -= 1;
                        await load();
                      } catch (err) {
                        if (err.code === "dataset_in_use") {
                          showDatasetInUseModal(err);
                        } else {
                          showToast(err.message || "Unable to delete dataset.", { variant: "danger" });
                        }
                      }
                    },
                  },
                },
                "Delete"
              ),
            ])
          : el("td", {});

        tbody.appendChild(
          el("tr", {}, [
            el("td", {}, [
              el("a", { href: `#/datasets/${ds.id}`, className: "fw-semibold" }, ds.name),
              el("div", { className: "ds-mono ds-meta" }, ds.original_filename),
            ]),
            el(
              "td",
              {},
              createBadge({
                label: ds.file_format.toUpperCase(),
                tone: ds.file_format === "xlsx" ? "success" : "info",
                iconName: ds.file_format === "xlsx" ? "file-earmark-excel" : "filetype-csv",
              })
            ),
            el("td", { className: "ds-tabular ds-mono" }, String(ds.row_count)),
            el("td", { className: "ds-tabular ds-mono" }, String(ds.column_count)),
            el(
              "td",
              { className: "ds-tabular ds-meta", title: `${ds.file_size_bytes} bytes` },
              formatBytes(ds.file_size_bytes)
            ),
            el("td", { className: "ds-meta" }, ds.uploaded_by ? ds.uploaded_by.full_name : "—"),
            el("td", { className: "ds-meta ds-tabular" }, formatDateTime(ds.created_at)),
            actions,
          ])
        );
      }

      listArea.appendChild(
        el("div", { className: "ds-table-wrap" }, [
          el("table", { className: "ds-table" }, [
            el("thead", {}, [
              el("tr", {}, [
                el("th", {}, "Dataset"),
                el("th", {}, "Format"),
                el("th", {}, "Rows"),
                el("th", {}, "Cols"),
                el("th", {}, "Size"),
                el("th", {}, "Uploaded by"),
                el("th", {}, "Uploaded at"),
                el("th", { className: "text-end" }, canEdit ? "Actions" : ""),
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
  formatFilter.addEventListener("change", () => {
    query.file_format = formatFilter.value;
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
      formatFilter,
      sortSelect,
    ]),
    listArea,
  ]);

  root.appendChild(header);
  root.appendChild(panel);
  load();

  return () => {
    window.clearTimeout(timer);
    controller.abort();
  };
}
