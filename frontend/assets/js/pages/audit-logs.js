/* P13 — Append-only audit logs explorer (#/audit-logs). */

import { apiRequest } from "../api.js";
import { createEmptyState, createErrorState, createLoadingState } from "../components/data-state.js";
import { createPagination } from "../components/pagination.js";
import { formatDateTime, formatUtcTitle } from "../format.js";
import { canViewAuditLogs, isSuperAdmin } from "../permissions.js";
import { getState } from "../state.js";
import { clear, el, icon } from "../ui.js";

const ACTION_GROUPS = [
  { label: "Authentication", actions: ["auth.register", "auth.login", "auth.login_failed", "auth.token_issued", "auth.logout", "auth.profile_updated", "auth.password_changed", "auth.rate_limited"] },
  { label: "Organizations & members", actions: ["organization.created", "organization.updated", "member.added", "member.role_changed", "member.removed"] },
  { label: "Users", actions: ["user.activated", "user.deactivated", "user.system_role_changed", "user.profile_updated"] },
  { label: "Datasets", actions: ["dataset.uploaded", "dataset.upload_rejected", "dataset.updated", "dataset.deleted"] },
  { label: "Mappings", actions: ["mapping.created", "mapping.updated", "mapping.duplicated", "mapping.deleted"] },
  { label: "Reconciliation", actions: ["reconciliation.created", "reconciliation.started", "reconciliation.completed", "reconciliation.failed", "reconciliation.retry_scheduled"] },
  { label: "Exceptions", actions: ["exception.assigned", "exception.unassigned", "exception.status_changed", "exception.commented"] },
  { label: "Reports", actions: ["report.generated", "report.generation_failed", "report.downloaded", "report.download_failed"] },
];

const ENTITY_TYPES = [
  ["", "All entity types"],
  ["dataset", "Dataset"],
  ["column_mapping", "Column mapping"],
  ["reconciliation_job", "Reconciliation job"],
  ["exception", "Exception"],
  ["report", "Report"],
  ["user", "User"],
  ["organization", "Organization"],
  ["organization_member", "Organization member"],
];

function actorLabel(item) {
  if (item.actor) return `${item.actor.full_name} (${item.actor.email})`;
  if (item.action === "auth.login_failed" || item.action === "auth.rate_limited") return "Anonymous";
  return "System";
}

