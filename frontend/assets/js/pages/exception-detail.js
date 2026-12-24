/* P10 — Exception case detail page (#/exceptions/:exceptionId). */

import { apiRequest } from "../api.js";
import { createEmptyState, createErrorState, createLoadingState } from "../components/data-state.js";
import { createAlertBox } from "../components/form.js";
import { createBadge } from "../components/status-badge.js";
import { showToast } from "../components/toast.js";
import {
  classificationMeta,
  detailTypeLabel,
  exceptionCategoryMeta,
  exceptionStatusMeta,
  formatDateTime,
  formatUtcTitle,
} from "../format.js";
import { canManageExceptions } from "../permissions.js";
import { getState } from "../state.js";
import { clear, el, icon, setBusy } from "../ui.js";

const TRANSITION_LABELS = {
  in_progress: "Start investigation → In progress",
  resolved: "Resolve",
  closed: "Close",
  reopened: "Reopen",
};

const NOTE_META = {
  resolved: { label: "Resolution note (required)", help: "Explain how the difference was resolved.", required: true },
  closed: { label: "Closing note (required)", help: "Confirm the case is complete. Closed cases can only be reopened.", required: true },
  reopened: { label: "Reopening note (required)", help: "Explain why this case needs more work.", required: true },
  in_progress: { label: "Note (optional)", help: "Add context for the history entry.", required: false },
  "": { label: "Note (optional)", help: "Add context for the history entry.", required: false },
};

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

function renderHistorySentence(h) {
  const actor = h.actor ? h.actor.full_name : "System";
  switch (h.action) {
    case "created":
      return `Exception created from the reconciliation result with status ${exceptionStatusMeta(h.to_label || h.to_value || "open").label}.`;
    case "assigned":
      return `${actor} assigned this exception: ${h.from_label || "Unassigned"} → ${h.to_label || "Unknown user"}.`;
    case "unassigned":
      return `${actor} unassigned this exception from ${h.from_label || "Unknown user"}.`;
    case "status_changed":
      return `${actor} changed status: ${exceptionStatusMeta(h.from_value).label} → ${exceptionStatusMeta(h.to_value).label}.`;
    case "commented":
      return `${actor} added a comment.`;
    default:
      return `${actor} updated this exception.`;
  }
}

function readInitialTab() {
  const rawHash = window.location.hash || "";
  const qs = rawHash.includes("?") ? rawHash.slice(rawHash.indexOf("?") + 1) : "";
  const tab = new URLSearchParams(qs).get("tab");
  return tab === "history" ? "history" : "comments";
}

function historyIcon(action) {
  if (action === "created") return "plus-circle";
  if (action === "assigned" || action === "unassigned") return "person-check";
  if (action === "status_changed") return "arrow-left-right";
  if (action === "commented") return "chat-left-text";
  return "clock-history";
}

