/* P08 — Reconciliation configuration page (#/reconciliation/new). */

import { apiRequest } from "../api.js";
import { createAlertBox } from "../components/form.js";
import { createBadge } from "../components/status-badge.js";
import { showToast } from "../components/toast.js";
import { formatDateTime, scenarioMeta } from "../format.js";
import { canRunReconciliation } from "../permissions.js";
import { getState } from "../state.js";
import { clear, el, icon, setBusy } from "../ui.js";

export function mountReconciliationNew({ root, setDirty }) {
  clear(root);
  const st = getState();
  if (!canRunReconciliation(st.activeRole)) {
    root.appendChild(
      el("section", { className: "ds-panel" }, [
        el("div", { className: "ds-state-block" }, [
          el("h1", { id: "page-heading", tabindex: "-1" }, "Forbidden"),
          el("p", { className: "ds-meta mt-2" }, "Your role cannot create reconciliation jobs."),
          el("a", { href: "#/reconciliation", className: "btn ds-btn-primary btn-sm mt-2" }, "Back to reconciliation"),
        ]),
      ])
    );
    return () => {};
  }

  const controller = new AbortController();
  let mappingList = [];
  let datasetList = [];
  let selectedMapping = null;
  let selectedA = null;
  let selectedB = null;
  let jobName = "";
  let dirty = false;

  const markDirty = () => {
    dirty = true;
    if (typeof setDirty === "function") setDirty(true);
  };
  const clearDirty = () => {
    dirty = false;
    if (typeof setDirty === "function") setDirty(false);
  };

  const alertBox = createAlertBox();
  const pairError = el("div", { className: "ds-alert ds-alert-danger mt-2", role: "alert" });
  pairError.hidden = true;
  const compatBox = el("div", { className: "mt-3" });
  const mappingSummary = el("div", { className: "mt-2" });
  const cardA = el("div", { className: "mt-2" });
  const cardB = el("div", { className: "mt-2" });
  const reviewBody = el("div", {});

  const mappingSelect = el("select", { id: "ds-rec-mapping", className: "form-select" }, [
    el("option", { value: "" }, "Select a column mapping…"),
  ]);
  const dsASelect = el("select", { id: "ds-rec-a", className: "form-select" }, [
    el("option", { value: "" }, "Select Dataset A (source)…"),
  ]);
  const dsBSelect = el("select", { id: "ds-rec-b", className: "form-select" }, [
    el("option", { value: "" }, "Select Dataset B (comparison)…"),
  ]);
  const nameInput = el("input", {
    id: "ds-rec-name",
    type: "text",
    className: "form-control",
    maxlength: 150,
    required: true,
    placeholder: "e.g. HR vs Payroll — March 2026",
  });
  const submitBtn = el(
    "button",
    { type: "button", className: "btn ds-btn-primary w-100", disabled: true },
    "Run reconciliation"
  );

  const computeCompatibility = () => {
    if (!selectedMapping || !selectedA || !selectedB) return { ready: false, compatible: false, missingA: [], missingB: [] };
    if (selectedA.id === selectedB.id) return { ready: true, sameDataset: true, compatible: false, missingA: [], missingB: [] };

    const colsA = new Set((selectedA.columns || []).map((c) => c.name));
    const colsB = new Set((selectedB.columns || []).map((c) => c.name));
    const missingA = [];
    const missingB = [];
    for (const f of selectedMapping.fields || []) {
      if (!colsA.has(f.dataset_a_column)) missingA.push(f.dataset_a_column);
      if (!colsB.has(f.dataset_b_column)) missingB.push(f.dataset_b_column);
    }
    return {
      ready: true,
      sameDataset: false,
      compatible: missingA.length === 0 && missingB.length === 0,
      missingA,
      missingB,
    };
  };

  const renderDatasetCard = (container, ds, sideLabel) => {
    clear(container);
    if (!ds) return;
    container.appendChild(
      el("div", { className: "border rounded p-2 bg-body-tertiary small" }, [
        el("div", { className: "fw-semibold" }, `${sideLabel}: ${ds.name}`),
        el("div", { className: "ds-meta" }, `${ds.original_filename} · ${String(ds.file_format || "").toUpperCase()} · ${ds.row_count} rows · ${ds.column_count} cols`),
        el("div", { className: "ds-meta" }, [
          `Uploaded ${formatDateTime(ds.created_at)} · SHA-256 `,
          el("span", { className: "ds-mono" }, String(ds.file_sha256 || "").slice(0, 12)),
        ]),
      ])
    );
  };

  const renderMappingSummary = () => {
    clear(mappingSummary);
    if (!selectedMapping) return;
    const keyFields = selectedMapping.key_fields || [];
    const compareCount = Math.max(0, (selectedMapping.fields || []).length - keyFields.length);
    mappingSummary.appendChild(
      el("div", { className: "border rounded p-2 bg-body-tertiary small d-flex flex-wrap gap-3 align-items-center justify-content-between" }, [
        el("div", { className: "d-flex flex-wrap gap-2 align-items-center" }, [
          createBadge({ label: scenarioMeta(selectedMapping.scenario).label, tone: "neutral" }),
          ...keyFields.map((k) => el("span", { className: "ds-key-chip" }, k)),
          el("span", { className: "ds-meta" }, `${keyFields.length} key · ${compareCount} comparison`),
        ]),
        el("a", { href: `#/mappings/${selectedMapping.id}`, target: "_blank", rel: "noopener", className: "text-decoration-none" }, [
          "View mapping ",
          icon("box-arrow-up-right"),
        ]),
      ])
    );
  };

  const renderReviewAndState = () => {
    const compat = computeCompatibility();
    clear(pairError);
    pairError.hidden = true;
    clear(compatBox);

    if (compat.sameDataset) {
      pairError.textContent = "Dataset A and Dataset B must be different.";
      pairError.hidden = false;
    } else if (compat.ready && !compat.compatible) {
      compatBox.appendChild(
        el("div", { className: "ds-alert ds-alert-danger", role: "alert" }, [
          el("div", { className: "fw-semibold mb-1" }, "This mapping cannot run on these datasets"),
          compat.missingA.length > 0
            ? el("div", { className: "small" }, `Dataset A missing columns: ${compat.missingA.join(", ")}`)
            : null,
          compat.missingB.length > 0
            ? el("div", { className: "small" }, `Dataset B missing columns: ${compat.missingB.join(", ")}`)
            : null,
        ])
      );
    } else if (compat.ready && compat.compatible) {
      compatBox.appendChild(
        el("div", { className: "ds-alert ds-alert-success", role: "status" }, [
          icon("check-circle", "me-1"),
          "All mapped columns exist in both datasets.",
        ])
      );
    }

    const canSubmit = compat.ready && compat.compatible && jobName.trim().length >= 2 && jobName.trim().length <= 150;
    submitBtn.disabled = !canSubmit;

    clear(reviewBody);
    if (!selectedMapping && !selectedA && !selectedB) {
      reviewBody.appendChild(el("p", { className: "ds-meta mb-3" }, "Choose a mapping and both datasets to review the snapshot summary."));
      return;
    }

    if (selectedMapping) {
      reviewBody.appendChild(
        el("div", { className: "mb-3" }, [
          el("div", { className: "ds-meta" }, "Mapping"),
          el("div", { className: "fw-semibold" }, selectedMapping.name),
          el("div", { className: "ds-meta" }, scenarioMeta(selectedMapping.scenario).label),
        ])
      );

      const ruleList = el("ul", { className: "list-unstyled small mb-3" });
      for (const f of selectedMapping.fields || []) {
        const opts = [f.is_key ? "key" : f.comparison_type];
        if (f.comparison_type === "number" && f.numeric_tolerance) opts.push(`tol ${f.numeric_tolerance}`);
        if (f.comparison_type === "date" && Array.isArray(f.date_formats) && f.date_formats.length) {
          opts.push(f.date_formats.join(" "));
        }
        if (f.is_required && !f.is_key) opts.push("required");
        ruleList.appendChild(
          el("li", { className: "py-1 border-bottom" }, [
            el("div", { className: "ds-mono" }, `${f.dataset_a_column} → ${f.dataset_b_column}`),
            el("div", { className: "ds-meta" }, opts.join(" · ")),
          ])
        );
      }
      reviewBody.appendChild(ruleList);
    }

    if (selectedA || selectedB) {
      reviewBody.appendChild(
        el("div", { className: "mb-3 small" }, [
          el("div", {}, `Dataset A: ${selectedA ? `${selectedA.name} (${selectedA.row_count} rows)` : "Not selected"}`),
          el("div", {}, `Dataset B: ${selectedB ? `${selectedB.name} (${selectedB.row_count} rows)` : "Not selected"}`),
        ])
      );
    }

    if (selectedMapping && selectedA && selectedB) {
      const mappedA = new Set((selectedMapping.fields || []).map((f) => f.dataset_a_column));
      const mappedB = new Set((selectedMapping.fields || []).map((f) => f.dataset_b_column));
      const ignoredA = (selectedA.columns || []).map((c) => c.name).filter((n) => !mappedA.has(n));
      const ignoredB = (selectedB.columns || []).map((c) => c.name).filter((n) => !mappedB.has(n));

      reviewBody.appendChild(
        el("div", { className: "mb-3 small" }, [
          el("div", { className: "ds-meta mb-1" }, "Ignored in Dataset A"),
          el("div", {}, ignoredA.length ? ignoredA.join(", ") : "None."),
          el("div", { className: "ds-meta mt-2 mb-1" }, "Ignored in Dataset B"),
          el("div", {}, ignoredB.length ? ignoredB.join(", ") : "None."),
        ])
      );
    }
  };

  const handleSubmit = async () => {
    alertBox.hide();
    const compat = computeCompatibility();
    if (!compat.ready || !compat.compatible) return;
    const trimmed = jobName.trim();
    if (trimmed.length < 2 || trimmed.length > 150) {
      alertBox.show("Job name must be between 2 and 150 characters.", { variant: "danger" });
      nameInput.focus();
      return;
    }

    setBusy(submitBtn, true, "Creating job…", "Run reconciliation");
    try {
      const created = await apiRequest("POST", "/reconciliation", {
        org: true,
        body: {
          name: trimmed,
          dataset_a_id: selectedA.id,
          dataset_b_id: selectedB.id,
          mapping_id: selectedMapping.id,
        },
      });
      clearDirty();
      showToast("Reconciliation job created and queued.", { variant: "success" });
      window.location.hash = `#/reconciliation/${created.id}`;
    } catch (err) {
      setBusy(submitBtn, false, "", "Run reconciliation");
      if (err.code === "mapping_incompatible" && err.details && err.details.length) {
        alertBox.show(err.details.map((d) => d.message).join(" "), {
          variant: "danger",
          requestId: err.requestId,
        });
        return;
      }
      alertBox.show(err.message || "Could not create reconciliation job.", {
        variant: "danger",
        requestId: err.requestId,
      });
    }
  };

  submitBtn.addEventListener("click", handleSubmit);

  mappingSelect.addEventListener("change", async () => {
    markDirty();
    const id = mappingSelect.value;
    selectedMapping = null;
    renderMappingSummary();
    renderReviewAndState();
    if (!id) return;
    try {
      selectedMapping = await apiRequest("GET", `/mappings/${id}`, { org: true, signal: controller.signal });
      renderMappingSummary();
      renderReviewAndState();
    } catch (err) {
      if (err && err.name === "AbortError") return;
      alertBox.show(err.message || "Selected mapping is no longer available.", { variant: "danger" });
    }
  });

  const loadSelectedDataset = async (side, id) => {
    markDirty();
    if (side === "a") {
      selectedA = null;
      renderDatasetCard(cardA, null, "Dataset A");
    } else {
      selectedB = null;
      renderDatasetCard(cardB, null, "Dataset B");
    }
    renderReviewAndState();
    if (!id) return;
    try {
      const ds = await apiRequest("GET", `/datasets/${id}`, { org: true, signal: controller.signal });
      if (side === "a") {
        selectedA = ds;
        renderDatasetCard(cardA, ds, "Dataset A");
      } else {
        selectedB = ds;
        renderDatasetCard(cardB, ds, "Dataset B");
      }
      renderReviewAndState();
    } catch (err) {
      if (err && err.name === "AbortError") return;
      alertBox.show(err.message || "Selected dataset is no longer available.", { variant: "danger" });
    }
  };

  dsASelect.addEventListener("change", () => loadSelectedDataset("a", dsASelect.value));
  dsBSelect.addEventListener("change", () => loadSelectedDataset("b", dsBSelect.value));
  nameInput.addEventListener("input", () => {
    jobName = nameInput.value;
    if (jobName.trim()) markDirty();
    renderReviewAndState();
  });

  const header = el("header", { className: "ds-page-header" }, [
    el("nav", { "aria-label": "Breadcrumb", className: "ds-meta mb-1" }, [
      el("a", { href: "#/reconciliation", className: "text-decoration-none" }, "Reconciliation"),
      " / New job",
    ]),
    el("h1", { id: "page-heading", tabindex: "-1" }, "New reconciliation"),
    el(
      "p",
      { className: "ds-page-subtitle mb-0" },
      "Choose what to compare and how. The job runs in the background, never edits either file, and saves a snapshot of the rules it ran with."
    ),
  ]);

  const formColumn = el("div", {}, [
    alertBox.element,
    el("section", { className: "ds-panel p-4 mb-3", "aria-labelledby": "step-1-heading" }, [
      el("h2", { id: "step-1-heading", className: "ds-card-heading mb-2" }, "1. Choose mapping"),
      el("label", { for: "ds-rec-mapping", className: "form-label small" }, "Mapping"),
      mappingSelect,
      mappingSummary,
    ]),
    el("section", { className: "ds-panel p-4 mb-3", "aria-labelledby": "step-2-heading" }, [
      el("h2", { id: "step-2-heading", className: "ds-card-heading mb-2" }, "2. Choose datasets"),
      el("div", { className: "row g-3" }, [
        el("div", { className: "col-md-6" }, [
          el("label", { for: "ds-rec-a", className: "form-label small" }, "Dataset A (source)"),
          dsASelect,
          cardA,
        ]),
        el("div", { className: "col-md-6" }, [
          el("label", { for: "ds-rec-b", className: "form-label small" }, "Dataset B (comparison)"),
          dsBSelect,
          cardB,
        ]),
      ]),
      pairError,
      compatBox,
    ]),
    el("section", { className: "ds-panel p-4", "aria-labelledby": "step-3-heading" }, [
      el("h2", { id: "step-3-heading", className: "ds-card-heading mb-2" }, "3. Name and run"),
      el("label", { for: "ds-rec-name", className: "form-label small" }, "Job name"),
      nameInput,
      el(
        "div",
        { className: "form-text mt-2" },
        "This creates a queued reconciliation job. Original source datasets are never modified."
      ),
    ]),
  ]);

  const reviewPanel = el("aside", { className: "ds-panel p-4 ds-review-sticky", "aria-label": "Run review" }, [
    el("h2", { className: "ds-card-heading mb-3" }, "Run review"),
    reviewBody,
    el(
      "div",
      { className: "ds-meta border-top pt-3 mt-3 mb-3" },
      "The job snapshots this mapping and both dataset metadata at creation. Later edits do not change this run."
    ),
    el("div", { className: "d-grid gap-2" }, [
      submitBtn,
      el("a", { href: "#/reconciliation", className: "btn ds-btn-secondary w-100" }, "Cancel"),
    ]),
  ]);

  root.appendChild(header);
  root.appendChild(el("div", { className: "ds-recon-config-grid" }, [formColumn, reviewPanel]));
  renderReviewAndState();

  Promise.all([
    apiRequest("GET", "/mappings", { org: true, query: { page_size: 100 }, signal: controller.signal }),
    apiRequest("GET", "/datasets", { org: true, query: { page_size: 100 }, signal: controller.signal }),
  ])
    .then(([mPage, dPage]) => {
      mappingList = mPage.items || [];
      datasetList = dPage.items || [];
      for (const m of mappingList) {
        mappingSelect.appendChild(
          el("option", { value: String(m.id) }, `${m.name} (${scenarioMeta(m.scenario).label} · ${m.field_count} fields)`)
        );
      }
      for (const ds of datasetList) {
        const label = `${ds.name} (${String(ds.file_format || "").toUpperCase()} · ${ds.row_count} rows)`;
        dsASelect.appendChild(el("option", { value: String(ds.id) }, label));
        dsBSelect.appendChild(el("option", { value: String(ds.id) }, label));
      }
    })
    .catch((err) => {
      if (err && err.name === "AbortError") return;
      alertBox.show(err.message || "Could not load mappings or datasets.", {
        variant: "danger",
        requestId: err.requestId,
      });
    });

  return () => {
    if (dirty) clearDirty();
    controller.abort();
  };
}