export function mountAuditLogs({ root }) {
  clear(root);
  const st = getState();
  if (!canViewAuditLogs(st.user, st.activeRole)) {
    root.appendChild(
      el("section", { className: "ds-panel" }, [
        el("div", { className: "ds-state-block" }, [
          el("h1", { id: "page-heading", tabindex: "-1" }, "Forbidden"),
          el("p", { className: "ds-meta mt-2" }, "Only Administrators and Super Admins can view audit logs."),
          el("a", { href: "#/dashboard", className: "btn ds-btn-primary btn-sm mt-2" }, "Back to Dashboard"),
        ]),
      ])
    );
    return () => {};
  }

  const sa = isSuperAdmin(st.user);
  const activeOrg = st.memberships.find((m) => m.organization_id === st.activeOrganizationId);
  const controller = new AbortController();
  const expanded = new Set();

  const query = {
    scope: "organization",
    organization_id: "",
    action: "",
    entity_type: "",
    entity_id: "",
    q: "",
    date_from: "",
    date_to: "",
    sort_by: "created_at",
    sort_order: "desc",
    page: 1,
    page_size: 20,
  };

  const scopeInfo = el(
    "div",
    { className: "ds-meta mb-3", role: "status", "aria-live": "polite" },
    `Scope: ${activeOrg ? activeOrg.organization_name : "Active organization"}`
  );

  const header = el("header", { className: "ds-page-header" }, [
    el("div", { className: "ds-eyebrow" }, "Administration"),
    el("h1", { id: "page-heading", tabindex: "-1" }, "Audit logs"),
    el(
      "p",
      { className: "ds-page-subtitle mb-0" },
      "Append-only record of access and business changes. Entries cannot be edited or deleted from the application."
    ),
  ]);

  const scopeSelect = sa
    ? el("select", { className: "form-select form-select-sm", "aria-label": "Audit log scope" }, [
        el("option", { value: "organization" }, "This organization"),
        el("option", { value: "all" }, "All organizations (incl. platform)"),
      ])
    : null;

  const actionSelect = el("select", { className: "form-select form-select-sm", "aria-label": "Filter by action" }, [
    el("option", { value: "" }, "All actions"),
    ...ACTION_GROUPS.map((g) =>
      el(
        "optgroup",
        { label: g.label },
        g.actions.map((a) => el("option", { value: a }, a))
      )
    ),
  ]);
  const entitySelect = el(
    "select",
    { className: "form-select form-select-sm", "aria-label": "Filter by entity type" },
    ENTITY_TYPES.map(([val, lbl]) => el("option", { value: val }, lbl))
  );
  const searchInput = el("input", {
    type: "search",
    className: "form-control form-control-sm",
    placeholder: "Search summary or action…",
    "aria-label": "Search audit logs",
  });
  const dateFromInput = el("input", { type: "date", className: "form-control form-control-sm", "aria-label": "From date" });
  const dateToInput = el("input", { type: "date", className: "form-control form-control-sm", "aria-label": "To date" });
  const sortSelect = el("select", { className: "form-select form-select-sm", "aria-label": "Sort audit logs" }, [
    el("option", { value: "created_at:desc" }, "Newest first"),
    el("option", { value: "action:asc" }, "Action (A–Z)"),
  ]);

  const listArea = el("div", {});

  const load = async () => {
    clear(listArea);
    listArea.appendChild(createLoadingState("Loading audit logs…"));
    const apiQuery = {
      scope: query.scope,
      action: query.action,
      entity_type: query.entity_type,
      entity_id: query.entity_id,
      q: query.q,
      date_from: query.date_from,
      date_to: query.date_to,
      sort_by: query.sort_by,
      sort_order: query.sort_order,
      page: query.page,
      page_size: query.page_size,
    };
    if (sa && query.scope === "all" && query.organization_id) {
      apiQuery.organization_id = query.organization_id;
    }

    try {
      const data = await apiRequest("GET", "/audit-logs", {
        org: true,
        query: apiQuery,
        signal: controller.signal,
      });
      clear(listArea);
      expanded.clear();

      if (!data.items || data.items.length === 0) {
        const filtered = Boolean(query.action || query.entity_type || query.q || query.date_from || query.date_to);
        listArea.appendChild(
          createEmptyState({
            title: filtered ? "No audit entries match these filters" : "No audit entries yet",
            description: filtered ? "Try adjusting your filter selections." : "Activity will appear here as actions occur.",
            iconName: "journal-text",
          })
        );
        return;
      }

      const showOrgCol = sa && query.scope === "all";
      const tbody = el("tbody", {});
      for (const item of data.items) {
        const detailRowId = `ds-audit-det-${item.id}`;
        const detailRow = el("tr", { id: detailRowId }, [
          el("td", { colspan: showOrgCol ? 7 : 6, className: "ds-detail-panel" }, [
            el("div", { className: "row g-2 small mb-2" }, [
              el("div", { className: "col-md-4" }, [
                el("span", { className: "ds-meta" }, "UTC Timestamp: "),
                el("span", { className: "ds-mono" }, formatUtcTitle(item.created_at)),
              ]),
              el("div", { className: "col-md-4" }, [
                el("span", { className: "ds-meta" }, "IP Address: "),
                el("span", { className: "ds-mono" }, item.ip_address || "—"),
              ]),
              el("div", { className: "col-md-4" }, [
                el("span", { className: "ds-meta" }, "Request ID: "),
                el("span", { className: "ds-mono" }, item.request_id || "—"),
              ]),
            ]),
            item.metadata
              ? el("pre", { className: "ds-raw-value bg-body border rounded p-2 mb-0", tabindex: "0" }, JSON.stringify(item.metadata, null, 2))
              : el("div", { className: "ds-meta" }, "No metadata"),
          ]),
        ]);
        detailRow.hidden = true;

        const toggleBtn = el(
          "button",
          {
            type: "button",
            className: "btn ds-btn-secondary btn-sm",
            "aria-expanded": "false",
            "aria-controls": detailRowId,
            "aria-label": `Show details for audit entry ${item.id}`,
          },
          [icon("chevron-right")]
        );
        toggleBtn.addEventListener("click", () => {
          const isOpen = expanded.has(item.id);
          if (isOpen) expanded.delete(item.id);
          else expanded.add(item.id);
          detailRow.hidden = isOpen;
          toggleBtn.setAttribute("aria-expanded", isOpen ? "false" : "true");
          clear(toggleBtn);
          toggleBtn.appendChild(icon(isOpen ? "chevron-right" : "chevron-down"));
        });

        const entityText = item.entity_type
          ? `${item.entity_type}${item.entity_id ? ` #${item.entity_id}` : ""}`
          : "—";

        const cells = [
          el("td", { className: "ds-tabular text-nowrap", title: formatUtcTitle(item.created_at) }, formatDateTime(item.created_at)),
        ];
        if (showOrgCol) {
          cells.push(el("td", {}, item.organization ? item.organization.name : el("span", { className: "ds-meta" }, "Platform")));
        }
        cells.push(
          el("td", {}, actorLabel(item)),
          el("td", {}, [el("span", { className: "ds-key-chip" }, item.action)]),
          el("td", {}, item.summary),
          el("td", { className: "ds-mono small" }, entityText),
          el("td", { className: "text-end" }, [toggleBtn])
        );
        tbody.appendChild(el("tr", {}, cells));
        tbody.appendChild(detailRow);
      }

      const headers = [el("th", { scope: "col" }, "Time")];
      if (showOrgCol) headers.push(el("th", { scope: "col" }, "Organization"));
      headers.push(
        el("th", { scope: "col" }, "Actor"),
        el("th", { scope: "col" }, "Action"),
        el("th", { scope: "col" }, "Summary"),
        el("th", { scope: "col" }, "Entity"),
        el("th", { scope: "col", className: "text-end" }, "Details")
      );

      listArea.appendChild(
        el("div", { className: "ds-panel p-0 overflow-hidden" }, [
          el("div", { className: "table-responsive" }, [
            el("table", { className: "table ds-table mb-0" }, [
              el("thead", {}, [el("tr", {}, headers)]),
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
          onPageChange: (next) => {
            query.page = next;
            load();
          },
        })
      );
    } catch (err) {
      if (err && err.name === "AbortError") return;
      clear(listArea);
      listArea.appendChild(
        createErrorState({
          title: "Unable to load audit logs",
          message: err.message || "Please try again.",
          requestId: err.requestId,
          onRetry: load,
        })
      );
    }
  };

  if (scopeSelect) {
    scopeSelect.addEventListener("change", () => {
      query.scope = scopeSelect.value;
      query.organization_id = "";
      query.page = 1;
      scopeInfo.textContent =
        query.scope === "all"
          ? "Scope: All organizations, including platform events."
          : `Scope: ${activeOrg ? activeOrg.organization_name : "Active organization"}`;
      load();
    });
  }
  let searchTimer = null;
  searchInput.addEventListener("input", () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => {
      query.q = searchInput.value.trim();
      query.page = 1;
      load();
    }, 250);
  });
  actionSelect.addEventListener("change", () => {
    query.action = actionSelect.value;
    query.page = 1;
    load();
  });
  entitySelect.addEventListener("change", () => {
    query.entity_type = entitySelect.value;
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
  sortSelect.addEventListener("change", () => {
    const [sb, so] = sortSelect.value.split(":");
    query.sort_by = sb;
    query.sort_order = so;
    query.page = 1;
    load();
  });

  const filterBar = el("div", { className: "ds-panel p-3 mb-3 d-grid gap-2" }, [
    el("div", { className: "d-flex flex-wrap gap-2 align-items-center" }, [
      scopeSelect,
      actionSelect,
      entitySelect,
      el("div", { className: "ds-filter-search" }, [searchInput]),
      el("button", { type: "button", className: "btn ds-btn-secondary btn-sm ms-auto", on: { click: load } }, [
        icon("arrow-clockwise", "me-1"),
        "Refresh",
      ]),
    ]),
    el("div", { className: "d-flex flex-wrap gap-2 align-items-center" }, [
      el("label", { className: "ds-meta mb-0" }, "Date:"),
      dateFromInput,
      el("span", { className: "ds-meta" }, "to"),
      dateToInput,
      el("div", { className: "ms-auto" }, [sortSelect]),
    ]),
  ]);

  root.appendChild(header);
  root.appendChild(scopeInfo);
  root.appendChild(filterBar);
  root.appendChild(listArea);
  load();

  return () => {
    clearTimeout(searchTimer);
    controller.abort();
  };
}
