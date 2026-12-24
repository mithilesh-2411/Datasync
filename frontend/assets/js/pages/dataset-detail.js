/* P05 — Dataset detail, column profile, validation summary, and raw preview (#/datasets/:datasetId). */

import { apiRequest } from "../api.js";
import { confirmDialog } from "../components/confirm-dialog.js";
import { createErrorState, createLoadingState } from "../components/data-state.js";
import { applyServerErrors, clearFieldError, createAlertBox, showFieldError } from "../components/form.js";
import { createPagination } from "../components/pagination.js";
import { createBadge } from "../components/status-badge.js";
import { showToast } from "../components/toast.js";
import { formatBytes, formatDateTime } from "../format.js";
import { canUploadDatasets } from "../permissions.js";
import { getState } from "../state.js";
import { clear, el, icon } from "../ui.js";

function openEditDatasetModal(ds, { onSaved }) {
  const alertBox = createAlertBox();
  const nameInput = el("input", {
    id: "edit-ds-name",
    type: "text",
    className: "form-control",
    value: ds.name,
    maxlength: 150,
    required: true,
  });
  const nameError = el("div", { id: "edit-ds-name-error", className: "ds-field-error", role: "alert" });
  nameError.hidden = true;

  const descInput = el("textarea", {
    id: "edit-ds-desc",
    className: "form-control",
    rows: 3,
    maxlength: 500,
  });
  descInput.value = ds.description || "";
  const descError = el("div", { id: "edit-ds-desc-error", className: "ds-field-error", role: "alert" });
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
          if (nextName.length < 2) {
            showFieldError(nameInput, nameError, "Dataset name must be at least 2 characters.");
            nameInput.focus();
            return;
          }
          if (nextName !== ds.name) payload.name = nextName;
          if (nextDesc !== (ds.description || null)) payload.description = nextDesc;
          if (Object.keys(payload).length === 0) {
            if (bsModal) bsModal.hide();
            return;
          }
          saveBtn.disabled = true;
          saveBtn.textContent = "Saving…";
          try {
            await apiRequest("PATCH", `/datasets/${ds.id}`, { org: true, body: payload });
            if (bsModal) bsModal.hide();
            showToast("Dataset updated.", { variant: "success" });
            await onSaved();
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
          el("label", { for: "edit-ds-name", className: "form-label" }, "Dataset name"),
          nameInput,
          nameError,
        ]),
        el("div", {}, [
          el("label", { for: "edit-ds-desc", className: "form-label" }, "Description"),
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
    { className: "modal fade", tabindex: "-1", role: "dialog", "aria-modal": "true", "aria-labelledby": "edit-ds-title" },
    [
      el("div", { className: "modal-dialog modal-dialog-centered" }, [
        el("div", { className: "modal-content" }, [
          el("div", { className: "modal-header" }, [
            el("h2", { id: "edit-ds-title", className: "ds-card-heading" }, "Edit dataset details"),
            el("button", { type: "button", className: "btn-close", "data-bs-dismiss": "modal", "aria-label": "Close" }),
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

export function mountDatasetDetail({ root, params }) {
  clear(root);
  const datasetId = Number(params.datasetId);
  const canEdit = canUploadDatasets(getState().activeRole);
  const controller = new AbortController();
  const previewState = { page: 1, page_size: 25 };

  const container = el("div", {}, [createLoadingState("Loading dataset…")]);
  root.appendChild(container);

  const loadAll = async () => {
    try {
      const ds = await apiRequest("GET", `/datasets/${datasetId}`, {
        org: true,
        signal: controller.signal,
      });
      clear(container);

      const headerActions = [
        el("a", { href: "#/datasets", className: "btn ds-btn-secondary btn-sm" }, "Back to datasets"),
      ];
      if (canEdit) {
        headerActions.push(
          el(
            "button",
            {
              type: "button",
              className: "btn ds-btn-secondary btn-sm",
              on: { click: () => openEditDatasetModal(ds, { onSaved: loadAll }) },
            },
            "Edit details"
          )
        );
        headerActions.push(
          el(
            "button",
            {
              type: "button",
              className: "btn btn-outline-danger btn-sm",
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
                    window.location.hash = "#/datasets";
                  } catch (err) {
                    showToast(err.message || "Unable to delete dataset.", { variant: "danger" });
                  }
                },
              },
            },
            "Delete dataset"
          )
        );
      }

      container.appendChild(
        el("header", { className: "ds-page-header" }, [
          el("div", { className: "ds-breadcrumb" }, [
            el("a", { href: "#/datasets" }, "Datasets"),
            "/",
            el("span", {}, ds.name),
          ]),
          el("div", { className: "d-flex align-items-start justify-content-between gap-3 flex-wrap" }, [
            el("div", {}, [
              el("h1", { id: "page-heading", tabindex: "-1" }, ds.name),
              el("div", { className: "d-flex align-items-center gap-2 flex-wrap mt-2" }, [
                createBadge({
                  label: ds.file_format.toUpperCase(),
                  tone: ds.file_format === "xlsx" ? "success" : "info",
                  iconName: ds.file_format === "xlsx" ? "file-earmark-excel" : "filetype-csv",
                }),
                el("span", { className: "ds-key-chip" }, ds.original_filename),
                el(
                  "span",
                  { className: "ds-meta" },
                  `Uploaded by ${ds.uploaded_by ? ds.uploaded_by.full_name : "Unknown"} · ${formatDateTime(ds.created_at)}`
                ),
              ]),
            ]),
            el("div", { className: "d-flex align-items-center gap-2 flex-wrap" }, headerActions),
          ]),
        ])
      );

      container.appendChild(
        el("div", { className: "ds-alert ds-alert-info mb-4", role: "note" }, [
          icon("shield-check", "mt-1"),
          el("span", {}, "Source file is immutable. Preview and reconciliation read this file as stored; nothing on this page edits it."),
        ])
      );

      const shaShort = ds.file_sha256 ? `${ds.file_sha256.slice(0, 16)}…` : "—";
      const copyBtn = el(
        "button",
        {
          type: "button",
          className: "btn ds-btn-secondary btn-sm ms-2",
          on: {
            click: async () => {
              try {
                await navigator.clipboard.writeText(ds.file_sha256);
                showToast("SHA-256 copied to clipboard.", { variant: "success" });
              } catch (_err) {
                showToast("Clipboard copy failed.", { variant: "danger" });
              }
            },
          },
        },
        "Copy"
      );

      // Metadata panel
      container.appendChild(
        el("section", { className: "ds-panel mb-4" }, [
          el("div", { className: "ds-panel-header" }, [
            el("h2", { className: "ds-card-heading" }, "Metadata"),
          ]),
          el("div", { className: "ds-panel-body row g-3" }, [
            el("div", { className: "col-md-4" }, [
              el("div", { className: "ds-meta" }, "Description"),
              el("div", {}, ds.description || "No description"),
            ]),
            el("div", { className: "col-md-4" }, [
              el("div", { className: "ds-meta" }, "Format / Sheet"),
              el(
                "div",
                {},
                ds.file_format === "xlsx"
                  ? `Sheet: ${ds.sheet_name || "First worksheet"}`
                  : "Comma-delimited UTF-8"
              ),
            ]),
            el("div", { className: "col-md-4" }, [
              el("div", { className: "ds-meta" }, "File size"),
              el("div", { className: "ds-mono", title: `${ds.file_size_bytes} bytes` }, formatBytes(ds.file_size_bytes)),
            ]),
            el("div", { className: "col-md-6" }, [
              el("div", { className: "ds-meta" }, "SHA-256 checksum"),
              el("div", { className: "d-flex align-items-center" }, [
                el("span", { className: "ds-mono", title: ds.file_sha256 }, shaShort),
                copyBtn,
              ]),
            ]),
            el("div", { className: "col-md-2" }, [
              el("div", { className: "ds-meta" }, "Rows"),
              el("div", { className: "ds-mono fw-semibold" }, String(ds.row_count)),
            ]),
            el("div", { className: "col-md-2" }, [
              el("div", { className: "ds-meta" }, "Columns"),
              el("div", { className: "ds-mono fw-semibold" }, String(ds.column_count)),
            ]),
            el("div", { className: "col-md-2" }, [
              el("div", { className: "ds-meta" }, "Dup. groups / rows"),
              el(
                "div",
                { className: "ds-mono fw-semibold" },
                `${ds.exact_duplicate_group_count} / ${ds.exact_duplicate_row_count}`
              ),
            ]),
          ]),
        ])
      );

      // Validation summary panel
      const vs = ds.validation_summary || { warnings: [], empty_cells: 0, duplicate_samples: [], notes: [] };
      const summaryChildren = [
        el("div", { className: "ds-meta mb-3" }, `Total empty cells: ${vs.empty_cells ?? 0}`),
      ];
      if ((!vs.warnings || vs.warnings.length === 0) && (!vs.duplicate_samples || vs.duplicate_samples.length === 0)) {
        summaryChildren.push(
          el("div", { className: "ds-alert ds-alert-success" }, [
            icon("check-circle", "mt-1"),
            el("span", {}, "No structural warnings detected."),
          ])
        );
      } else {
        if (vs.warnings && vs.warnings.length > 0) {
          summaryChildren.push(
            el(
              "ul",
              { className: "list-unstyled d-grid gap-2 mb-3" },
              vs.warnings.map((w) =>
                el("li", { className: "ds-alert ds-alert-info" }, [
                  icon("exclamation-triangle", "mt-1"),
                  el("span", {}, w.message),
                ])
              )
            )
          );
        }
        if (vs.duplicate_samples && vs.duplicate_samples.length > 0) {
          summaryChildren.push(el("div", { className: "form-label" }, "Exact duplicate row samples"));
          summaryChildren.push(
            el(
              "ul",
              { className: "ds-meta mb-0" },
              vs.duplicate_samples.map((g) =>
                el("li", {}, `Rows ${(g.rows || []).join(", ")} (${g.count} identical rows)`)
              )
            )
          );
        }
      }
      if (vs.notes && vs.notes.length > 0) {
        summaryChildren.push(
          el(
            "div",
            { className: "ds-meta mt-3" },
            vs.notes.join(" ")
          )
        );
      }
      container.appendChild(
        el("section", { className: "ds-panel mb-4" }, [
          el("div", { className: "ds-panel-header" }, [
            el("h2", { className: "ds-card-heading" }, "Validation summary"),
          ]),
          el("div", { className: "ds-panel-body" }, summaryChildren),
        ])
      );

      // Column profile panel
      const colBody = el("tbody", {});
      for (const col of ds.columns || []) {
        const typeCountsText = Object.entries(col.type_counts || {})
          .filter(([, count]) => count > 0)
          .map(([t, count]) => `${t} ${count}`)
          .join(" · ");
        const samplesNode =
          col.sample_values && col.sample_values.length > 0
            ? el(
                "div",
                { className: "d-flex flex-wrap gap-1" },
                col.sample_values.map((v) => el("span", { className: "ds-key-chip" }, v))
              )
            : el("span", { className: "ds-raw-empty" }, "No non-empty values");

        colBody.appendChild(
          el("tr", {}, [
            el("td", { className: "ds-mono ds-meta" }, String(col.position)),
            el("td", { className: "ds-mono fw-semibold" }, col.name),
            el("td", {}, createBadge({ label: col.inferred_type, tone: "neutral" })),
            el("td", { className: "ds-mono ds-tabular" }, String(col.empty_count)),
            el("td", { className: "ds-mono ds-tabular" }, String(col.distinct_count)),
            el("td", { className: "ds-meta" }, typeCountsText || "—"),
            el("td", {}, samplesNode),
          ])
        );
      }
      container.appendChild(
        el("section", { className: "ds-panel mb-4" }, [
          el("div", { className: "ds-panel-header" }, [
            el("h2", { className: "ds-card-heading" }, "Column profile"),
            el("span", { className: "ds-meta" }, "Inferred types are profiling hints only."),
          ]),
          el("div", { className: "ds-table-wrap" }, [
            el("table", { className: "ds-table" }, [
              el("thead", {}, [
                el("tr", {}, [
                  el("th", {}, "#"),
                  el("th", {}, "Column"),
                  el("th", {}, "Inferred type"),
                  el("th", {}, "Empty"),
                  el("th", {}, "Distinct"),
                  el("th", {}, "Type profile"),
                  el("th", {}, "Sample values"),
                ]),
              ]),
              colBody,
            ]),
          ]),
        ])
      );

      // Raw preview panel
      const previewArea = el("div", {});
      const pageSizeSelect = el(
        "select",
        { className: "form-select form-select-sm", "aria-label": "Preview page size" },
        [10, 25, 50, 100].map((size) =>
          el("option", { value: String(size), selected: size === previewState.page_size }, `${size} rows`)
        )
      );

      const loadPreview = async () => {
        clear(previewArea);
        previewArea.appendChild(createLoadingState("Loading preview rows…"));
        try {
          const preview = await apiRequest("GET", `/datasets/${ds.id}/preview`, {
            org: true,
            query: previewState,
            signal: controller.signal,
          });
          clear(previewArea);
          const theadRow = el(
            "tr",
            {},
            preview.columns.map((colName) => el("th", {}, colName))
          );
          const tbody = el(
            "tbody",
            {},
            preview.items.map((row) =>
              el(
                "tr",
                {},
                preview.columns.map((colName) => {
                  const raw = row[colName];
                  if (raw === null || raw === undefined || raw === "") {
                    return el("td", {}, el("span", { className: "ds-raw-empty" }, "Empty"));
                  }
                  return el("td", {}, el("div", { className: "ds-raw-clamp ds-mono", title: String(raw) }, String(raw)));
                })
              )
            )
          );
          previewArea.appendChild(
            el("div", { className: "ds-table-wrap", tabindex: "0" }, [
              el("table", { className: "ds-table" }, [el("thead", {}, [theadRow]), tbody]),
            ])
          );
          previewArea.appendChild(
            createPagination({
              page: preview.page,
              pageSize: preview.page_size,
              total: preview.total,
              pages: preview.pages,
              onPageChange: (p) => {
                previewState.page = p;
                loadPreview();
              },
            })
          );
        } catch (err) {
          if (err && err.name === "AbortError") return;
          clear(previewArea);
          previewArea.appendChild(
            createErrorState({ message: err.message, requestId: err.requestId, onRetry: loadPreview })
          );
        }
      };

      pageSizeSelect.addEventListener("change", () => {
        previewState.page_size = Number(pageSizeSelect.value);
        previewState.page = 1;
        loadPreview();
      });

      container.appendChild(
        el("section", { className: "ds-panel" }, [
          el("div", { className: "ds-panel-header flex-wrap" }, [
            el("div", {}, [
              el("h2", { className: "ds-card-heading" }, "Preview raw rows"),
              el("div", { className: "ds-meta" }, "Values shown exactly as stored. Empty cells are labelled Empty."),
            ]),
            pageSizeSelect,
          ]),
          previewArea,
        ])
      );

      await loadPreview();
    } catch (err) {
      if (err && err.name === "AbortError") return;
      clear(container);
      container.appendChild(
        createErrorState({
          title: err.status === 404 ? "Dataset not found" : "Unable to load dataset",
          message: err.message,
          requestId: err.requestId,
          onRetry: err.status === 404 ? null : loadAll,
        })
      );
    }
  };

  loadAll();
  return () => controller.abort();
}
