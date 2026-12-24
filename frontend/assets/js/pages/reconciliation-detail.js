/* P09 — Reconciliation job detail, results browser, and snapshots (#/reconciliation/:jobId).
 * Note: Generate Report action is intentionally deferred to Phase 10 per delivery plan.
 */

import { apiRequest } from "../api.js";
import { createEmptyState, createErrorState, createLoadingState } from "../components/data-state.js";
import { downloadReportFile } from "../components/download-report.js";
import { createPagination } from "../components/pagination.js";
import { createBadge } from "../components/status-badge.js";
import { showToast } from "../components/toast.js";
import {
  classificationMeta,
  detailTypeLabel,
  exceptionStatusMeta,
  formatDateTime,
  formatDurationMs,
  formatPercent,
  formatUtcTitle,
  jobStatusMeta,
  scenarioMeta,
} from "../format.js";
import { canGenerateReports, canRunReconciliation } from "../permissions.js";
import { getState } from "../state.js";
import { clear, el, icon, setBusy } from "../ui.js";

const CLASSIFICATION_KEYS = [
  { key: "", label: "All" },
  { key: "matched", label: "Matched" },
  { key: "mismatched", label: "Mismatched" },
  { key: "missing_in_a", label: "Missing in A" },
  { key: "missing_in_b", label: "Missing in B" },
  { key: "duplicate", label: "Duplicate" },
  { key: "invalid", label: "Invalid" },
  { key: "unprocessed", label: "Unprocessed" },
];

function renderRawValue(val) {
  if (val === null || val === undefined || val === "") {
    return el("span", { className: "ds-raw-empty" }, "Empty");
  }
  const text = String(val);
  const copyBtn = el(
    "button",
    {
      type: "button",
      className: "btn btn-link btn-sm p-0 ms-2 align-baseline text-decoration-none",
      "aria-label": "Copy value",
      on: {
        click: () => {
          if (navigator.clipboard && navigator.clipboard.writeText) {
            navigator.clipboard.writeText(text).then(
              () => showToast("Value copied.", { variant: "info" }),
              () => showToast("Could not copy value.", { variant: "warning" })
            );
          }
        },
      },
    },
    [icon("clipboard")]
  );
  return el("div", { className: "d-flex align-items-start justify-content-between gap-1" }, [
    el("span", { className: "ds-raw-value" }, text),
    copyBtn,
  ]);
}

function renderRowNumbers(nums) {
  if (!Array.isArray(nums) || nums.length === 0) return "—";
  return `[${nums.join(", ")}]`;
}