export function mountExceptionDetail({ root, params, setDirty }) {
  clear(root);
  const st = getState();
  const canEdit = canManageExceptions(st.activeRole);
  const exceptionId = params.exceptionId;
  const controller = new AbortController();

  let activeTab = readInitialTab();
  let eligibleMembers = [];
  let statusBadgeRef = null;
  const body = el("div", {});
  root.appendChild(body);

  const setDirtyFlag = (flag) => {
    if (typeof setDirty === "function") setDirty(Boolean(flag));
  };

  const renderDetail = (exc, { focusStatus = false } = {}) => {
    clear(body);
    const sMeta = exceptionStatusMeta(exc.status);
    const cMeta = exceptionCategoryMeta(exc.category);
    const rMeta = classificationMeta(exc.result.classification);

    statusBadgeRef = el("span", { tabindex: "-1" }, [
      createBadge({ label: sMeta.label, tone: sMeta.tone, iconName: sMeta.icon }),
    ]);

    const header = el(
      "header",
      { className: "ds-page-header d-flex align-items-start justify-content-between gap-3 flex-wrap" },
      [
        el("div", {}, [
          el("nav", { "aria-label": "Breadcrumb", className: "ds-meta mb-1" }, [
            el("a", { href: "#/exceptions", className: "text-decoration-none" }, "Exceptions"),
            ` / #${exc.id}`,
          ]),
          el("div", { className: "d-flex align-items-center gap-2 flex-wrap" }, [
            el("h1", { id: "page-heading", tabindex: "-1", className: "mb-0" }, exc.title),
            statusBadgeRef,
          ]),
          el("div", { className: "d-flex flex-wrap gap-3 align-items-center mt-2 small ds-meta" }, [
            createBadge({ label: cMeta.label, tone: cMeta.tone, iconName: cMeta.icon }),
            exc.record_key
              ? el("span", { className: "ds-key-chip" }, exc.record_key)
              : el("span", { className: "ds-raw-empty" }, "No usable key"),
            el("span", {}, [
              "Job: ",
              el("a", { href: `#/reconciliation/${exc.job.id}`, className: "text-decoration-none" }, exc.job.name),
            ]),
            el("span", {}, `Assignee: ${exc.assignee ? exc.assignee.full_name : "Unassigned"}`),
            el("span", { title: formatUtcTitle(exc.created_at) }, `Created ${formatDateTime(exc.created_at)}`),
            el("span", { title: formatUtcTitle(exc.updated_at) }, `Updated ${formatDateTime(exc.updated_at)}`),
            exc.resolved_at
              ? el("span", { title: formatUtcTitle(exc.resolved_at) }, `Resolved ${formatDateTime(exc.resolved_at)}`)
              : null,
            exc.closed_at
              ? el("span", { title: formatUtcTitle(exc.closed_at) }, `Closed ${formatDateTime(exc.closed_at)}`)
              : null,
          ]),
        ]),
        el("button", { type: "button", className: "btn ds-btn-secondary btn-sm", on: { click: () => load() } }, [
          icon("arrow-clockwise", "me-1"),
          "Refresh",
        ]),
      ]
    );

    // 1. Evidence panel
    const details = exc.result.details || [];
    const rowA = Array.isArray(exc.result.row_numbers_a) && exc.result.row_numbers_a.length ? `[${exc.result.row_numbers_a.join(", ")}]` : "—";
    const rowB = Array.isArray(exc.result.row_numbers_b) && exc.result.row_numbers_b.length ? `[${exc.result.row_numbers_b.join(", ")}]` : "—";

    const evidencePanel = el("section", { className: "ds-panel p-4 mb-3" }, [
      el("div", { className: "d-flex flex-wrap justify-content-between align-items-center gap-2 mb-3" }, [
        el("h2", { className: "ds-card-heading mb-0" }, "Record and differences"),
        el("div", { className: "d-flex align-items-center gap-2 small" }, [
          createBadge({ label: rMeta.label, tone: rMeta.tone, iconName: rMeta.icon }),
          el("span", { className: "ds-meta ds-mono" }, `A: ${rowA} · B: ${rowB}`),
          el("span", { className: "ds-meta" }, `${details.length} ${details.length === 1 ? "detail" : "details"}`),
        ]),
      ]),
      details.length === 0
        ? createEmptyState({ title: "No detail rows are attached to this result.", iconName: "info-circle" })
        : el("div", { className: "table-responsive" }, [
            el("table", { className: "table table-sm ds-table mb-0" }, [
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
          ]),
    ]);

    // 2. Activity tabs (Comments / History)
    const commentsTabBtn = el(
      "button",
      {
        id: "tab-comments",
        type: "button",
        role: "tab",
        className: "ds-tab-btn",
        "aria-controls": "panel-comments",
        "aria-selected": activeTab === "comments" ? "true" : "false",
        tabindex: activeTab === "comments" ? "0" : "-1",
      },
      `Comments (${exc.comments.length})`
    );
    const historyTabBtn = el(
      "button",
      {
        id: "tab-history",
        type: "button",
        role: "tab",
        className: "ds-tab-btn",
        "aria-controls": "panel-history",
        "aria-selected": activeTab === "history" ? "true" : "false",
        tabindex: activeTab === "history" ? "0" : "-1",
      },
      `History (${exc.history.length})`
    );

    const commentAlert = createAlertBox();
    const commentList = el(
      "div",
      { className: "mb-3" },
      exc.comments.length === 0
        ? [el("p", { className: "ds-meta mb-0" }, "No comments yet.")]
        : exc.comments.map((c) =>
            el("article", { className: "ds-comment-card" }, [
              el("div", { className: "d-flex justify-content-between align-items-center gap-2 mb-1 small" }, [
                el("strong", {}, c.author ? c.author.full_name : "Unknown user"),
                el("span", { className: "ds-meta", title: formatUtcTitle(c.created_at) }, formatDateTime(c.created_at)),
              ]),
              el("div", { className: "ds-comment-body" }, c.body),
            ])
          )
    );

    let commentComposer = null;
    if (canEdit) {
      const commentArea = el("textarea", {
        id: "ds-exc-comment-body",
        className: "form-control",
        rows: 3,
        maxlength: 4000,
        placeholder: "Share findings, confirmations, or next steps…",
      });
      const commentCounter = el("span", { className: "ds-meta ds-tabular" }, "0 / 4000");
      const commentBtn = el("button", { type: "submit", className: "btn ds-btn-primary btn-sm" }, "Add comment");
      commentArea.addEventListener("input", () => {
        commentCounter.textContent = `${commentArea.value.length} / 4000`;
        setDirtyFlag(commentArea.value.trim().length > 0);
      });
      commentComposer = el(
        "form",
        {
          className: "border-top pt-3",
          on: {
            submit: async (event) => {
              event.preventDefault();
              commentAlert.hide();
              const text = commentArea.value.trim();
              if (!text) {
                commentAlert.show("Enter a comment before posting.", { variant: "danger" });
                commentArea.focus();
                return;
              }
              setBusy(commentBtn, true, "Posting…", "Add comment");
              try {
                await apiRequest("POST", `/exceptions/${exc.id}/comments`, {
                  org: true,
                  body: { body: text },
                });
                setDirtyFlag(false);
                showToast("Comment added.", { variant: "success" });
                await load();
              } catch (err) {
                commentAlert.show(err.message || "Could not post comment.", {
                  variant: "danger",
                  requestId: err.requestId,
                });
                setBusy(commentBtn, false, "", "Add comment");
              }
            },
          },
        },
        [
          commentAlert.element,
          el("label", { for: "ds-exc-comment-body", className: "form-label small fw-semibold" }, "Add a comment"),
          commentArea,
          el("div", { className: "d-flex justify-content-between align-items-center mt-2" }, [
            commentCounter,
            commentBtn,
          ]),
        ]
      );
    } else {
      commentComposer = el("p", { className: "ds-meta mb-0 border-top pt-2" }, "Viewers can read comments but cannot add them.");
    }

    const commentsPanel = el("div", { id: "panel-comments", role: "tabpanel", "aria-labelledby": "tab-comments" }, [
      commentList,
      commentComposer,
    ]);
    commentsPanel.hidden = activeTab !== "comments";

    const historyPanel = el("div", { id: "panel-history", role: "tabpanel", "aria-labelledby": "tab-history" }, [
      el(
        "ul",
        { className: "ds-timeline" },
        exc.history.map((h) =>
          el("li", { className: "ds-timeline-item" }, [
            el("div", { className: "text-center pt-1 ds-meta" }, [icon(historyIcon(h.action))]),
            el("div", {}, [
              el("div", { className: "small fw-medium" }, renderHistorySentence(h)),
              el("div", { className: "ds-meta small", title: formatUtcTitle(h.created_at) }, formatDateTime(h.created_at)),
              h.note ? el("div", { className: "ds-timeline-note" }, h.note) : null,
            ]),
          ])
        )
      ),
    ]);
    historyPanel.hidden = activeTab !== "history";

    const selectTab = (next) => {
      activeTab = next;
      const isComments = next === "comments";
      commentsTabBtn.setAttribute("aria-selected", isComments ? "true" : "false");
      commentsTabBtn.setAttribute("tabindex", isComments ? "0" : "-1");
      historyTabBtn.setAttribute("aria-selected", isComments ? "false" : "true");
      historyTabBtn.setAttribute("tabindex", isComments ? "-1" : "0");
      commentsPanel.hidden = !isComments;
      historyPanel.hidden = isComments;
      window.history.replaceState(null, "", `#/exceptions/${exc.id}?tab=${next}`);
    };

    commentsTabBtn.addEventListener("click", () => selectTab("comments"));
    historyTabBtn.addEventListener("click", () => selectTab("history"));
    const onTabKeyDown = (event) => {
      if (event.key === "ArrowRight" || event.key === "ArrowLeft") {
        event.preventDefault();
        const next = activeTab === "comments" ? "history" : "comments";
        selectTab(next);
        (next === "comments" ? commentsTabBtn : historyTabBtn).focus();
      }
    };
    commentsTabBtn.addEventListener("keydown", onTabKeyDown);
    historyTabBtn.addEventListener("keydown", onTabKeyDown);

    const activityPanel = el("section", { className: "ds-panel p-4" }, [
      el("div", { className: "ds-tablist", role: "tablist", "aria-label": "Case activity" }, [
        commentsTabBtn,
        historyTabBtn,
      ]),
      commentsPanel,
      historyPanel,
    ]);

    // 3. Workflow panel (right column)
    let workflowPanel;
    if (!canEdit) {
      workflowPanel = el("aside", { className: "ds-panel p-4 ds-case-sticky" }, [
        el("h2", { className: "ds-card-heading mb-3" }, "Case state"),
        el("dl", { className: "row small mb-0" }, [
          el("dt", { className: "col-5 ds-meta" }, "Status"),
          el("dd", { className: "col-7" }, sMeta.label),
          el("dt", { className: "col-5 ds-meta" }, "Assignee"),
          el("dd", { className: "col-7" }, exc.assignee ? exc.assignee.full_name : "Unassigned"),
        ]),
        el("p", { className: "ds-meta mt-3 mb-0" }, "Your role has view-only access to exceptions."),
      ]);
    } else {
      const panelAlert = createAlertBox();
      const currentAssigneeVal = exc.assignee ? String(exc.assignee.id) : "";
      const assigneeOptions = [el("option", { value: "", selected: !currentAssigneeVal }, "Unassigned")];
      const seen = new Set();
      if (exc.assignee) {
        seen.add(String(exc.assignee.id));
        assigneeOptions.push(
          el("option", { value: String(exc.assignee.id), selected: true }, `${exc.assignee.full_name} (current)`)
        );
      }
      for (const m of eligibleMembers) {
        const uid = String(m.user.id);
        if (seen.has(uid)) continue;
        assigneeOptions.push(el("option", { value: uid }, `${m.user.full_name} (${m.role})`));
      }
      const assigneeSelect = el(
        "select",
        { id: "ds-exc-assignee", className: "form-select form-select-sm" },
        assigneeOptions
      );

      const statusSelect = el(
        "select",
        { id: "ds-exc-status", className: "form-select form-select-sm" },
        [
          el("option", { value: "" }, "No status change"),
          ...(exc.available_transitions || []).map((t) =>
            el("option", { value: t }, TRANSITION_LABELS[t] || t)
          ),
        ]
      );

      const noteLabel = el("label", { for: "ds-exc-note", className: "form-label small fw-semibold" }, NOTE_META[""].label);
      const noteHelp = el("div", { className: "form-text" }, NOTE_META[""].help);
      const noteArea = el("textarea", {
        id: "ds-exc-note",
        className: "form-control form-control-sm",
        rows: 3,
        maxlength: 4000,
      });
      const noteCounter = el("div", { className: "ds-meta small ds-tabular mt-1" }, "0 / 4000");
      const updateBtn = el("button", { type: "submit", className: "btn ds-btn-primary w-100", disabled: true }, "Update exception");

      const syncWorkflowState = () => {
        const target = statusSelect.value;
        const meta = NOTE_META[target] || NOTE_META[""];
        noteLabel.textContent = meta.label;
        noteHelp.textContent = meta.help;
        const assigneeChanged = assigneeSelect.value !== currentAssigneeVal;
        const statusChanged = target !== "";
        updateBtn.disabled = !(assigneeChanged || statusChanged);
        setDirtyFlag(noteArea.value.trim().length > 0);
      };

      assigneeSelect.addEventListener("change", syncWorkflowState);
      statusSelect.addEventListener("change", syncWorkflowState);
      noteArea.addEventListener("input", () => {
        noteCounter.textContent = `${noteArea.value.length} / 4000`;
        syncWorkflowState();
      });

      const form = el(
        "form",
        {
          on: {
            submit: async (event) => {
              event.preventDefault();
              panelAlert.hide();
              const target = statusSelect.value;
              const assigneeChanged = assigneeSelect.value !== currentAssigneeVal;
              const statusChanged = target !== "";
              if (!assigneeChanged && !statusChanged) return;

              const noteTrimmed = noteArea.value.trim();
              const noteMeta = NOTE_META[target] || NOTE_META[""];
              if (statusChanged && noteMeta.required && !noteTrimmed) {
                panelAlert.show(noteMeta.help, { variant: "danger" });
                noteArea.focus();
                return;
              }

              const patchBody = {};
              if (assigneeChanged) {
                patchBody.assignee_id = assigneeSelect.value ? Number(assigneeSelect.value) : null;
              }
              if (statusChanged) {
                patchBody.status = target;
                if (noteTrimmed) patchBody.note = noteTrimmed;
              }

              setBusy(updateBtn, true, "Updating…", "Update exception");
              try {
                const updated = await apiRequest("PATCH", `/exceptions/${exc.id}`, {
                  org: true,
                  body: patchBody,
                });
                setDirtyFlag(false);
                if (assigneeChanged && statusChanged) {
                  showToast(`Exception updated (status: ${exceptionStatusMeta(updated.status).label}).`, { variant: "success" });
                } else if (statusChanged) {
                  showToast(`Status changed to ${exceptionStatusMeta(updated.status).label}.`, { variant: "success" });
                } else if (updated.assignee) {
                  showToast(`Exception assigned to ${updated.assignee.full_name}.`, { variant: "success" });
                } else {
                  showToast("Exception unassigned.", { variant: "success" });
                }
                renderDetail(updated, { focusStatus: true });
              } catch (err) {
                setBusy(updateBtn, false, "", "Update exception");
                if (err.code === "invalid_status_transition") {
                  showToast("This exception changed since you loaded it. Latest state loaded.", { variant: "warning" });
                  await load();
                  return;
                }
                panelAlert.show(err.message || "Could not update exception.", {
                  variant: "danger",
                  requestId: err.requestId,
                });
              }
            },
          },
        },
        [
          panelAlert.element,
          el("div", { className: "mb-3" }, [
            el("label", { for: "ds-exc-assignee", className: "form-label small fw-semibold" }, "Assignee"),
            assigneeSelect,
            el("div", { className: "form-text" }, "Only active Administrators and Analysts can be assigned."),
          ]),
          el("div", { className: "mb-3" }, [
            el("label", { for: "ds-exc-status", className: "form-label small fw-semibold" }, "Status transition"),
            statusSelect,
            el(
              "div",
              { className: "form-text" },
              "Open → In progress/Resolved · In progress → Resolved · Resolved → Closed/Reopened · Closed → Reopened."
            ),
          ]),
          el("div", { className: "mb-3" }, [noteLabel, noteArea, noteCounter, noteHelp]),
          updateBtn,
        ]
      );

      workflowPanel = el("aside", { className: "ds-panel p-4 ds-case-sticky", "aria-label": "Case actions" }, [
        el("h2", { className: "ds-card-heading mb-3" }, "Case actions"),
        form,
      ]);
    }

    body.appendChild(header);
    body.appendChild(el("div", { className: "ds-case-grid" }, [el("div", {}, [evidencePanel, activityPanel]), workflowPanel]));

    if (focusStatus && statusBadgeRef && typeof statusBadgeRef.focus === "function") {
      statusBadgeRef.focus();
    }
  };

  const load = async () => {
    clear(body);
    body.appendChild(createLoadingState("Loading exception case…"));
    try {
      const promises = [apiRequest("GET", `/exceptions/${exceptionId}`, { org: true, signal: controller.signal })];
      if (canEdit && st.activeOrganizationId) {
        promises.push(
          apiRequest("GET", `/organizations/${st.activeOrganizationId}/members`, {
            query: { page_size: 100 },
            signal: controller.signal,
          }).catch(() => ({ items: [] }))
        );
      }
      const [exc, memberPage] = await Promise.all(promises);
      if (memberPage && Array.isArray(memberPage.items)) {
        eligibleMembers = memberPage.items.filter(
          (m) =>
            m.user &&
            m.user.is_active !== false &&
            (m.role === "administrator" || m.role === "analyst")
        );
      }
      renderDetail(exc);
    } catch (err) {
      if (err && err.name === "AbortError") return;
      clear(body);
      if (err.status === 404) {
        body.appendChild(
          el("section", { className: "ds-panel" }, [
            el("div", { className: "ds-state-block" }, [
              el("h1", { id: "page-heading", tabindex: "-1" }, "Exception not found"),
              el("p", { className: "ds-meta mt-2" }, "This exception does not exist in the active organization."),
              el("a", { href: "#/exceptions", className: "btn ds-btn-primary btn-sm mt-2" }, "Back to exceptions"),
            ]),
          ])
        );
        return;
      }
      body.appendChild(
        createErrorState({
          title: "Unable to load exception",
          message: err.message || "Please try again.",
          requestId: err.requestId,
          onRetry: load,
        })
      );
    }
  };

  load();
  return () => {
    setDirtyFlag(false);
    controller.abort();
  };
}
