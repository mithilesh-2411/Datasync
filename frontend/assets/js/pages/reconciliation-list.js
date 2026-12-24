/* P09 — Reconciliation jobs list page (#/reconciliation). */

import { apiRequest } from "../api.js";
import { createEmptyState, createErrorState, createLoadingState } from "../components/data-state.js";
import { createPagination } from "../components/pagination.js";
import { createBadge } from "../components/status-badge.js";
import {
  formatDateTime,
  formatPercent,
  formatUtcTitle,
  jobStatusMeta,
  SCENARIO_OPTIONS,
  scenarioMeta,
} from "../format.js";
import { canRunReconciliation } from "../permissions.js";
import { getState } from "../state.js";
import { clear, el, icon } from "../ui.js";

export function mountReconciliationList({ root }) {
  clear(root);
  const st = getState();
  const canCreate = canRunReconciliation(st.activeRole);
  const controller = new AbortController();
  let pollTimer = null;
  let lastItems = [];

  const query = {
    q: "",
    status: "",
    scenario: "",
    sort_by: "created_at",
    sort_order: "desc",
    page: 1,
    page_size: 20,
  };

  const headerActions = canCreate
    ? [
        el("a", { href: "#/reconciliation/new", className: "btn ds-btn-primary" }, [
          icon("plus-lg", "me-1"),
          "New reconciliation",
        ]),
      ]
    : [];

  const header = el(
    "header",
    { className: "ds-page-header d-flex align-items-start justify-content-between gap-3 flex-wrap" },
    [
      el("div", {}, [
        el("div", { className: "ds-eyebrow" }, "Workspace"),
        el("h1", { id: "page-heading", tabindex: "-1" }, "Reconciliation results"),
        el(
          "p",
          { className: "ds-page-subtitle mb-0" },
          "Every run keeps its own results and exception trail."
        ),
      ]),
      el("div", {}, headerActions),
    ]
  );

  const staleBanner = el("div", { className: "ds-alert ds-alert-info mb-3", role: "status" });
  staleBanner.hidden = true;

  const searchInput = el("input", {
    type: "search",
    className: "form-control form-control-sm",
    placeholder: "Search job name…",
    "aria-label": "Search reconciliation jobs",
  });
  const statusFilter = el(
    "select",
    { className: "form-select form-select-sm", "aria-label": "Filter by status" },
    [
      el("option", { value: "" }, "All statuses"),
      el("option", { value: "queued" }, "Queued"),
      el("option", { value: "running" }, "Running"),
      el("option", { value: "completed" }, "Completed"),
      el("option", { value: "failed" }, "Failed"),
    ]
  );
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
    { className: "form-select form-select-sm", "aria-label": "Sort jobs" },
    [
      el("option", { value: "created_at:desc" }, "Newest"),
      el("option", { value: "name:asc" }, "Name (A–Z)"),
      el("option", { value: "completed_at:desc" }, "Recently completed"),
      el("option", { value: "success_rate:desc" }, "Highest success rate"),
    ]
  );

  const listArea = el("div", {});

  const clearFilters = () => {
    query.q = "";
    query.status = "";
    query.scenario = "";
    query.page = 1;
    searchInput.value = "";
    statusFilter.value = "";
    scenarioFilter.value = "";
    load(false);
  };

  const stopPolling = () => {
    if (pollTimer !== null) {
      clearTimeout(pollTimer);
      pollTimer = null;
    }
  };

  const schedulePolling = () => {
    stopPolling();
    const hasActive = lastItems.some((j) => j.status === "queued" || j.status === "running");
    if (hasActive && document.visibilityState === "visible") {
      pollTimer = setTimeout(() => load(true), 5000);
    }
  };

  const renderTable = (data) => {
    clear(listArea);
    if (!data.items || data.items.length === 0) {
      const hasFilters = Boolean(query.q || query.status || query.scenario);
      listArea.appendChild(
        createEmptyState({
          title: hasFilters ? "No reconciliations match these filters" : "No reconciliations yet",
          description: hasFilters
            ? "Try adjusting your search or filter selections."
            : canCreate
            ? "Create a reconciliation job to compare two datasets with a column mapping."
            : "No reconciliation jobs have been run in this organization yet.",
          iconName: "arrow-left-right",
          action: hasFilters
            ? el("button", { type: "button", className: "btn ds-btn-secondary btn-sm", on: { click: clearFilters } }, "Clear filters")
            : canCreate
            ? el("a", { href: "#/reconciliation/new", className: "btn ds-btn-primary btn-sm" }, "New reconciliation")
            : null,
        })
      );
      return;
    }

    const tbody = el("tbody", {});
    for (const j of data.items) {
      const sMeta = jobStatusMeta(j.status);
      const nameA = j.dataset_a ? j.dataset_a.name : "Dataset A";
      const nameB = j.dataset_b ? j.dataset_b.name : "Dataset B";
      tbody.appendChild(
        el("tr", {}, [
          el("td", {}, [
            el("a", { href: `#/reconciliation/${j.id}`, className: "fw-semibold text-decoration-none" }, j.name),
            el("div", { className: "ds-meta" }, scenarioMeta(j.scenario).label),
          ]),
          el("td", {}, [createBadge({ label: sMeta.label, tone: sMeta.tone, iconName: sMeta.icon })]),
          el("td", { title: `${nameA} ↔ ${nameB}` }, `${nameA} ↔ ${nameB}`),
          el("td", { className: "ds-tabular" }, j.result_count !== null && j.result_count !== undefined ? String(j.result_count) : "—"),
          el("td", { className: "ds-tabular" }, formatPercent(j.success_rate)),
          el("td", { className: "ds-tabular", title: formatUtcTitle(j.created_at) }, formatDateTime(j.created_at)),
          el("td", { className: "ds-tabular", title: formatUtcTitle(j.completed_at) }, formatDateTime(j.completed_at)),
        ])
      );
    }

    const table = el("div", { className: "table-responsive" }, [
      el("table", { className: "table ds-table mb-0" }, [
        el("thead", {}, [
          el("tr", {}, [
            el("th", { scope: "col" }, "Job"),
            el("th", { scope: "col" }, "Status"),
            el("th", { scope: "col" }, "Datasets"),
            el("th", { scope: "col" }, "Result groups"),
            el("th", { scope: "col" }, "Success rate"),
            el("th", { scope: "col" }, "Created"),
            el("th", { scope: "col" }, "Completed"),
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
          load(false);
        },
      })
    );
  };

  const load = async (background = false) => {
    stopPolling();
    if (!background) {
      clear(listArea);
      listArea.appendChild(createLoadingState("Loading reconciliation jobs…"));
    }
    try {
      const data = await apiRequest("GET", "/reconciliation", {
        org: true,
        query,
        signal: controller.signal,
      });
      staleBanner.hidden = true;
      lastItems = data.items || [];
      renderTable(data);
      schedulePolling();
    } catch (err) {
      if (err && err.name === "AbortError") return;
      if (background && lastItems.length > 0) {
        staleBanner.textContent = "Background refresh failed — showing last loaded jobs.";
        staleBanner.hidden = false;
        schedulePolling();
        return;
      }
      clear(listArea);
      listArea.appendChild(
        createErrorState({
          title: "Unable to load reconciliation jobs",
          message: err.message || "Please try again.",
          requestId: err.requestId,
          onRetry: () => load(false),
        })
      );
    }
  };

  const onVisibilityChange = () => {
    if (document.visibilityState === "visible") {
      if (lastItems.some((j) => j.status === "queued" || j.status === "running")) {
        load(true);
      }
    } else {
      stopPolling();
    }
  };
  document.addEventListener("visibilitychange", onVisibilityChange);

  let searchTimer = null;
  searchInput.addEventListener("input", () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => {
      query.q = searchInput.value.trim();
      query.page = 1;
      load(false);
    }, 250);
  });
  statusFilter.addEventListener("change", () => {
    query.status = statusFilter.value;
    query.page = 1;
    load(false);
  });
  scenarioFilter.addEventListener("change", () => {
    query.scenario = scenarioFilter.value;
    query.page = 1;
    load(false);
  });
  sortSelect.addEventListener("change", () => {
    const [sortBy, sortOrder] = sortSelect.value.split(":");
    query.sort_by = sortBy;
    query.sort_order = sortOrder;
    query.page = 1;
    load(false);
  });

  const filterBar = el(
    "div",
    { className: "ds-panel p-3 mb-3 d-flex flex-wrap gap-2 align-items-center justify-content-between" },
    [
      el("div", { className: "d-flex flex-wrap gap-2 align-items-center flex-grow-1" }, [
        el("div", { className: "ds-filter-search" }, [searchInput]),
        el("div", {}, [statusFilter]),
        el("div", {}, [scenarioFilter]),
        el("div", {}, [sortSelect]),
      ]),
      el(
        "button",
        { type: "button", className: "btn ds-btn-secondary btn-sm", on: { click: () => load(false) } },
        [icon("arrow-clockwise", "me-1"), "Refresh"]
      ),
    ]
  );

  root.appendChild(header);
  root.appendChild(staleBanner);
  root.appendChild(filterBar);
  root.appendChild(listArea);
  load(false);

  return () => {
    stopPolling();
    clearTimeout(searchTimer);
    document.removeEventListener("visibilitychange", onVisibilityChange);
    controller.abort();
  };
}