function renderSnapshotSections(job) {
  const cfg = job.config_snapshot || {};
  const fields = Array.isArray(cfg.fields) ? cfg.fields : [];
  const ignored = cfg.ignored_columns || {};
  const snapA = job.dataset_a_snapshot || {};
  const snapB = job.dataset_b_snapshot || {};

  const cfgRows = el("tbody", {});
  for (const f of fields) {
    let extra = "—";
    if (f.comparison_type === "number" && f.numeric_tolerance !== null && f.numeric_tolerance !== undefined) {
      extra = `Tolerance: ${f.numeric_tolerance}`;
    } else if (f.comparison_type === "date") {
      extra = Array.isArray(f.date_formats) && f.date_formats.length ? f.date_formats.join(", ") : "Built-in parsers";
    }
    cfgRows.appendChild(
      el("tr", {}, [
        el("td", { className: "ds-tabular" }, String(f.position)),
        el("td", { className: "ds-mono" }, f.dataset_a_column),
        el("td", { className: "ds-mono" }, f.dataset_b_column),
        el("td", {}, f.is_key ? "Yes" : "No"),
        el("td", {}, f.comparison_type),
        el("td", {}, f.normalize_whitespace ? "Yes" : "No"),
        el("td", {}, f.normalize_case ? "Yes" : "No"),
        el("td", {}, f.is_required ? "Yes" : "No"),
        el("td", { className: "ds-mono ds-meta" }, extra),
      ])
    );
  }

  const renderDatasetCard = (title, snap) =>
    el("div", { className: "col-md-6" }, [
      el("div", { className: "border rounded p-3 h-100" }, [
        el("div", { className: "fw-semibold mb-2" }, `${title}: ${snap.name || "—"}`),
        el("dl", { className: "row small mb-0" }, [
          el("dt", { className: "col-sm-5 ds-meta" }, "Filename"),
          el("dd", { className: "col-sm-7 ds-mono" }, snap.original_filename || "—"),
          el("dt", { className: "col-sm-5 ds-meta" }, "Format"),
          el("dd", { className: "col-sm-7" }, String(snap.file_format || "—").toUpperCase()),
          snap.sheet_name ? el("dt", { className: "col-sm-5 ds-meta" }, "Sheet") : null,
          snap.sheet_name ? el("dd", { className: "col-sm-7 ds-mono" }, snap.sheet_name) : null,
          el("dt", { className: "col-sm-5 ds-meta" }, "Rows / Columns"),
          el("dd", { className: "col-sm-7 ds-tabular" }, `${snap.row_count ?? "—"} / ${snap.column_count ?? "—"}`),
          el("dt", { className: "col-sm-5 ds-meta" }, "SHA-256"),
          el("dd", { className: "col-sm-7 ds-mono text-break" }, snap.file_sha256 || "—"),
        ]),
      ]),
    ]);

  return el("div", { className: "mt-4" }, [
    el("details", { className: "ds-snapshot-panel" }, [
      el("summary", {}, [
        el("span", {}, "Configuration snapshot"),
        icon("chevron-down"),
      ]),
      el("div", { className: "ds-snapshot-body" }, [
        el(
          "p",
          { className: "ds-meta mb-3" },
          "This is the configuration stored with the job; editing the mapping later does not change it."
        ),
        el("div", { className: "table-responsive mb-3" }, [
          el("table", { className: "table table-sm ds-table mb-0" }, [
            el("thead", {}, [
              el("tr", {}, [
                el("th", { scope: "col" }, "Pos"),
                el("th", { scope: "col" }, "Dataset A"),
                el("th", { scope: "col" }, "Dataset B"),
                el("th", { scope: "col" }, "Key"),
                el("th", { scope: "col" }, "Type"),
                el("th", { scope: "col" }, "Trim WS"),
                el("th", { scope: "col" }, "Case"),
                el("th", { scope: "col" }, "Req"),
                el("th", { scope: "col" }, "Options"),
              ]),
            ]),
            cfgRows,
          ]),
        ]),
        el("div", { className: "row g-2 small" }, [
          el("div", { className: "col-md-6" }, [
            el("span", { className: "ds-meta" }, "Ignored columns (A): "),
            Array.isArray(ignored.a) && ignored.a.length ? ignored.a.join(", ") : "None.",
          ]),
          el("div", { className: "col-md-6" }, [
            el("span", { className: "ds-meta" }, "Ignored columns (B): "),
            Array.isArray(ignored.b) && ignored.b.length ? ignored.b.join(", ") : "None.",
          ]),
        ]),
      ]),
    ]),
    el("details", { className: "ds-snapshot-panel" }, [
      el("summary", {}, [
        el("span", {}, "Dataset snapshots"),
        icon("chevron-down"),
      ]),
      el("div", { className: "ds-snapshot-body" }, [
        el("div", { className: "row g-3" }, [
          renderDatasetCard("Dataset A", snapA),
          renderDatasetCard("Dataset B", snapB),
        ]),
      ]),
    ]),
    el("details", { className: "ds-snapshot-panel" }, [
      el("summary", {}, [
        el("span", {}, "Run details"),
        icon("chevron-down"),
      ]),
      el("div", { className: "ds-snapshot-body" }, [
        el("dl", { className: "row small mb-0" }, [
          el("dt", { className: "col-sm-3 ds-meta" }, "Created by"),
          el("dd", { className: "col-sm-9" }, job.created_by ? job.created_by.full_name : "—"),
          el("dt", { className: "col-sm-3 ds-meta" }, "Created"),
          el("dd", { className: "col-sm-9 ds-tabular", title: formatUtcTitle(job.created_at) }, formatDateTime(job.created_at)),
          el("dt", { className: "col-sm-3 ds-meta" }, "Started"),
          el("dd", { className: "col-sm-9 ds-tabular", title: formatUtcTitle(job.started_at) }, formatDateTime(job.started_at)),
          el("dt", { className: "col-sm-3 ds-meta" }, "Completed"),
          el("dd", { className: "col-sm-9 ds-tabular", title: formatUtcTitle(job.completed_at) }, formatDateTime(job.completed_at)),
          job.failed_at ? el("dt", { className: "col-sm-3 ds-meta" }, "Failed") : null,
          job.failed_at
            ? el("dd", { className: "col-sm-9 ds-tabular", title: formatUtcTitle(job.failed_at) }, formatDateTime(job.failed_at))
            : null,
          el("dt", { className: "col-sm-3 ds-meta" }, "Duration"),
          el("dd", { className: "col-sm-9 ds-tabular" }, formatDurationMs(job.duration_ms)),
          el("dt", { className: "col-sm-3 ds-meta" }, "Attempts / Retries"),
          el("dd", { className: "col-sm-9 ds-tabular" }, `${job.attempt_count} attempts · ${job.retry_count} retries`),
        ]),
      ]),
    ]),
  ]);
}

