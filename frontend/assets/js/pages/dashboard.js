/* P03 — Organization analytics dashboard (#/dashboard). */

import { apiRequest } from "../api.js";
import { createEmptyState, createErrorState, createLoadingState } from "../components/data-state.js";
import { createBadge } from "../components/status-badge.js";
import {
  classificationMeta,
  exceptionCategoryMeta,
  formatDateTime,
  formatPercent,
  formatRelativeTime,
  formatShortDate,
  formatUtcTitle,
  jobStatusMeta,
  SCENARIO_OPTIONS,
  scenarioMeta,
} from "../format.js";
import { canRunReconciliation, canViewAuditLogs } from "../permissions.js";
import { getState } from "../state.js";
import { clear, el, icon } from "../ui.js";

function greetingForNow() {
  const hour = new Date().getHours();
  if (hour < 12) return "Good morning";
  if (hour < 18) return "Good afternoon";
  return "Good evening";
}

function readCssVar(name, fallback) {
  const value = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  return value || fallback;
}

function readDashboardParams() {
  const rawHash = window.location.hash || "#/dashboard";
  const qs = rawHash.includes("?") ? rawHash.slice(rawHash.indexOf("?") + 1) : "";
  const sp = new URLSearchParams(qs);
  const rawDays = Number(sp.get("days") || "30");
  const days = Number.isInteger(rawDays) && rawDays >= 7 && rawDays <= 365 ? rawDays : 30;
  const scenario = sp.get("scenario") || "";
  return { days, scenario };
}

function writeDashboardHash(days, scenario) {
  const sp = new URLSearchParams();
  sp.set("days", String(days));
  if (scenario) sp.set("scenario", scenario);
  window.history.replaceState(null, "", `#/dashboard?${sp.toString()}`);
}

