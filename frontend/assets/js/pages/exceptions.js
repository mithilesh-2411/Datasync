/* P10 — Exception inbox page (#/exceptions). */

import { apiRequest } from "../api.js";
import { createEmptyState, createErrorState, createLoadingState } from "../components/data-state.js";
import { createPagination } from "../components/pagination.js";
import { createBadge } from "../components/status-badge.js";
import {
  EXCEPTION_CATEGORY_OPTIONS,
  EXCEPTION_STATUS_OPTIONS,
  exceptionCategoryMeta,
  exceptionStatusMeta,
  formatDateTime,
  formatUtcTitle,
} from "../format.js";
import { canRunReconciliation } from "../permissions.js";
import { getState } from "../state.js";
import { clear, el, icon } from "../ui.js";

function readQueryFromHash() {
  const rawHash = window.location.hash || "#/exceptions";
  const qs = rawHash.includes("?") ? rawHash.slice(rawHash.indexOf("?") + 1) : "";
  const sp = new URLSearchParams(qs);
  return {
    q: sp.get("q") || "",
    status: sp.get("status") || "",
    category: sp.get("category") || "",
    job_id: sp.get("job_id") || "",
    assignee_id: sp.get("assignee_id") || "",
    unassigned: sp.get("unassigned") === "true",
    date_from: sp.get("date_from") || "",
    date_to: sp.get("date_to") || "",
    sort_by: sp.get("sort_by") || "updated_at",
    sort_order: sp.get("sort_order") || "desc",
    page: Math.max(1, Number(sp.get("page") || "1") || 1),
    page_size: Math.min(100, Math.max(1, Number(sp.get("page_size") || "20") || 20)),
  };
}

function writeHashQuery(query) {
  const sp = new URLSearchParams();
  for (const [k, v] of Object.entries(query)) {
    if (k === "unassigned") {
      if (v) sp.set(k, "true");
    } else if (v !== "" && v !== null && v !== undefined) {
      if (k === "page" && v === 1) continue;
      if (k === "page_size" && v === 20) continue;
      if (k === "sort_by" && v === "updated_at") continue;
      if (k === "sort_order" && v === "desc") continue;
      sp.set(k, String(v));
    }
  }
  const qs = sp.toString();
  window.history.replaceState(null, "", qs ? `#/exceptions?${qs}` : "#/exceptions");
}