export function mountReconciliationDetail({ root, params }) {
  clear(root);
  const st = getState();
  const canCreate = canRunReconciliation(st.activeRole);
  const canReport = canGenerateReports(st.activeRole);
  const jobId = params.jobId;
  const controller = new AbortController();

  let pollTimer = null;
  let lastStatus = null;
  let currentJob = null;
  let expandedRows = new Set();

  const resultsQuery = {
    classification: "",
    q: "",
    sort_by: "id",
    sort_order: "asc",
    page: 1,
    page_size: 20,
  };

  const liveRegion = el("div", { className: "visually-hidden", role: "status", "aria-live": "polite" });
  const reportBanner = el("div", { className: "ds-alert ds-alert-success mb-3", role: "status" });
  reportBanner.hidden = true;
  const container = el("div", {});
  const resultsSection = el("div", {});
  const snapshotsSection = el("div", {});

  root.appendChild(liveRegion);
  root.appendChild(container);
  root.appendChild(reportBanner);
  root.appendChild(resultsSection);
  root.appendChild(snapshotsSection);

  const stopPolling = () => {
    if (pollTimer !== null) {
      clearTimeout(pollTimer);
      pollTimer = null;
    }
  };

  const loadResults = async (tableWrap = null) => {
    if (!currentJob || currentJob.status !== "completed") return;
    if (tableWrap) {
      tableWrap.classList.add("ds-is-dimmed");
      tableWrap.setAttribute("aria-busy", "true");
    }
    try {
      const data = await apiRequest("GET", `/reconciliation/${jobId}/results`, {
        org: true,
        query: resultsQuery,
        signal: controller.signal,
      });
      renderResultsPanel(currentJob, data);
    } catch (err) {
      if (err && err.name === "AbortError") return;
      clear(resultsSection);
      resultsSection.appendChild(
        createErrorState({
          title: "Unable to load results",
          message: err.message || "Please try again.",
          requestId: err.requestId,
          onRetry: () => loadResults(),
        })
      );
    }
  };

  const renderResultsPanel = (job, data) => {
    clear(resultsSection);
    expandedRows = new Set();
    const counts = job.counts || {};

    const countForKey = (key) => {
      if (!key) return job.result_count ?? 0;
      return counts[key] ?? 0;
    };

    const classStrip = el(
      "div",
      { className: "ds-classification-strip mb-3", role: "group", "aria-label": "Filter results by classification" },
      CLASSIFICATION_KEYS.map((item) => {
        const isActive = resultsQuery.classification === item.key;
        const meta = item.key ? classificationMeta(item.key) : null;
        return el(
          "button",
          {
            type: "button",
            className: "ds-filter-chip",
            "aria-pressed": isActive ? "true" : "false",
            on: {
              click: () => {
                resultsQuery.classification = item.key;
                resultsQuery.page = 1;
                loadResults(tableWrap);
              },
            },
          },
          [
            meta ? icon(meta.icon) : null,
            item.label,
            el("span", { className: "ds-tabular opacity-75" }, `(${countForKey(item.key)})`),
          ]
        );
      })
    );

    const searchInput = el("input", {
      type: "search",
      className: "form-control form-control-sm",
      placeholder: "Search record key…",
      value: resultsQuery.q,
      "aria-label": "Search record key",
    });
    const sortSelect = el(
      "select",
      { className: "form-select form-select-sm", "aria-label": "Sort results" },
      [
        el("option", { value: "id", selected: resultsQuery.sort_by === "id" }, "Result order"),
        el("option", { value: "record_key", selected: resultsQuery.sort_by === "record_key" }, "Record key"),
        el("option", { value: "classification", selected: resultsQuery.sort_by === "classification" }, "Classification"),
        el("option", { value: "difference_count", selected: resultsQuery.sort_by === "difference_count" }, "Difference count"),
      ]
    );
    const sortOrderBtn = el(
      "button",
      {
        type: "button",
        className: "btn ds-btn-secondary btn-sm",
        "aria-label": `Toggle sort direction (currently ${resultsQuery.sort_order})`,
        on: {
          click: () => {
            resultsQuery.sort_order = resultsQuery.sort_order === "asc" ? "desc" : "asc";
            resultsQuery.page = 1;
            loadResults(tableWrap);
          },
        },
      },
      [icon(resultsQuery.sort_order === "asc" ? "sort-up" : "sort-down")]
    );
    const pageSizeSelect = el(
      "select",
      { className: "form-select form-select-sm", "aria-label": "Results per page" },
      [10, 20, 50, 100].map((size) =>
        el("option", { value: String(size), selected: resultsQuery.page_size === size }, `${size} / page`)
      )
    );

    const toolbar = el(
      "div",
      { className: "ds-panel p-3 mb-3 d-flex flex-wrap gap-2 align-items-center justify-content-between" },
      [
        el("div", { className: "d-flex flex-wrap gap-2 align-items-center" }, [
          el("div", { className: "ds-filter-search" }, [searchInput]),
          el("button", {
            type: "button",
            className: "btn ds-btn-secondary btn-sm",
            on: {
              click: () => {
                resultsQuery.q = searchInput.value.trim();
                resultsQuery.page = 1;
                loadResults(tableWrap);
              },
            },
          }, "Search"),
          sortSelect,
          sortOrderBtn,
          pageSizeSelect,
        ]),
        el("button", { type: "button", className: "btn ds-btn-secondary btn-sm", on: { click: () => loadResults(tableWrap) } }, [
          icon("arrow-clockwise", "me-1"),
          "Refresh results",
        ]),
      ]
    );

    searchInput.addEventListener("keydown", (event) => {
      if (event.key === "Enter") {
        event.preventDefault();
        resultsQuery.q = searchInput.value.trim();
        resultsQuery.page = 1;
        loadResults(tableWrap);
      }
    });
    sortSelect.addEventListener("change", () => {
      resultsQuery.sort_by = sortSelect.value;
      resultsQuery.page = 1;
      loadResults(tableWrap);
    });
    pageSizeSelect.addEventListener("change", () => {
      resultsQuery.page_size = Number(pageSizeSelect.value);
      resultsQuery.page = 1;
      loadResults(tableWrap);
    });

    const tableWrap = el("div", {});

    if (!data.items || data.items.length === 0) {
      const label = resultsQuery.classification ? classificationMeta(resultsQuery.classification).label : "";
      tableWrap.appendChild(
        createEmptyState({
          title: resultsQuery.classification ? `No ${label} results in this job` : "No results match your filter",
          description: resultsQuery.q ? "Try clearing the record key search." : "No result groups were found.",
          iconName: "table",
          action: el(
            "button",
            {
              type: "button",
              className: "btn ds-btn-secondary btn-sm",
              on: {
                click: () => {
                  resultsQuery.classification = "";
                  resultsQuery.q = "";
                  resultsQuery.page = 1;
                  loadResults();
                },
              },
            },
            "Show all results"
          ),
        })
      );
    } else {
      const tbody = el("tbody", {});
      for (const r of data.items) {
        const cMeta = classificationMeta(r.classification);
        const detailRowId = `ds-res-detail-${r.id}`;
        const detailRow = el("tr", { id: detailRowId }, []);
        detailRow.hidden = true;

        const details = Array.isArray(r.details) ? r.details : [];
        const detailContent =
          r.classification === "matched"
            ? el("div", { className: "ds-meta text-success" }, [
                icon("check-circle", "me-1"),
                "No differences were found for this record.",
              ])
            : el("div", { className: "table-responsive" }, [
                el("table", { className: "table table-sm mb-0" }, [
                  el("thead", {}, [
                    el("tr", {}, [
                      el("th", { scope: "col" }, "Field"),
                      el("th", { scope: "col" }, "Detail type"),
                      el("th", { scope: "col" }, "Dataset A value"),
                      el("th", { scope: "col" }, "Dataset B value"),
                      el("th", { scope: "col" }, "Difference description"),
                    ]),
                  ]),
                  el(
                    "tbody",
                    {},
                    details.map((d) =>
                      el("tr", {}, [
                        el("td", { className: "ds-mono" }, d.field_name || "Record-level"),
                        el("td", {}, detailTypeLabel(d.detail_type)),
                        el("td", {}, [renderRawValue(d.dataset_a_value)]),
                        el("td", {}, [renderRawValue(d.dataset_b_value)]),
                        el("td", {}, d.difference_description),
                      ])
                    )
                  ),
                ]),
              ]);

        detailRow.appendChild(
          el("td", { colspan: 7, className: "ds-detail-panel" }, [
            el("div", { className: "d-flex flex-wrap gap-3 align-items-center justify-content-between mb-2 small" }, [
              el("div", { className: "d-flex flex-wrap gap-2 align-items-center" }, [
                r.record_key
                  ? el("span", { className: "ds-key-chip" }, r.record_key)
                  : el("span", { className: "ds-raw-empty" }, "No usable key"),
                el("span", { className: "ds-meta ds-tabular" }, `A: ${renderRowNumbers(r.row_numbers_a)} · B: ${renderRowNumbers(r.row_numbers_b)}`),
              ]),
              r.exception_id
                ? el("a", { href: `#/exceptions/${r.exception_id}`, className: "text-decoration-none" }, `Exception #${r.exception_id}`)
                : null,
            ]),
            detailContent,
          ])
        );

        const toggleBtn = el(
          "button",
          {
            type: "button",
            className: "btn ds-btn-secondary btn-sm",
            "aria-expanded": "false",
            "aria-controls": detailRowId,
            "aria-label": `Show details for record ${r.record_key || r.id}`,
          },
          [icon("chevron-right")]
        );
        toggleBtn.addEventListener("click", () => {
          const isOpen = expandedRows.has(r.id);
          if (isOpen) expandedRows.delete(r.id);
          else expandedRows.add(r.id);
          detailRow.hidden = isOpen;
          toggleBtn.setAttribute("aria-expanded", isOpen ? "false" : "true");
          clear(toggleBtn);
          toggleBtn.appendChild(icon(isOpen ? "chevron-right" : "chevron-down"));
        });

        const excCell = r.exception_id
          ? el("div", { className: "d-flex align-items-center gap-2 flex-wrap" }, [
              createBadge({
                label: exceptionStatusMeta(r.exception_status).label,
                tone: exceptionStatusMeta(r.exception_status).tone,
              }),
              el("a", { href: `#/exceptions/${r.exception_id}`, className: "small text-decoration-none" }, "Investigate"),
            ])
          : "—";

        tbody.appendChild(
          el("tr", {}, [
            el("td", {}, [toggleBtn]),
            el("td", {}, [
              r.record_key
                ? el("span", { className: "ds-key-chip", title: r.record_key }, r.record_key)
                : el("span", { className: "ds-raw-empty" }, "No usable key"),
            ]),
            el("td", {}, [createBadge({ label: cMeta.label, tone: cMeta.tone, iconName: cMeta.icon })]),
            el("td", { className: "ds-tabular" }, String(r.difference_count)),
            el("td", { className: "ds-mono ds-meta" }, renderRowNumbers(r.row_numbers_a)),
            el("td", { className: "ds-mono ds-meta" }, renderRowNumbers(r.row_numbers_b)),
            el("td", {}, [excCell]),
          ])
        );
        tbody.appendChild(detailRow);
      }

      tableWrap.appendChild(
        el("div", { className: "ds-panel p-0 overflow-hidden" }, [
          el("div", { className: "table-responsive" }, [
            el("table", { className: "table ds-table mb-0" }, [
              el("thead", {}, [
                el("tr", {}, [
                  el("th", { scope: "col" }, " "),
                  el("th", { scope: "col" }, "Record key"),
                  el("th", { scope: "col" }, "Classification"),
                  el("th", { scope: "col" }, "Diffs"),
                  el("th", { scope: "col" }, "Dataset A rows"),
                  el("th", { scope: "col" }, "Dataset B rows"),
                  el("th", { scope: "col" }, "Exception"),
                ]),
              ]),
              tbody,
            ]),
          ]),
        ])
      );
      tableWrap.appendChild(
        createPagination({
          page: data.page,
          pageSize: data.page_size,
          total: data.total,
          pages: data.pages,
          onPageChange: (nextPage) => {
            resultsQuery.page = nextPage;
            loadResults(tableWrap);
          },
        })
      );
    }

    resultsSection.appendChild(classStrip);
    resultsSection.appendChild(toolbar);
    resultsSection.appendChild(tableWrap);
  };

  const renderJob = (job) => {
    currentJob = job;
    clear(container);
    const sMeta = jobStatusMeta(job.status);

    const actions = [
      el("button", { type: "button", className: "btn ds-btn-secondary btn-sm", on: { click: () => loadJob(false) } }, [
        icon("arrow-clockwise", "me-1"),
        "Refresh",
      ]),
    ];
    if (job.status === "completed" && canReport) {
      const triggerBtn = el(
        "button",
        {
          type: "button",
          className: "btn ds-btn-secondary btn-sm dropdown-toggle",
          "data-bs-toggle": "dropdown",
          "aria-expanded": "false",
        },
        [icon("file-earmark-bar-graph", "me-1"), "Generate report"]
      );
      const triggerGenerate = async (fmt) => {
        setBusy(triggerBtn, true, `Generating ${fmt.toUpperCase()}…`, "Generate report");
        try {
          const created = await apiRequest("POST", "/reports", {
            org: true,
            body: { job_id: job.id, format: fmt },
          });
          clear(reportBanner);
          reportBanner.hidden = false;
          const dlBtn = el(
            "button",
            {
              type: "button",
              className: "btn ds-btn-primary btn-sm",
              on: {
                click: async () => {
                  setBusy(dlBtn, true, "Downloading…", "Download");
                  try {
                    await downloadReportFile(created.id, created.download_filename);
                    showToast("Download started.", { variant: "success" });
                  } catch (err) {
                    showToast(err.message || "Download failed.", { variant: "danger" });
                  } finally {
                    setBusy(dlBtn, false, "", "Download");
                  }
                },
              },
            },
            "Download"
          );
          reportBanner.appendChild(
            el("div", { className: "d-flex flex-wrap justify-content-between align-items-center gap-2" }, [
              el("div", {}, [
                el("strong", {}, `Report ready: ${created.download_filename}`),
                created.row_limit_applied
                  ? el("div", { className: "small" }, `PDF detail lines capped at ${created.row_limit_applied}.`)
                  : null,
              ]),
              el("div", { className: "d-flex gap-2 align-items-center" }, [
                dlBtn,
                el("a", { href: `#/reports?job_id=${job.id}`, className: "btn ds-btn-secondary btn-sm" }, "Open Reports"),
              ]),
            ])
          );
          showToast("Report generated.", { variant: "success" });
        } catch (err) {
          showToast(err.message || "Report generation failed.", { variant: "danger" });
        } finally {
          triggerBtn.disabled = false;
          clear(triggerBtn);
          triggerBtn.appendChild(icon("file-earmark-bar-graph", "me-1"));
          triggerBtn.appendChild(document.createTextNode("Generate report"));
        }
      };
      actions.push(
        el("div", { className: "dropdown" }, [
          triggerBtn,
          el("ul", { className: "dropdown-menu dropdown-menu-end" }, [
            el("li", {}, [el("button", { type: "button", className: "dropdown-item", on: { click: () => triggerGenerate("xlsx") } }, "XLSX (complete workbook)")]),
            el("li", {}, [el("button", { type: "button", className: "dropdown-item", on: { click: () => triggerGenerate("csv") } }, "CSV (complete flat rows)")]),
            el("li", {}, [el("button", { type: "button", className: "dropdown-item", on: { click: () => triggerGenerate("pdf") } }, "PDF (summary; max 500 detail lines)")]),
          ]),
        ])
      );
    }
    if (canCreate) {
      actions.push(
        el("a", { href: "#/reconciliation/new", className: "btn ds-btn-primary btn-sm" }, [
          icon("plus-lg", "me-1"),
          "New reconciliation",
        ])
      );
    }

    container.appendChild(
      el("header", { className: "ds-page-header d-flex align-items-start justify-content-between gap-3 flex-wrap" }, [
        el("div", {}, [
          el("nav", { "aria-label": "Breadcrumb", className: "ds-meta mb-1" }, [
            el("a", { href: "#/reconciliation", className: "text-decoration-none" }, "Reconciliation"),
            " / ",
            job.name,
          ]),
          el("div", { className: "d-flex align-items-center gap-2 flex-wrap" }, [
            el("h1", { id: "page-heading", tabindex: "-1", className: "mb-0" }, job.name),
            createBadge({ label: sMeta.label, tone: sMeta.tone, iconName: sMeta.icon }),
          ]),
          el(
            "p",
            { className: "ds-meta mt-2 mb-0" },
            `${scenarioMeta(job.scenario).label} · Created by ${job.created_by ? job.created_by.full_name : "—"} on ${formatDateTime(job.created_at)}`
          ),
        ]),
        el("div", { className: "d-flex gap-2 flex-wrap" }, actions),
      ])
    );

    if (job.status === "queued" || job.status === "running") {
      clear(resultsSection);
      const retryNote =
        job.status === "queued" && job.retry_count > 0 && job.next_attempt_at
          ? ` Retrying after a transient failure. Next attempt at ${formatDateTime(job.next_attempt_at)} (retry ${job.retry_count} of 3).`
          : "";
      container.appendChild(
        el("div", { className: "ds-alert ds-alert-info mb-3", role: "status" }, [
          icon(job.status === "running" ? "arrow-repeat" : "clock", "me-2"),
          job.status === "queued"
            ? `Waiting for a worker to pick up this job.${retryNote}`
            : `The worker is processing this job (attempt ${job.attempt_count}). Results appear all at once when it finishes.`,
        ])
      );
    } else if (job.status === "failed") {
      clear(resultsSection);
      container.appendChild(
        el("section", { className: "ds-alert ds-alert-danger mb-3", role: "alert" }, [
          el("div", { className: "fw-semibold mb-1" }, "Reconciliation failed"),
          el("div", { className: "mb-2" }, job.error_message || "The job failed before completion."),
          el(
            "div",
            { className: "small" },
            `Failed at ${formatDateTime(job.failed_at)} after ${job.attempt_count} attempt(s). No results were stored for this job. Review the message, correct the cause, and create a new job.`
          ),
        ])
      );
    } else if (job.status === "completed") {
      const totalRows = (job.rows_a ?? 0) + (job.rows_b ?? 0);
      container.appendChild(
        el("section", { className: "ds-kpi-strip mb-3", "aria-label": "Job summary metrics" }, [
          el("div", { className: "ds-kpi-card" }, [
            el("div", { className: "ds-kpi-label" }, "Success rate"),
            el("div", { className: "ds-kpi-value" }, formatPercent(job.success_rate)),
            el("div", { className: "ds-meta mt-1" }, job.success_rate === null ? "No result groups" : "Matched / total groups"),
          ]),
          el("div", { className: "ds-kpi-card" }, [
            el("div", { className: "ds-kpi-label" }, "Result groups"),
            el("div", { className: "ds-kpi-value" }, String(job.result_count ?? 0)),
            el("div", { className: "ds-meta mt-1" }, `${job.counts ? job.counts.matched : 0} matched`),
          ]),
          el("div", { className: "ds-kpi-card" }, [
            el("div", { className: "ds-kpi-label" }, "Rows checked"),
            el("div", { className: "ds-kpi-value" }, String(totalRows)),
            el("div", { className: "ds-meta mt-1" }, `A: ${job.rows_a ?? 0} · B: ${job.rows_b ?? 0}`),
          ]),
          el("div", { className: "ds-kpi-card" }, [
            el("div", { className: "ds-kpi-label" }, "Attempts"),
            el("div", { className: "ds-kpi-value" }, String(job.attempt_count)),
            el("div", { className: "ds-meta mt-1" }, `Duration: ${formatDurationMs(job.duration_ms)}`),
          ]),
        ])
      );
    }

    clear(snapshotsSection);
    snapshotsSection.appendChild(renderSnapshotSections(job));
  };

  const loadJob = async (background = false) => {
    stopPolling();
    if (!background) {
      clear(container);
      container.appendChild(createLoadingState("Loading reconciliation job…"));
    }
    try {
      const job = await apiRequest("GET", `/reconciliation/${jobId}`, {
        org: true,
        signal: controller.signal,
      });
      if (lastStatus && lastStatus !== job.status) {
        liveRegion.textContent = `Reconciliation job status changed to ${jobStatusMeta(job.status).label}.`;
      }
      const becameCompleted = lastStatus !== "completed" && job.status === "completed";
      lastStatus = job.status;
      renderJob(job);

      if (becameCompleted) {
        await loadResults();
      } else if (job.status === "queued" || job.status === "running") {
        if (document.visibilityState === "visible") {
          pollTimer = setTimeout(() => loadJob(true), 3000);
        }
      }
    } catch (err) {
      if (err && err.name === "AbortError") return;
      if (background && currentJob) {
        if (document.visibilityState === "visible") {
          pollTimer = setTimeout(() => loadJob(true), 5000);
        }
        return;
      }
      clear(container);
      if (err.status === 404) {
        container.appendChild(
          el("section", { className: "ds-panel" }, [
            el("div", { className: "ds-state-block" }, [
              el("h1", { id: "page-heading", tabindex: "-1" }, "Job not found"),
              el("p", { className: "ds-meta mt-2" }, "This reconciliation job does not exist in the active organization."),
              el("a", { href: "#/reconciliation", className: "btn ds-btn-primary btn-sm mt-2" }, "Back to reconciliation"),
            ]),
          ])
        );
        return;
      }
      container.appendChild(
        createErrorState({
          title: "Unable to load reconciliation job",
          message: err.message || "Please try again.",
          requestId: err.requestId,
          onRetry: () => loadJob(false),
        })
      );
    }
  };

  const onVisibilityChange = () => {
    if (document.visibilityState === "visible") {
      if (currentJob && (currentJob.status === "queued" || currentJob.status === "running")) {
        loadJob(true);
      }
    } else {
      stopPolling();
    }
  };
  document.addEventListener("visibilitychange", onVisibilityChange);

  loadJob(false);

  return () => {
    stopPolling();
    document.removeEventListener("visibilitychange", onVisibilityChange);
    controller.abort();
  };
}
