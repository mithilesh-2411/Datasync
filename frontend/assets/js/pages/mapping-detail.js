/* P07 — Column mapping read-only detail page (#/mappings/:mappingId). */

import { apiRequest } from "../api.js";
import { confirmDialog } from "../components/confirm-dialog.js";
import { createErrorState, createLoadingState } from "../components/data-state.js";
import { createBadge } from "../components/status-badge.js";
import { showToast } from "../components/toast.js";
import { formatDateTime, formatUtcTitle, scenarioMeta } from "../format.js";
import { canManageMappings } from "../permissions.js";
import { getState } from "../state.js";
import { clear, el, icon } from "../ui.js";
import { openDuplicateMappingDialog } from "./mappings.js";

function renderRuleExtras(field) {
  if (field.comparison_type === "number") {
    const tol = field.numeric_tolerance !== null && field.numeric_tolerance !== undefined ? field.numeric_tolerance : "0.000000";
    return `Tolerance: ${tol}`;
  }
  if (field.comparison_type === "date") {
    return Array.isArray(field.date_formats) && field.date_formats.length > 0
      ? `Formats: ${field.date_formats.join(", ")}`
      : "Built-in date parsers";
  }
  return "—";
}

export function mountMappingDetail({ root, params }) {
  clear(root);
  const st = getState();
  const canEdit = canManageMappings(st.activeRole);
  const mappingId = params.mappingId;
  const controller = new AbortController();

  const body = el("div", {});
  root.appendChild(body);

  const load = async () => {
    clear(body);
    body.appendChild(createLoadingState("Loading mapping details…"));
    try {
      const m = await apiRequest("GET", `/mappings/${mappingId}`, {
        org: true,
        signal: controller.signal,
      });
      clear(body);

      const actionButtons = [
        el("a", { href: "#/mappings", className: "btn ds-btn-secondary btn-sm" }, [
          icon("arrow-left", "me-1"),
          "Back",
        ]),
      ];
      if (canEdit) {
        actionButtons.push(
          el("a", { href: `#/mappings/${m.id}/edit`, className: "btn ds-btn-primary btn-sm" }, [
            icon("pencil", "me-1"),
            "Edit",
          ]),
          el(
            "button",
            {
              type: "button",
              className: "btn ds-btn-secondary btn-sm",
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
            [icon("copy", "me-1"), "Duplicate"]
          ),
          el(
            "button",
            {
              type: "button",
              className: "btn btn-outline-danger btn-sm",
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
                    window.location.hash = "#/mappings";
                  } catch (err) {
                    showToast(err.message || "Could not delete mapping.", { variant: "danger" });
                  }
                },
              },
            },
            [icon("trash", "me-1"), "Delete"]
          )
        );
      }

      const header = el(
        "header",
        { className: "ds-page-header d-flex align-items-start justify-content-between gap-3 flex-wrap" },
        [
          el("div", {}, [
            el("nav", { "aria-label": "Breadcrumb", className: "ds-meta mb-1" }, [
              el("a", { href: "#/mappings", className: "text-decoration-none" }, "Mappings"),
              " / ",
              m.name,
            ]),
            el("div", { className: "d-flex align-items-center gap-2 flex-wrap" }, [
              el("h1", { id: "page-heading", tabindex: "-1", className: "mb-0" }, m.name),
              createBadge({ label: scenarioMeta(m.scenario).label, tone: "info" }),
              createBadge({ label: "Read-only", tone: "neutral", iconName: "eye" }),
            ]),
            m.description ? el("p", { className: "ds-page-subtitle mt-2 mb-0" }, m.description) : null,
          ]),
          el("div", { className: "d-flex gap-2 flex-wrap" }, actionButtons),
        ]
      );

      const metaCard = el("section", { className: "ds-panel p-3 mb-3" }, [
        el("div", { className: "d-flex flex-wrap gap-4 align-items-center" }, [
          el("div", {}, [
            el("div", { className: "ds-meta" }, "Key fields"),
            el(
              "div",
              { className: "d-flex flex-wrap gap-1 mt-1" },
              (m.key_fields || []).map((k) => el("span", { className: "ds-key-chip" }, k))
            ),
          ]),
          el("div", {}, [
            el("div", { className: "ds-meta" }, "Created by"),
            el("div", { className: "mt-1 fw-medium" }, m.created_by ? m.created_by.full_name : "—"),
          ]),
          el("div", {}, [
            el("div", { className: "ds-meta" }, "Updated"),
            el("div", { className: "mt-1 ds-tabular", title: formatUtcTitle(m.updated_at) }, formatDateTime(m.updated_at)),
          ]),
          el("div", {}, [
            el("div", { className: "ds-meta" }, "Total fields"),
            el("div", { className: "mt-1 ds-tabular fw-medium" }, String(m.field_count)),
          ]),
        ]),
      ]);

      const tbody = el("tbody", {});
      for (const f of m.fields || []) {
        tbody.appendChild(
          el("tr", {}, [
            el("td", { className: "ds-tabular" }, String(f.position)),
            el("td", { className: "ds-mono" }, f.dataset_a_column),
            el("td", { className: "ds-mono" }, f.dataset_b_column),
            el("td", {}, f.is_key ? createBadge({ label: "Key", tone: "info", iconName: "key" }) : "—"),
            el("td", {}, f.comparison_type),
            el("td", {}, f.normalize_case ? "Yes" : "No"),
            el("td", {}, f.normalize_whitespace ? "Yes" : "No"),
            el("td", {}, f.is_required ? "Yes" : "No"),
            el("td", { className: "ds-mono ds-meta" }, renderRuleExtras(f)),
          ])
        );
      }

      const rulesPanel = el("section", { className: "ds-panel p-0 overflow-hidden" }, [
        el("div", { className: "table-responsive" }, [
          el("table", { className: "table ds-table mb-0" }, [
            el("thead", {}, [
              el("tr", {}, [
                el("th", { scope: "col" }, "Pos"),
                el("th", { scope: "col" }, "Dataset A column"),
                el("th", { scope: "col" }, "Dataset B column"),
                el("th", { scope: "col" }, "Key"),
                el("th", { scope: "col" }, "Type"),
                el("th", { scope: "col" }, "Norm. case"),
                el("th", { scope: "col" }, "Norm. whitespace"),
                el("th", { scope: "col" }, "Required"),
                el("th", { scope: "col" }, "Options"),
              ]),
            ]),
            tbody,
          ]),
        ]),
      ]);

      body.appendChild(header);
      body.appendChild(metaCard);
      body.appendChild(rulesPanel);
    } catch (err) {
      if (err && err.name === "AbortError") return;
      clear(body);
      if (err.status === 404) {
        body.appendChild(
          el("section", { className: "ds-panel" }, [
            el("div", { className: "ds-state-block" }, [
              el("h1", { id: "page-heading", tabindex: "-1" }, "Mapping not found"),
              el("p", { className: "ds-meta mt-2" }, "This mapping does not exist in the active organization."),
              el("a", { href: "#/mappings", className: "btn ds-btn-primary btn-sm mt-2" }, "Back to mappings"),
            ]),
          ])
        );
        return;
      }
      body.appendChild(
        createErrorState({
          title: "Unable to load mapping",
          message: err.message || "Please try again.",
          requestId: err.requestId,
          onRetry: load,
        })
      );
    }
  };

  load();
  return () => controller.abort();
}