export function mountExceptions({ root }) {
  clear(root);
  const st = getState();
  const canCreateJob = canRunReconciliation(st.activeRole);
  const controller = new AbortController();
  const query = readQueryFromHash();
  let lastTotal = 0;

  const header = el("header", { className: "ds-page-header" }, [
    el("div", { className: "ds-eyebrow" }, "Workspace"),
    el("h1", { id: "page-heading", tabindex: "-1" }, "Exceptions"),
    el(
      "p",
      { className: "ds-page-subtitle mb-0" },
      "Every difference has an owner and a trail. Exceptions are created by completed reconciliations and are never deleted."
    ),
  ]);

  const searchInput = el("input", {
    type: "search",
    className: "form-control form-control-sm",
    placeholder: "Search title, key, or #id…",
    value: query.q,
    "aria-label": "Search exceptions",
  });
  const statusSelect = el(
    "select",
    { className: "form-select form-select-sm", "aria-label": "Filter by status" },
    [
      el("option", { value: "" }, "All statuses"),
      ...EXCEPTION_STATUS_OPTIONS.map((o) => el("option", { value: o.value, selected: query.status === o.value }, o.label)),
    ]
  );
  const categorySelect = el(
    "select",
    { className: "form-select form-select-sm", "aria-label": "Filter by category" },
    [
      el("option", { value: "" }, "All categories"),
      ...EXCEPTION_CATEGORY_OPTIONS.map((o) => el("option", { value: o.value, selected: query.category === o.value }, o.label)),
    ]
  );
  const assigneeSelect = el(
    "select",
    { className: "form-select form-select-sm", "aria-label": "Filter by assignee", disabled: query.unassigned },
    [el("option", { value: "" }, "All assignees")]
  );
  const unassignedCheck = el("input", {
    id: "ds-exc-unassigned",
    type: "checkbox",
    className: "form-check-input",
    checked: query.unassigned,
  });
  const sortSelect = el(
    "select",
    { className: "form-select form-select-sm", "aria-label": "Sort exceptions" },
    [
      el("option", { value: "updated_at:desc", selected: query.sort_by === "updated_at" && query.sort_order === "desc" }, "Recently updated"),
      el("option", { value: "created_at:desc", selected: query.sort_by === "created_at" && query.sort_order === "desc" }, "Newest created"),
      el("option", { value: "status:asc", selected: query.sort_by === "status" }, "Status"),
      el("option", { value: "id:asc", selected: query.sort_by === "id" && query.sort_order === "asc" }, "ID ascending"),
      el("option", { value: "id:desc", selected: query.sort_by === "id" && query.sort_order === "desc" }, "ID descending"),
    ]
  );
  const dateFromInput = el("input", {
    type: "date",
    className: "form-control form-control-sm",
    value: query.date_from,
    "aria-label": "Created from date",
  });
  const dateToInput = el("input", {
    type: "date",
    className: "form-control form-control-sm",
    value: query.date_to,
    "aria-label": "Created to date",
  });

  const countLabel = el("div", { className: "ds-meta mb-2" });
  const listArea = el("div", {});

  const clearFilters = () => {
    query.q = "";
    query.status = "";
    query.category = "";
    query.job_id = "";
    query.assignee_id = "";
    query.unassigned = false;
    query.date_from = "";
    query.date_to = "";
    query.page = 1;
    searchInput.value = "";
    statusSelect.value = "";
    categorySelect.value = "";
    assigneeSelect.value = "";
    assigneeSelect.disabled = false;
    unassignedCheck.checked = false;
    dateFromInput.value = "";
    dateToInput.value = "";
    load();
  };

  const hasActiveFilters = () =>
    Boolean(
      query.q ||
        query.status ||
        query.category ||
        query.job_id ||
        query.assignee_id ||
        query.unassigned ||
        query.date_from ||
        query.date_to
    );

  const load = async () => {
    writeHashQuery(query);
    clear(listArea);
    listArea.appendChild(createLoadingState("Loading exceptions…"));

    const apiQuery = {
      q: query.q,
      status: query.status,
      category: query.category,
      job_id: query.job_id,
      date_from: query.date_from,
      date_to: query.date_to,
      sort_by: query.sort_by,
      sort_order: query.sort_order,
      page: query.page,
      page_size: query.page_size,
    };
    // Never send both assignee_id and unassigned=true.
    if (query.unassigned) {
      apiQuery.unassigned = "true";
    } else if (query.assignee_id) {
      apiQuery.assignee_id = query.assignee_id;
    }

    try {
      const data = await apiRequest("GET", "/exceptions", {
        org: true,
        query: apiQuery,
        signal: controller.signal,
      });
      lastTotal = data.total || 0;
      countLabel.textContent = `${lastTotal.toLocaleString()} ${lastTotal === 1 ? "exception matches" : "exceptions match"}`;
      clear(listArea);

      if (!data.items || data.items.length === 0) {
        const filtered = hasActiveFilters();
        listArea.appendChild(
          createEmptyState({
            title: filtered ? "No exceptions match these filters" : "No exceptions yet",
            description: filtered
              ? "Try clearing or adjusting your active filters."
              : canCreateJob
              ? "Exceptions appear automatically when a completed reconciliation finds differences."
              : "No exceptions have been recorded in this organization.",
            iconName: "shield-check",
            action: filtered
              ? el("button", { type: "button", className: "btn ds-btn-secondary btn-sm", on: { click: clearFilters } }, "Clear filters")
              : canCreateJob
              ? el("a", { href: "#/reconciliation/new", className: "btn ds-btn-primary btn-sm" }, "New reconciliation")
              : null,
          })
        );
        return;
      }

      const tbody = el("tbody", {});
      for (const item of data.items) {
        const sMeta = exceptionStatusMeta(item.status);
        const cMeta = exceptionCategoryMeta(item.category);
        tbody.appendChild(
          el("tr", {}, [
            el("td", {}, [
              el("a", { href: `#/exceptions/${item.id}`, className: "fw-semibold text-decoration-none" }, item.title),
              el("div", { className: "ds-meta ds-mono" }, `#${item.id}`),
            ]),
            el("td", {}, [createBadge({ label: cMeta.label, tone: cMeta.tone, iconName: cMeta.icon })]),
            el("td", {}, [createBadge({ label: sMeta.label, tone: sMeta.tone, iconName: sMeta.icon })]),
            el("td", {}, [
              item.record_key
                ? el("span", { className: "ds-key-chip", title: item.record_key }, item.record_key)
                : el("span", { className: "ds-raw-empty" }, "No usable key"),
            ]),
            el("td", {}, [
              el("a", { href: `#/reconciliation/${item.job.id}`, className: "text-decoration-none" }, item.job.name),
            ]),
            el("td", {}, item.assignee ? item.assignee.full_name : el("span", { className: "ds-meta fst-italic" }, "Unassigned")),
            el("td", { className: "ds-tabular", title: formatUtcTitle(item.updated_at) }, formatDateTime(item.updated_at)),
          ])
        );
      }

      listArea.appendChild(
        el("div", { className: "ds-panel p-0 overflow-hidden" }, [
          el("div", { className: "table-responsive" }, [
            el("table", { className: "table ds-table mb-0" }, [
              el("thead", {}, [
                el("tr", {}, [
                  el("th", { scope: "col" }, "Exception"),
                  el("th", { scope: "col" }, "Category"),
                  el("th", { scope: "col" }, "Status"),
                  el("th", { scope: "col" }, "Record key"),
                  el("th", { scope: "col" }, "Job"),
                  el("th", { scope: "col" }, "Assignee"),
                  el("th", { scope: "col" }, "Updated"),
                ]),
              ]),
              tbody,
            ]),
          ]),
        ])
      );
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
          title: "Unable to load exceptions",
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
  statusSelect.addEventListener("change", () => {
    query.status = statusSelect.value;
    query.page = 1;
    load();
  });
  categorySelect.addEventListener("change", () => {
    query.category = categorySelect.value;
    query.page = 1;
    load();
  });
  assigneeSelect.addEventListener("change", () => {
    query.assignee_id = assigneeSelect.value;
    if (query.assignee_id) {
      query.unassigned = false;
      unassignedCheck.checked = false;
    }
    query.page = 1;
    load();
  });
  unassignedCheck.addEventListener("change", () => {
    query.unassigned = unassignedCheck.checked;
    if (query.unassigned) {
      query.assignee_id = "";
      assigneeSelect.value = "";
      assigneeSelect.disabled = true;
    } else {
      assigneeSelect.disabled = false;
    }
    query.page = 1;
    load();
  });
  sortSelect.addEventListener("change", () => {
    const [sb, so] = sortSelect.value.split(":");
    query.sort_by = sb;
    query.sort_order = so;
    query.page = 1;
    load();
  });
  dateFromInput.addEventListener("change", () => {
    query.date_from = dateFromInput.value;
    query.page = 1;
    load();
  });
  dateToInput.addEventListener("change", () => {
    query.date_to = dateToInput.value;
    query.page = 1;
    load();
  });

  // Load org members for assignee filter.
  if (st.activeOrganizationId) {
    apiRequest("GET", `/organizations/${st.activeOrganizationId}/members`, {
      query: { page_size: 100 },
      signal: controller.signal,
    })
      .then((page) => {
        for (const m of page.items || []) {
          const uid = String(m.user ? m.user.id : m.user_id || m.id);
          const name = m.user ? m.user.full_name : m.full_name || uid;
          assigneeSelect.appendChild(
            el("option", { value: uid, selected: query.assignee_id === uid }, name)
          );
        }
      })
      .catch(() => {
        // Non-blocking filter enhancement.
      });
  }

  const filterBar = el("div", { className: "ds-panel p-3 mb-3 d-grid gap-2" }, [
    el("div", { className: "d-flex flex-wrap gap-2 align-items-center justify-content-between" }, [
      el("div", { className: "d-flex flex-wrap gap-2 align-items-center flex-grow-1" }, [
        el("div", { className: "ds-filter-search" }, [searchInput]),
        statusSelect,
        categorySelect,
        assigneeSelect,
        el("div", { className: "form-check mb-0 ms-1" }, [
          unassignedCheck,
          el("label", { for: "ds-exc-unassigned", className: "form-check-label small" }, "Unassigned only"),
        ]),
      ]),
      el("div", { className: "d-flex gap-2" }, [
        el("button", { type: "button", className: "btn ds-btn-secondary btn-sm", on: { click: clearFilters } }, "Clear filters"),
        el("button", { type: "button", className: "btn ds-btn-secondary btn-sm", on: { click: load } }, [
          icon("arrow-clockwise", "me-1"),
          "Refresh",
        ]),
      ]),
    ]),
    el("div", { className: "d-flex flex-wrap gap-2 align-items-center" }, [
      el("label", { className: "ds-meta mb-0" }, "Created:"),
      dateFromInput,
      el("span", { className: "ds-meta" }, "to"),
      dateToInput,
      el("div", { className: "ms-auto" }, [sortSelect]),
    ]),
  ]);

  root.appendChild(header);
  root.appendChild(filterBar);
  root.appendChild(countLabel);
  root.appendChild(listArea);
  load();

  return () => {
    clearTimeout(searchTimer);
    controller.abort();
  };
}