export function mountDashboard({ root }) {
  clear(root);
  const st = getState();
  const canCreate = canRunReconciliation(st.activeRole);
  const canAudit = canViewAuditLogs(st.user, st.activeRole);
  const activeOrg = st.memberships.find((m) => m.organization_id === st.activeOrganizationId);
  const firstName = st.user && st.user.full_name ? String(st.user.full_name).trim().split(/\s+/)[0] : "there";

  const initial = readDashboardParams();
  let days = initial.days;
  let scenario = initial.scenario;
  let controller = null;
  let lastData = null;
  let charts = [];

  const destroyCharts = () => {
    for (const c of charts) {
      try {
        c.destroy();
      } catch (_err) {
        // Ignore chart teardown errors.
      }
    }
    charts = [];
  };

  const periodSelect = el(
    "select",
    { className: "form-select form-select-sm", "aria-label": "Dashboard time window" },
    [
      el("option", { value: "7", selected: days === 7 }, "Last 7 days"),
      el("option", { value: "30", selected: days === 30 }, "Last 30 days"),
      el("option", { value: "90", selected: days === 90 }, "Last 90 days"),
      el("option", { value: "365", selected: days === 365 }, "Last 365 days"),
      ![7, 30, 90, 365].includes(days)
        ? el("option", { value: String(days), selected: true }, `Last ${days} days`)
        : null,
    ]
  );

  const scenarioSelect = el(
    "select",
    { className: "form-select form-select-sm", "aria-label": "Filter analytics by scenario" },
    [
      el("option", { value: "", selected: !scenario }, "All scenarios"),
      ...SCENARIO_OPTIONS.map((opt) =>
        el("option", { value: opt.value, selected: scenario === opt.value }, opt.label)
      ),
    ]
  );

  const refreshBtn = el(
    "button",
    { type: "button", className: "btn ds-btn-secondary btn-sm", on: { click: () => load() } },
    [icon("arrow-clockwise", "me-1"), "Refresh"]
  );

  const header = el(
    "header",
    { className: "ds-page-header d-flex align-items-start justify-content-between gap-3 flex-wrap" },
    [
      el("div", {}, [
        el("div", { className: "ds-eyebrow" }, "Control room"),
        el("h1", { id: "page-heading", tabindex: "-1" }, `${greetingForNow()}, ${firstName}`),
        el(
          "p",
          { className: "ds-page-subtitle mb-0" },
          activeOrg ? `Organization: ${activeOrg.organization_name}` : "Organization reconciliation overview"
        ),
      ]),
      el("div", { className: "d-flex flex-wrap gap-2 align-items-center" }, [
        periodSelect,
        scenarioSelect,
        refreshBtn,
      ]),
    ]
  );

  const staleBanner = el("div", { className: "ds-alert ds-alert-info mb-3", role: "status" });
  staleBanner.hidden = true;
  const contentArea = el("div", {});
  const freshnessLine = el("div", { className: "ds-meta mt-3", role: "status", "aria-live": "polite" });

  const renderCharts = (data, slots) => {
    destroyCharts();
    if (!window.Chart) return;

    const inkMuted = readCssVar("--ds-ink-muted", "#64748b");
    const gridColor = readCssVar("--ds-border", "#e2e8f0");
    const primary = readCssVar("--ds-primary", "#1d4ed8");
    const success = readCssVar("--ds-success-fg", "#15803d");
    const warning = readCssVar("--ds-warning-fg", "#b45309");
    const danger = readCssVar("--ds-danger-fg", "#b91c1c");
    const duplicate = readCssVar("--ds-duplicate-fg", "#7e22ce");
    const neutral = readCssVar("--ds-neutral-fg", "#475569");
    const info = readCssVar("--ds-info-fg", "#0369a1");

    // 1. Volume & Success Trend
    if (slots.trendCanvas) {
      const hasTrendData = data.trend.some((p) => p.jobs_completed > 0);
      if (hasTrendData) {
        const trendChart = new window.Chart(slots.trendCanvas.getContext("2d"), {
          type: "bar",
          data: {
            labels: data.trend.map((p) => formatShortDate(p.date)),
            datasets: [
              {
                label: "Records processed",
                data: data.trend.map((p) => p.records_processed),
                backgroundColor: primary,
                yAxisID: "y",
                borderRadius: 3,
              },
              {
                type: "line",
                label: "Success rate (%)",
                data: data.trend.map((p) => p.success_rate),
                borderColor: success,
                backgroundColor: success,
                yAxisID: "y1",
                spanGaps: false,
                tension: 0.25,
                pointRadius: 2.5,
              },
            ],
          },
          options: {
            responsive: true,
            maintainAspectRatio: false,
            interaction: { mode: "index", intersect: false },
            plugins: { legend: { labels: { color: inkMuted } } },
            scales: {
              x: { ticks: { color: inkMuted, maxTicksLimit: 12 }, grid: { display: false } },
              y: {
                position: "left",
                beginAtZero: true,
                ticks: { color: inkMuted },
                grid: { color: gridColor },
                title: { display: true, text: "Records", color: inkMuted },
              },
              y1: {
                position: "right",
                min: 0,
                max: 100,
                ticks: { color: inkMuted },
                grid: { drawOnChartArea: false },
                title: { display: true, text: "Success %", color: inkMuted },
              },
            },
          },
        });
        charts.push(trendChart);
      }
    }

    // 2. Classification Mix (all-time summary totals)
    if (slots.mixCanvas && data.summary.result_groups > 0) {
      const s = data.summary;
      const mixLabels = ["Matched", "Mismatched", "Missing in A", "Missing in B", "Duplicate", "Invalid", "Unprocessed"];
      const mixValues = [s.matched, s.mismatched, s.missing_in_a, s.missing_in_b, s.duplicate, s.invalid, s.unprocessed];
      const mixColors = [success, warning, danger, danger, duplicate, danger, neutral];

      const mixChart = new window.Chart(slots.mixCanvas.getContext("2d"), {
        type: "bar",
        data: {
          labels: mixLabels,
          datasets: [{ label: "Result groups", data: mixValues, backgroundColor: mixColors, borderRadius: 3 }],
        },
        options: {
          indexAxis: "y",
          responsive: true,
          maintainAspectRatio: false,
          plugins: { legend: { display: false } },
          scales: {
            x: { beginAtZero: true, ticks: { color: inkMuted }, grid: { color: gridColor } },
            y: { ticks: { color: inkMuted }, grid: { display: false } },
          },
        },
      });
      charts.push(mixChart);
    }

    // 3. Exception Distribution (windowed)
    const totalWindowExc = data.exception_distribution.reduce((sum, item) => sum + item.count, 0);
    if (slots.distCanvas && totalWindowExc > 0) {
      const distColors = [warning, danger, info, duplicate, danger, neutral];
      const distChart = new window.Chart(slots.distCanvas.getContext("2d"), {
        type: "doughnut",
        data: {
          labels: data.exception_distribution.map((d) => exceptionCategoryMeta(d.category).label),
          datasets: [{ data: data.exception_distribution.map((d) => d.count), backgroundColor: distColors }],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          plugins: { legend: { position: "bottom", labels: { color: inkMuted } } },
        },
      });
      charts.push(distChart);
    }
  };

  let currentSlots = {};

  const renderDashboard = (data) => {
    lastData = data;
    clear(contentArea);
    destroyCharts();

    const s = data.summary;
    const scenarioLabel = data.window.scenario ? ` · ${scenarioMeta(data.window.scenario).label}` : "";

    // All-time summary KPIs
    const summaryHeading = el("h2", { className: "ds-card-heading mb-2" }, "All time · whole organization");
    const kpiStrip = el("section", { className: "ds-kpi-strip mb-3", "aria-label": "All-time summary metrics" }, [
      el("div", { className: "ds-kpi-card" }, [
        el("div", { className: "ds-kpi-label" }, "Overall success rate"),
        el("div", { className: "ds-kpi-value" }, formatPercent(s.success_rate)),
        el(
          "div",
          { className: "ds-meta mt-1" },
          s.success_rate === null ? "No evaluated result groups yet." : "Matched result groups ÷ all result groups."
        ),
      ]),
      el("div", { className: "ds-kpi-card" }, [
        el("div", { className: "ds-kpi-label" }, "Records processed"),
        el("div", { className: "ds-kpi-value" }, s.total_records_processed.toLocaleString()),
        el(
          "div",
          { className: "ds-meta mt-1" },
          `${s.completed_jobs} completed · ${s.running_jobs} running · ${s.queued_jobs} queued · ${s.failed_jobs} failed (${s.total_jobs} total)`
        ),
      ]),
      el("div", { className: "ds-kpi-card" }, [
        el("div", { className: "ds-kpi-label" }, "Open exceptions"),
        el("div", { className: "ds-kpi-value" }, s.open_exceptions.toLocaleString()),
        el("div", { className: "ds-meta mt-1" }, "Open, in progress, or reopened."),
      ]),
      el("div", { className: "ds-kpi-card" }, [
        el("div", { className: "ds-kpi-label" }, "Resolved exceptions"),
        el("div", { className: "ds-kpi-value" }, s.resolved_exceptions.toLocaleString()),
        el("div", { className: "ds-meta mt-1" }, "Resolved or closed."),
      ]),
    ]);

    // Classification ledger
    const ledgerItems = [
      { key: "matched", label: "Matched", value: s.matched, category: null },
      { key: "mismatched", label: "Mismatched", value: s.mismatched, category: "field_mismatch" },
      { key: "missing_in_a", label: "Missing in A", value: s.missing_in_a, category: "missing_in_a" },
      { key: "missing_in_b", label: "Missing in B", value: s.missing_in_b, category: "missing_in_b" },
      { key: "duplicate", label: "Duplicate", value: s.duplicate, category: "duplicate_key" },
      { key: "invalid", label: "Invalid", value: s.invalid, category: "invalid_data" },
      { key: "unprocessed", label: "Unprocessed", value: s.unprocessed, category: "unprocessed" },
    ];

    const ledgerPanel = el("section", { className: "ds-panel p-4 mb-4" }, [
      el("div", { className: "d-flex justify-content-between align-items-center flex-wrap gap-2 mb-3" }, [
        el("h2", { className: "ds-card-heading mb-0" }, "Classification ledger"),
        el("span", { className: "ds-meta ds-tabular" }, `${s.result_groups.toLocaleString()} total result groups`),
      ]),
      s.result_groups === 0
        ? createEmptyState({
            title: "No completed results yet",
            description: "Complete a reconciliation job to populate classification counts.",
            iconName: "bar-chart",
            action: canCreate
              ? el("a", { href: "#/reconciliation/new", className: "btn ds-btn-primary btn-sm" }, "New reconciliation")
              : null,
          })
        : el(
            "div",
            { className: "ds-ledger-grid" },
            ledgerItems.map((item) => {
              const meta = classificationMeta(item.key);
              const inner = [
                el("span", { className: "ds-meta d-flex align-items-center gap-1" }, [icon(meta.icon), item.label]),
                el("strong", { className: "fs-5 ds-tabular" }, item.value.toLocaleString()),
              ];
              return item.category
                ? el("a", { href: `#/exceptions?category=${item.category}`, className: "ds-ledger-tile" }, inner)
                : el("div", { className: "ds-ledger-tile" }, inner);
            })
          ),
    ]);

    // Charts
    const trendCanvas = el("canvas", { "aria-label": "Volume and success trend chart" });
    const mixCanvas = el("canvas", { "aria-label": "Classification mix chart" });
    const distCanvas = el("canvas", { "aria-label": "Exception distribution chart" });
    currentSlots = { trendCanvas, mixCanvas, distCanvas };

    const hasTrendData = data.trend.some((p) => p.jobs_completed > 0);
    const totalWindowExc = data.exception_distribution.reduce((sum, item) => sum + item.count, 0);

    const trendCard = el("section", { className: "ds-panel p-4 ds-chart-card-wide" }, [
      el("div", { className: "d-flex justify-content-between align-items-baseline flex-wrap gap-2 mb-3" }, [
        el("h2", { className: "ds-card-heading mb-0" }, `Volume and success trend (Last ${data.window.days} days${scenarioLabel})`),
        el("span", { className: "ds-meta" }, `${data.window.date_from} to ${data.window.date_to} UTC`),
      ]),
      hasTrendData
        ? el("div", { className: "ds-chart-canvas-wrap" }, [trendCanvas])
        : createEmptyState({
            title: "No completed jobs in this window",
            description: "Try expanding the time window or running a reconciliation.",
            iconName: "graph-up",
          }),
      el("details", { className: "mt-3" }, [
        el("summary", { className: "ds-meta" }, "View data table"),
        el("div", { className: "table-responsive mt-2" }, [
          el("table", { className: "table table-sm ds-table mb-0" }, [
            el("caption", { className: "visually-hidden" }, "Daily reconciliation trend"),
            el("thead", {}, [
              el("tr", {}, [
                el("th", { scope: "col" }, "Date (UTC)"),
                el("th", { scope: "col" }, "Jobs"),
                el("th", { scope: "col" }, "Records"),
                el("th", { scope: "col" }, "Groups"),
                el("th", { scope: "col" }, "Matched"),
                el("th", { scope: "col" }, "Mismatched"),
                el("th", { scope: "col" }, "Missing"),
                el("th", { scope: "col" }, "Duplicate"),
                el("th", { scope: "col" }, "Success rate"),
              ]),
            ]),
            el(
              "tbody",
              {},
              data.trend.filter((p) => p.jobs_completed > 0).map((p) =>
                el("tr", {}, [
                  el("td", { className: "ds-mono" }, p.date),
                  el("td", { className: "ds-tabular" }, String(p.jobs_completed)),
                  el("td", { className: "ds-tabular" }, String(p.records_processed)),
                  el("td", { className: "ds-tabular" }, String(p.result_groups)),
                  el("td", { className: "ds-tabular" }, String(p.matched)),
                  el("td", { className: "ds-tabular" }, String(p.mismatched)),
                  el("td", { className: "ds-tabular" }, String(p.missing)),
                  el("td", { className: "ds-tabular" }, String(p.duplicate)),
                  el("td", { className: "ds-tabular" }, formatPercent(p.success_rate)),
                ])
              )
            ),
          ]),
        ]),
      ]),
    ]);

    const mixCard = el("section", { className: "ds-panel p-4" }, [
      el("div", { className: "mb-3" }, [
        el("h2", { className: "ds-card-heading mb-0" }, "Classification mix"),
        el("div", { className: "ds-meta" }, "All completed jobs"),
      ]),
      s.result_groups > 0
        ? el("div", { className: "ds-chart-canvas-wrap" }, [mixCanvas])
        : createEmptyState({ title: "No classified results yet", iconName: "bar-chart-steps" }),
      el("details", { className: "mt-3" }, [
        el("summary", { className: "ds-meta" }, "View data table"),
        el("div", { className: "table-responsive mt-2" }, [
          el("table", { className: "table table-sm ds-table mb-0" }, [
            el("tbody", {}, ledgerItems.map((it) => el("tr", {}, [el("td", {}, it.label), el("td", { className: "ds-tabular text-end" }, it.value.toLocaleString())]))),
          ]),
        ]),
      ]),
    ]);

    const distCard = el("section", { className: "ds-panel p-4" }, [
      el("div", { className: "mb-3" }, [
        el("h2", { className: "ds-card-heading mb-0" }, `Exception distribution${scenarioLabel}`),
        el("div", { className: "ds-meta" }, `${totalWindowExc.toLocaleString()} created in window`),
      ]),
      totalWindowExc > 0
        ? el("div", { className: "ds-chart-canvas-wrap" }, [distCanvas])
        : createEmptyState({ title: "No exceptions created in this window", iconName: "check-circle" }),
      el("details", { className: "mt-3" }, [
        el("summary", { className: "ds-meta" }, "View data table"),
        el("div", { className: "table-responsive mt-2" }, [
          el("table", { className: "table table-sm ds-table mb-0" }, [
            el(
              "tbody",
              {},
              data.exception_distribution.map((d) =>
                el("tr", {}, [
                  el("td", {}, [el("a", { href: `#/exceptions?category=${d.category}`, className: "text-decoration-none" }, exceptionCategoryMeta(d.category).label)]),
                  el("td", { className: "ds-tabular text-end" }, d.count.toLocaleString()),
                ])
              )
            ),
          ]),
        ]),
      ]),
    ]);

    // Recent jobs & Recent activity
    const recentJobsCard = el("section", { className: "ds-panel p-4" }, [
      el("div", { className: "d-flex justify-content-between align-items-center mb-3" }, [
        el("h2", { className: "ds-card-heading mb-0" }, "Recent jobs"),
        el("a", { href: "#/reconciliation", className: "small text-decoration-none" }, "All reconciliation jobs"),
      ]),
      data.recent_jobs.length === 0
        ? createEmptyState({
            title: s.total_jobs === 0 ? "No reconciliation jobs yet" : "No jobs in this window",
            description: s.total_jobs === 0 && canCreate ? "Run your first reconciliation to see results here." : "",
            iconName: "arrow-left-right",
          })
        : el("div", { className: "table-responsive" }, [
            el("table", { className: "table table-sm ds-table mb-0" }, [
              el("thead", {}, [
                el("tr", {}, [
                  el("th", { scope: "col" }, "Job"),
                  el("th", { scope: "col" }, "Status"),
                  el("th", { scope: "col" }, "Success rate"),
                  el("th", { scope: "col" }, "Created"),
                ]),
              ]),
              el(
                "tbody",
                {},
                data.recent_jobs.map((j) => {
                  const sm = jobStatusMeta(j.status);
                  return el("tr", {}, [
                    el("td", {}, [
                      el("a", { href: `#/reconciliation/${j.id}`, className: "fw-semibold text-decoration-none" }, j.name),
                      el("div", { className: "ds-meta" }, `${j.dataset_a.name} → ${j.dataset_b.name}`),
                    ]),
                    el("td", {}, [createBadge({ label: sm.label, tone: sm.tone, iconName: sm.icon })]),
                    el("td", { className: "ds-tabular" }, formatPercent(j.success_rate)),
                    el("td", { className: "ds-meta", title: formatUtcTitle(j.created_at) }, formatRelativeTime(j.created_at)),
                  ]);
                })
              ),
            ]),
          ]),
    ]);

    const recentActivityCard = el("section", { className: "ds-panel p-4" }, [
      el("div", { className: "d-flex justify-content-between align-items-center mb-3" }, [
        el("h2", { className: "ds-card-heading mb-0" }, "Recent activity"),
        canAudit
          ? el("a", { href: "#/audit-logs", className: "small text-decoration-none" }, "Open audit logs")
          : el("span", { className: "ds-meta" }, "Organization-wide"),
      ]),
      data.recent_activity.length === 0
        ? createEmptyState({ title: "No recorded activity in this window", iconName: "clock-history" })
        : el(
            "ul",
            { className: "list-unstyled mb-0" },
            data.recent_activity.map((a) =>
              el("li", { className: "py-2 border-bottom" }, [
                el("div", { className: "d-flex justify-content-between gap-2" }, [
                  el("span", { className: "small fw-medium" }, a.summary),
                  el("span", { className: "ds-meta text-nowrap", title: formatUtcTitle(a.created_at) }, formatRelativeTime(a.created_at)),
                ]),
                el("div", { className: "ds-meta ds-mono" }, `${a.actor ? a.actor.full_name : "System"} · ${a.action}`),
              ])
            )
          ),
    ]);

    const methodology = el("details", { className: "ds-snapshot-panel mt-4" }, [
      el("summary", {}, [el("span", {}, "How these numbers are calculated"), icon("chevron-down")]),
      el("div", { className: "ds-snapshot-body small ds-meta" }, [
        el(
          "p",
          { className: "mb-1" },
          "All-time summary totals include completed jobs across the entire organization and are unaffected by the period or scenario filter. Total jobs counts all statuses."
        ),
        el(
          "p",
          { className: "mb-1" },
          "Open exceptions include open, in progress, and reopened cases. Resolved exceptions include resolved and closed cases."
        ),
        el(
          "p",
          { className: "mb-0" },
          "Trend and exception distribution use inclusive UTC calendar day boundaries. Success rate is matched result groups divided by total result groups × 100, rounded half-up to 2 decimal places."
        ),
      ]),
    ]);

    contentArea.appendChild(summaryHeading);
    contentArea.appendChild(kpiStrip);
    contentArea.appendChild(ledgerPanel);
    contentArea.appendChild(el("div", { className: "ds-charts-grid mb-4" }, [trendCard, mixCard, distCard]));
    contentArea.appendChild(el("div", { className: "ds-charts-grid" }, [recentJobsCard, recentActivityCard]));
    contentArea.appendChild(methodology);

    freshnessLine.textContent = `Updated ${formatDateTime(data.generated_at)} (UTC: ${formatUtcTitle(data.generated_at)})`;
    renderCharts(data, currentSlots);
  };

  const load = async () => {
    if (controller) controller.abort();
    controller = new AbortController();
    writeDashboardHash(days, scenario);
    contentArea.setAttribute("aria-busy", "true");
    refreshBtn.disabled = true;

    if (!lastData) {
      clear(contentArea);
      contentArea.appendChild(createLoadingState("Loading dashboard analytics…"));
    }

    try {
      const query = { days };
      if (scenario) query.scenario = scenario;
      const data = await apiRequest("GET", "/dashboard", {
        org: true,
        query,
        signal: controller.signal,
      });
      staleBanner.hidden = true;
      renderDashboard(data);
    } catch (err) {
      if (err && err.name === "AbortError") return;
      if (lastData) {
        staleBanner.textContent = `Could not refresh dashboard. Showing data as of ${formatDateTime(lastData.generated_at)}.`;
        staleBanner.hidden = false;
      } else {
        clear(contentArea);
        contentArea.appendChild(
          createErrorState({
            title: "Unable to load dashboard",
            message: err.message || "Please try again.",
            requestId: err.requestId,
            onRetry: load,
          })
        );
      }
    } finally {
      contentArea.removeAttribute("aria-busy");
      refreshBtn.disabled = false;
    }
  };

  periodSelect.addEventListener("change", () => {
    days = Number(periodSelect.value);
    load();
  });
  scenarioSelect.addEventListener("change", () => {
    scenario = scenarioSelect.value;
    load();
  });

  const onThemeChange = () => {
    if (lastData) renderCharts(lastData, currentSlots);
  };
  window.addEventListener("datasync:themechange", onThemeChange);

  root.appendChild(header);
  root.appendChild(staleBanner);
  root.appendChild(contentArea);
  root.appendChild(freshnessLine);
  load();

  return () => {
    if (controller) controller.abort();
    destroyCharts();
    window.removeEventListener("datasync:themechange", onThemeChange);
  };
}
