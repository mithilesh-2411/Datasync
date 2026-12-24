/* P07 — Column mapping create / edit page (#/mappings/new, #/mappings/:mappingId/edit). */

import { apiRequest } from "../api.js";
import { confirmDialog } from "../components/confirm-dialog.js";
import { createErrorState, createLoadingState } from "../components/data-state.js";
import { createAlertBox } from "../components/form.js";
import { showToast } from "../components/toast.js";
import { SCENARIO_OPTIONS } from "../format.js";
import { canManageMappings } from "../permissions.js";
import { getState } from "../state.js";
import { clear, el, icon, setBusy } from "../ui.js";

const MAX_FIELDS = 50;
const TOLERANCE_RE = /^\d{1,15}(\.\d{1,6})?$/;
const SUPPORTED_DIRECTIVES = new Set(["Y", "y", "m", "d", "H", "M", "S", "f", "z", "%"]);

function normalizeColName(name) {
  return String(name || "")
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_+|_+$/g, "");
}

function makeEmptyField() {
  return {
    uid: `f-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
    dataset_a_column: "",
    dataset_b_column: "",
    is_key: false,
    comparison_type: "string",
    normalize_whitespace: true,
    normalize_case: false,
    is_required: false,
    numeric_tolerance: "",
    date_formats_text: "",
    suggested: false,
  };
}

function isRowDirty(row) {
  return Boolean(
    row.dataset_a_column.trim() ||
      row.dataset_b_column.trim() ||
      row.is_key ||
      row.comparison_type !== "string" ||
      row.numeric_tolerance.trim() ||
      row.date_formats_text.trim()
  );
}

function validateDateFormats(text) {
  const parts = String(text || "")
    .split(",")
    .map((p) => p.trim())
    .filter(Boolean);
  if (parts.length > 10) return { error: "At most 10 date format patterns are allowed.", formats: null };
  const seen = new Set();
  for (const fmt of parts) {
    if (fmt.length > 32) return { error: `Date format "${fmt}" exceeds 32 characters.`, formats: null };
    if (seen.has(fmt)) return { error: `Duplicate date format "${fmt}".`, formats: null };
    seen.add(fmt);
    let i = 0;
    let hasDirective = false;
    while (i < fmt.length) {
      if (fmt[i] === "%") {
        if (i + 1 >= fmt.length) return { error: `Incomplete directive in "${fmt}".`, formats: null };
        const code = fmt[i + 1];
        if (!SUPPORTED_DIRECTIVES.has(code)) {
          return { error: `Unsupported directive "%${code}" in "${fmt}".`, formats: null };
        }
        if (code !== "%") hasDirective = true;
        i += 2;
      } else {
        i += 1;
      }
    }
    if (!hasDirective) return { error: `Date format "${fmt}" must contain at least one directive.`, formats: null };
  }
  return { error: null, formats: parts.length > 0 ? parts : null };
}

function validateDraft({ name, description, fields }) {
  const errors = [];
  const invalidRowIndexes = new Set();
  const trimmedName = name.trim();
  if (trimmedName.length < 2 || trimmedName.length > 150) {
    errors.push("Mapping name must be between 2 and 150 characters.");
  }
  if (description.trim().length > 500) {
    errors.push("Description must be 500 characters or fewer.");
  }
  if (fields.length === 0) {
    errors.push("At least one field mapping is required.");
  }
  if (fields.length > MAX_FIELDS) {
    errors.push(`At most ${MAX_FIELDS} fields are allowed.`);
  }

  let keyCount = 0;
  const seenA = new Set();
  const seenB = new Set();
  const payloadFields = [];

  fields.forEach((f, idx) => {
    const label = `Field ${idx + 1}`;
    const colA = f.dataset_a_column.trim();
    const colB = f.dataset_b_column.trim();
    if (!colA || !colB) {
      errors.push(`${label}: Both Dataset A and Dataset B column names are required.`);
      invalidRowIndexes.add(idx);
    }
    if (colA) {
      if (seenA.has(colA)) {
        errors.push(`${label}: Dataset A column "${colA}" is mapped more than once.`);
        invalidRowIndexes.add(idx);
      }
      seenA.add(colA);
    }
    if (colB) {
      if (seenB.has(colB)) {
        errors.push(`${label}: Dataset B column "${colB}" is mapped more than once.`);
        invalidRowIndexes.add(idx);
      }
      seenB.add(colB);
    }
    if (f.is_key) {
      keyCount += 1;
      if (f.comparison_type !== "string") {
        errors.push(`${label}: Key fields must use comparison type "string".`);
        invalidRowIndexes.add(idx);
      }
    }

    const rowPayload = {
      dataset_a_column: colA,
      dataset_b_column: colB,
      is_key: Boolean(f.is_key),
      comparison_type: f.is_key ? "string" : f.comparison_type,
      normalize_whitespace: Boolean(f.normalize_whitespace),
      normalize_case: f.comparison_type === "string" || f.is_key ? Boolean(f.normalize_case) : false,
      is_required: f.is_key ? true : Boolean(f.is_required),
    };

    if (rowPayload.comparison_type === "number") {
      const tol = f.numeric_tolerance.trim();
      if (tol !== "") {
        if (!TOLERANCE_RE.test(tol)) {
          errors.push(`${label}: Tolerance must be a non-negative plain decimal (up to 15 integer and 6 decimal digits).`);
          invalidRowIndexes.add(idx);
        } else {
          rowPayload.numeric_tolerance = tol;
        }
      }
    }

    if (rowPayload.comparison_type === "date") {
      const dfRes = validateDateFormats(f.date_formats_text);
      if (dfRes.error) {
        errors.push(`${label}: ${dfRes.error}`);
        invalidRowIndexes.add(idx);
      } else if (dfRes.formats) {
        rowPayload.date_formats = dfRes.formats;
      }
    }

    payloadFields.push(rowPayload);
  });

  if (fields.length > 0 && keyCount === 0) {
    errors.push("At least one field must be marked as a key.");
  }

  return { errors, invalidRowIndexes, payloadFields };
}

export function mountMappingEdit({ root, params, setDirty }) {
  clear(root);
  const st = getState();
  if (!canManageMappings(st.activeRole)) {
    root.appendChild(
      el("section", { className: "ds-panel" }, [
        el("div", { className: "ds-state-block" }, [
          el("h1", { id: "page-heading", tabindex: "-1" }, "Forbidden"),
          el("p", { className: "ds-meta mt-2" }, "Your role has read-only access to column mappings."),
          el("a", { href: "#/mappings", className: "btn ds-btn-primary btn-sm mt-2" }, "Back to mappings"),
        ]),
      ])
    );
    return () => {};
  }

  const mappingId = params && params.mappingId ? Number(params.mappingId) : null;
  const isEdit = Boolean(mappingId);
  const controller = new AbortController();

  let profileName = "";
  let profileDescription = "";
  let profileScenario = "custom";
  let fields = [makeEmptyField()];
  let guideColsA = [];
  let guideColsB = [];
  let invalidRows = new Set();

  const markDirty = () => {
    if (typeof setDirty === "function") setDirty(true);
  };
  const clearDirty = () => {
    if (typeof setDirty === "function") setDirty(false);
  };

  const statusLive = el("div", { className: "visually-hidden", role: "status", "aria-live": "polite" });
  const alertBox = createAlertBox();
  const fieldErrorBox = createAlertBox();

  const datalistA = el("datalist", { id: "ds-guide-cols-a" });
  const datalistB = el("datalist", { id: "ds-guide-cols-b" });

  const fieldsContainer = el("div", {});
  const fieldCountBadge = el("span", { className: "ds-meta ds-tabular" }, "1 of 50");
  const addFieldBtn = el(
    "button",
    {
      type: "button",
      className: "btn ds-btn-secondary btn-sm",
      on: {
        click: () => {
          if (fields.length >= MAX_FIELDS) return;
          fields.push(makeEmptyField());
          markDirty();
          renderFields();
        },
      },
    },
    [icon("plus-lg", "me-1"), "Add field"]
  );

  const suggestStatus = el("div", { className: "ds-meta mt-2" });
  const suggestBtn = el(
    "button",
    { type: "button", className: "btn ds-btn-secondary btn-sm", disabled: true },
    [icon("magic", "me-1"), "Suggest pairs"]
  );

  const syncDatalists = () => {
    clear(datalistA);
    guideColsA.forEach((c) => datalistA.appendChild(el("option", { value: c })));
    clear(datalistB);
    guideColsB.forEach((c) => datalistB.appendChild(el("option", { value: c })));
    suggestBtn.disabled = !(guideColsA.length > 0 && guideColsB.length > 0);
  };

  const renderFields = (focusTarget = null) => {
    clear(fieldsContainer);
    fieldCountBadge.textContent = `${fields.length} of ${MAX_FIELDS}`;
    addFieldBtn.disabled = fields.length >= MAX_FIELDS;

    fields.forEach((f, idx) => {
      const uid = f.uid;
      const moveUpBtn = el(
        "button",
        {
          type: "button",
          className: "btn ds-btn-secondary btn-sm",
          disabled: idx === 0,
          "aria-label": `Move field ${idx + 1} up`,
          on: {
            click: () => {
              if (idx === 0) return;
              const [item] = fields.splice(idx, 1);
              fields.splice(idx - 1, 0, item);
              markDirty();
              renderFields({ index: idx - 1, control: "up" });
            },
          },
        },
        [icon("arrow-up")]
      );
      const moveDownBtn = el(
        "button",
        {
          type: "button",
          className: "btn ds-btn-secondary btn-sm",
          disabled: idx === fields.length - 1,
          "aria-label": `Move field ${idx + 1} down`,
          on: {
            click: () => {
              if (idx >= fields.length - 1) return;
              const [item] = fields.splice(idx, 1);
              fields.splice(idx + 1, 0, item);
              markDirty();
              renderFields({ index: idx + 1, control: "down" });
            },
          },
        },
        [icon("arrow-down")]
      );
      const removeBtn = el(
        "button",
        {
          type: "button",
          className: "btn btn-outline-danger btn-sm",
          disabled: fields.length <= 1,
          title: fields.length <= 1 ? "A mapping needs at least one field." : `Remove field ${idx + 1}`,
          "aria-label": `Remove field ${idx + 1}`,
          on: {
            click: async () => {
              if (fields.length <= 1) return;
              if (isRowDirty(f)) {
                const ok = await confirmDialog({
                  title: `Remove Field ${idx + 1}?`,
                  message: "This field contains entered rules. Removing it cannot be undone until you cancel editing.",
                  confirmLabel: "Remove field",
                  danger: true,
                });
                if (!ok) return;
              }
              fields.splice(idx, 1);
              markDirty();
              renderFields();
              addFieldBtn.focus();
            },
          },
        },
        [icon("trash")]
      );

      const inputA = el("input", {
        id: `${uid}-a`,
        type: "text",
        className: "form-control form-control-sm ds-mono",
        value: f.dataset_a_column,
        maxlength: 200,
        required: true,
        list: guideColsA.length > 0 ? "ds-guide-cols-a" : undefined,
        placeholder: "e.g. employee_id",
        on: {
          input: () => {
            f.dataset_a_column = inputA.value;
            f.suggested = false;
            markDirty();
          },
        },
      });

      const inputB = el("input", {
        id: `${uid}-b`,
        type: "text",
        className: "form-control form-control-sm ds-mono",
        value: f.dataset_b_column,
        maxlength: 200,
        required: true,
        list: guideColsB.length > 0 ? "ds-guide-cols-b" : undefined,
        placeholder: "e.g. emp_id",
        on: {
          input: () => {
            f.dataset_b_column = inputB.value;
            f.suggested = false;
            markDirty();
          },
        },
      });

      const keyCheck = el("input", {
        id: `${uid}-key`,
        type: "checkbox",
        className: "form-check-input",
        checked: f.is_key,
        on: {
          change: () => {
            f.is_key = keyCheck.checked;
            if (f.is_key) {
              f.comparison_type = "string";
              f.is_required = true;
              f.numeric_tolerance = "";
              f.date_formats_text = "";
            }
            markDirty();
            renderFields();
          },
        },
      });

      const typeSelect = el(
        "select",
        {
          id: `${uid}-type`,
          className: "form-select form-select-sm",
          disabled: f.is_key,
          on: {
            change: () => {
              f.comparison_type = typeSelect.value;
              if (f.comparison_type !== "string") f.normalize_case = false;
              if (f.comparison_type !== "number") f.numeric_tolerance = "";
              if (f.comparison_type !== "date") f.date_formats_text = "";
              markDirty();
              renderFields();
            },
          },
        },
        [
          el("option", { value: "string", selected: f.comparison_type === "string" }, "string"),
          el("option", { value: "number", selected: f.comparison_type === "number" }, "number"),
          el("option", { value: "date", selected: f.comparison_type === "date" }, "date"),
          el("option", { value: "boolean", selected: f.comparison_type === "boolean" }, "boolean"),
        ]
      );

      const wsCheck = el("input", {
        id: `${uid}-ws`,
        type: "checkbox",
        className: "form-check-input",
        checked: f.normalize_whitespace,
        on: {
          change: () => {
            f.normalize_whitespace = wsCheck.checked;
            markDirty();
          },
        },
      });

      const caseCheck = el("input", {
        id: `${uid}-case`,
        type: "checkbox",
        className: "form-check-input",
        checked: f.normalize_case,
        disabled: f.comparison_type !== "string" && !f.is_key,
        on: {
          change: () => {
            f.normalize_case = caseCheck.checked;
            markDirty();
          },
        },
      });

      const reqCheck = el("input", {
        id: `${uid}-req`,
        type: "checkbox",
        className: "form-check-input",
        checked: f.is_key ? true : f.is_required,
        disabled: f.is_key,
        on: {
          change: () => {
            f.is_required = reqCheck.checked;
            markDirty();
          },
        },
      });

      const conditionalOptions = [];
      if (f.comparison_type === "number" && !f.is_key) {
        const tolInput = el("input", {
          id: `${uid}-tol`,
          type: "text",
          inputmode: "decimal",
          className: "form-control form-control-sm ds-mono",
          placeholder: "0",
          value: f.numeric_tolerance,
          on: {
            input: () => {
              f.numeric_tolerance = tolInput.value;
              markDirty();
            },
          },
        });
        conditionalOptions.push(
          el("div", { className: "col-md-6" }, [
            el("label", { for: `${uid}-tol`, className: "form-label small mb-1" }, "Numeric tolerance"),
            tolInput,
            el(
              "div",
              { className: "form-text" },
              "Absolute allowed difference; 0 means exact. Up to 15 integer digits and 6 decimals. Plain numbers only."
            ),
          ])
        );
      }
      if (f.comparison_type === "date" && !f.is_key) {
        const dfInput = el("input", {
          id: `${uid}-df`,
          type: "text",
          className: "form-control form-control-sm ds-mono",
          placeholder: "%d/%m/%Y, %m/%d/%Y",
          value: f.date_formats_text,
          on: {
            input: () => {
              f.date_formats_text = dfInput.value;
              markDirty();
            },
          },
        });
        conditionalOptions.push(
          el("div", { className: "col-md-8" }, [
            el("label", { for: `${uid}-df`, className: "form-label small mb-1" }, "Date formats (comma-separated)"),
            dfInput,
            el(
              "div",
              { className: "form-text" },
              "Max 10 patterns (≤ 32 chars). Directives: %Y %y %m %d %H %M %S %f %z %%. Leave blank for built-in ISO / slash / dash / dot parsers."
            ),
          ])
        );
      }

      const fieldset = el(
        "fieldset",
        { className: `ds-mapping-field-card${invalidRows.has(idx) ? " is-invalid" : ""}` },
        [
          el("div", { className: "d-flex justify-content-between align-items-center mb-2 gap-2 flex-wrap" }, [
            el("div", { className: "d-flex align-items-center gap-2" }, [
              el("legend", { className: "ds-mapping-field-legend" }, `Field ${idx + 1}`),
              f.suggested ? el("span", { className: "ds-badge ds-badge-info" }, "Suggested — review") : null,
              f.is_key ? el("span", { className: "ds-badge ds-badge-info" }, [icon("key"), "Key"]) : null,
            ]),
            el("div", { className: "d-flex gap-1" }, [moveUpBtn, moveDownBtn, removeBtn]),
          ]),
          el("div", { className: "row g-2" }, [
            el("div", { className: "col-md-4" }, [
              el("label", { for: `${uid}-a`, className: "form-label small mb-1" }, "Dataset A column"),
              inputA,
            ]),
            el("div", { className: "col-md-4" }, [
              el("label", { for: `${uid}-b`, className: "form-label small mb-1" }, "Dataset B column"),
              inputB,
            ]),
            el("div", { className: "col-md-4" }, [
              el("label", { for: `${uid}-type`, className: "form-label small mb-1" }, "Comparison type"),
              typeSelect,
            ]),
          ]),
          el("div", { className: "d-flex flex-wrap gap-4 mt-2 pt-1 align-items-center" }, [
            el("div", { className: "form-check mb-0" }, [
              keyCheck,
              el("label", { for: `${uid}-key`, className: "form-check-label small" }, "Key field"),
            ]),
            el("div", { className: "form-check mb-0" }, [
              wsCheck,
              el("label", { for: `${uid}-ws`, className: "form-check-label small" }, "Normalize whitespace"),
            ]),
            el("div", { className: "form-check mb-0" }, [
              caseCheck,
              el("label", { for: `${uid}-case`, className: "form-check-label small" }, "Normalize case"),
            ]),
            el("div", { className: "form-check mb-0" }, [
              reqCheck,
              el(
                "label",
                { for: `${uid}-req`, className: "form-check-label small" },
                f.is_key ? "Always required" : "Required"
              ),
            ]),
          ]),
          f.is_key
            ? el("div", { className: "form-text mt-1" }, "Composite keys are ordered by field position and always compared as text.")
            : null,
          conditionalOptions.length > 0 ? el("div", { className: "row g-2 mt-2" }, conditionalOptions) : null,
        ]
      );

      fieldsContainer.appendChild(fieldset);

      if (focusTarget && focusTarget.index === idx) {
        if (focusTarget.control === "up") moveUpBtn.focus();
        if (focusTarget.control === "down") moveDownBtn.focus();
      }
    });
  };

  suggestBtn.addEventListener("click", () => {
    const usedA = new Set(fields.map((f) => f.dataset_a_column.trim()).filter(Boolean));
    const usedB = new Set(fields.map((f) => f.dataset_b_column.trim()).filter(Boolean));
    const normMapB = new Map();
    for (const colB of guideColsB) {
      const norm = normalizeColName(colB);
      if (norm && !normMapB.has(norm)) normMapB.set(norm, colB);
    }

    let added = 0;
    for (const colA of guideColsA) {
      if (fields.length >= MAX_FIELDS) break;
      const norm = normalizeColName(colA);
      const colB = normMapB.get(norm);
      if (!colB) continue;
      if (usedA.has(colA) || usedB.has(colB)) continue;
      const row = makeEmptyField();
      row.dataset_a_column = colA;
      row.dataset_b_column = colB;
      row.suggested = true;
      fields.push(row);
      usedA.add(colA);
      usedB.add(colB);
      added += 1;
    }

    if (added === 0) {
      suggestStatus.textContent = "No name matches found. Add fields manually.";
      statusLive.textContent = "No name matches found.";
    } else {
      // Remove a single untouched placeholder row if it was completely empty.
      if (fields.length > added && !isRowDirty(fields[0])) {
        fields.shift();
      }
      markDirty();
      renderFields();
      const msg = `${added} suggested ${added === 1 ? "pair" : "pairs"} added. Review before saving.`;
      suggestStatus.textContent = msg;
      statusLive.textContent = msg;
    }
  });

  const body = el("div", {});
  root.appendChild(body);

  const renderForm = (loadedName = "") => {
    clear(body);

    const nameInput = el("input", {
      id: "ds-map-name",
      type: "text",
      className: "form-control",
      maxlength: 150,
      required: true,
      value: profileName,
      placeholder: "e.g. HR vs Payroll Monthly",
      on: {
        input: () => {
          profileName = nameInput.value;
          markDirty();
        },
      },
    });
    const descInput = el("textarea", {
      id: "ds-map-desc",
      className: "form-control",
      maxlength: 500,
      rows: 2,
      placeholder: "Optional notes about how these two exports align.",
      on: {
        input: () => {
          profileDescription = descInput.value;
          markDirty();
        },
      },
    });
    descInput.value = profileDescription;

    const scenarioHelp = el("div", { className: "form-text" });
    const scenarioSelect = el(
      "select",
      {
        id: "ds-map-scenario",
        className: "form-select",
        on: {
          change: () => {
            profileScenario = scenarioSelect.value;
            const found = SCENARIO_OPTIONS.find((s) => s.value === profileScenario);
            scenarioHelp.textContent = found ? found.description : "";
            markDirty();
          },
        },
      },
      SCENARIO_OPTIONS.map((s) =>
        el("option", { value: s.value, selected: s.value === profileScenario }, s.label)
      )
    );
    const initialScenario = SCENARIO_OPTIONS.find((s) => s.value === profileScenario);
    scenarioHelp.textContent = initialScenario ? initialScenario.description : "";

    const guideSelectA = el(
      "select",
      { id: "ds-guide-a", className: "form-select form-select-sm" },
      [el("option", { value: "" }, "Select Dataset A (optional)…")]
    );
    const guideSelectB = el(
      "select",
      { id: "ds-guide-b", className: "form-select form-select-sm" },
      [el("option", { value: "" }, "Select Dataset B (optional)…")]
    );

    const loadGuideCols = async (datasetId, side) => {
      if (!datasetId) {
        if (side === "a") guideColsA = [];
        else guideColsB = [];
        syncDatalists();
        renderFields();
        return;
      }
      try {
        const ds = await apiRequest("GET", `/datasets/${datasetId}`, { org: true, signal: controller.signal });
        const cols = (ds.columns || []).map((c) => c.name);
        if (side === "a") guideColsA = cols;
        else guideColsB = cols;
        syncDatalists();
        renderFields();
      } catch (err) {
        if (err && err.name === "AbortError") return;
        showToast(err.message || "Could not load dataset columns.", { variant: "warning" });
      }
    };

    guideSelectA.addEventListener("change", () => loadGuideCols(guideSelectA.value, "a"));
    guideSelectB.addEventListener("change", () => loadGuideCols(guideSelectB.value, "b"));

    // Populate optional guidance dropdowns asynchronously.
    apiRequest("GET", "/datasets", { org: true, query: { page_size: 100 }, signal: controller.signal })
      .then((page) => {
        for (const ds of page.items || []) {
          guideSelectA.appendChild(el("option", { value: String(ds.id) }, `${ds.name} (${ds.column_count} cols)`));
          guideSelectB.appendChild(el("option", { value: String(ds.id) }, `${ds.name} (${ds.column_count} cols)`));
        }
      })
      .catch(() => {
        // Guidance is strictly optional; ignore non-critical load error.
      });

    const saveBtn = el("button", { type: "submit", className: "btn ds-btn-primary" }, "Save mapping");
    const headerDeleteBtn = isEdit
      ? el(
          "button",
          {
            type: "button",
            className: "btn btn-outline-danger btn-sm",
            on: {
              click: async () => {
                const ok = await confirmDialog({
                  title: `Delete "${loadedName || profileName}"?`,
                  message:
                    "Existing reconciliation jobs keep their saved configuration and are not affected. Only this reusable mapping is removed.",
                  confirmLabel: "Delete mapping",
                  danger: true,
                });
                if (!ok) return;
                try {
                  await apiRequest("DELETE", `/mappings/${mappingId}`, { org: true });
                  clearDirty();
                  showToast("Mapping deleted.", { variant: "success" });
                  window.location.hash = "#/mappings";
                } catch (err) {
                  showToast(err.message || "Could not delete mapping.", { variant: "danger" });
                }
              },
            },
          },
          [icon("trash", "me-1"), "Delete"]
        )
      : null;

    const form = el(
      "form",
      {
        novalidate: true,
        on: {
          submit: async (event) => {
            event.preventDefault();
            alertBox.hide();
            fieldErrorBox.hide();
            invalidRows = new Set();

            const check = validateDraft({ name: profileName, description: profileDescription, fields });
            if (check.errors.length > 0) {
              invalidRows = check.invalidRowIndexes;
              renderFields();
              fieldErrorBox.show(check.errors.join(" "), { variant: "danger" });
              fieldErrorBox.element.focus();
              return;
            }

            const payload = {
              name: profileName.trim(),
              description: profileDescription.trim() || null,
              scenario: profileScenario,
              fields: check.payloadFields,
            };

            setBusy(saveBtn, true, "Saving…", "Save mapping");
            try {
              const saved = isEdit
                ? await apiRequest("PUT", `/mappings/${mappingId}`, { org: true, body: payload })
                : await apiRequest("POST", "/mappings", { org: true, body: payload });
              clearDirty();
              showToast(isEdit ? "Mapping updated." : "Mapping created.", { variant: "success" });
              window.location.hash = `#/mappings/${saved.id}`;
            } catch (err) {
              setBusy(saveBtn, false, "", "Save mapping");
              if (err.code === "mapping_name_exists") {
                alertBox.show(err.message || "A mapping with this name already exists.", { variant: "danger" });
                nameInput.focus();
                return;
              }
              if (err.details && err.details.length > 0) {
                const detailText = err.details.map((d) => d.message).filter(Boolean).join(" ");
                fieldErrorBox.show(detailText || err.message, { variant: "danger", requestId: err.requestId });
                return;
              }
              alertBox.show(err.message || "Could not save mapping.", {
                variant: "danger",
                requestId: err.requestId,
              });
            }
          },
        },
      },
      [
        alertBox.element,
        el("section", { className: "ds-panel p-4 mb-3" }, [
          el("h2", { className: "ds-card-heading mb-3" }, "Profile"),
          el("div", { className: "row g-3" }, [
            el("div", { className: "col-md-7" }, [
              el("label", { for: "ds-map-name", className: "form-label" }, "Name"),
              nameInput,
            ]),
            el("div", { className: "col-md-5" }, [
              el("label", { for: "ds-map-scenario", className: "form-label" }, "Scenario"),
              scenarioSelect,
              scenarioHelp,
            ]),
            el("div", { className: "col-12" }, [
              el("label", { for: "ds-map-desc", className: "form-label" }, "Description (optional)"),
              descInput,
            ]),
          ]),
        ]),
        el("section", { className: "ds-panel p-4 mb-3" }, [
          el("div", { className: "d-flex justify-content-between align-items-center flex-wrap gap-2 mb-2" }, [
            el("h2", { className: "ds-card-heading mb-0" }, "Optional dataset guidance"),
            suggestBtn,
          ]),
          el(
            "p",
            { className: "ds-meta mb-3" },
            "Pick two datasets to get column suggestions and try matching pairs. Guidance is not saved with the mapping."
          ),
          el("div", { className: "row g-2" }, [
            el("div", { className: "col-md-6" }, [
              el("label", { for: "ds-guide-a", className: "form-label small mb-1" }, "Guide with Dataset A"),
              guideSelectA,
            ]),
            el("div", { className: "col-md-6" }, [
              el("label", { for: "ds-guide-b", className: "form-label small mb-1" }, "Guide with Dataset B"),
              guideSelectB,
            ]),
          ]),
          suggestStatus,
          datalistA,
          datalistB,
        ]),
        el("section", { className: "ds-panel p-4" }, [
          el("div", { className: "d-flex justify-content-between align-items-center flex-wrap gap-2 mb-2" }, [
            el("div", { className: "d-flex align-items-center gap-2" }, [
              el("h2", { className: "ds-card-heading mb-0" }, "Fields"),
              fieldCountBadge,
            ]),
            addFieldBtn,
          ]),
          el(
            "p",
            { className: "ds-meta mb-3" },
            "At least one key field is required. Key fields are compared as text so leading zeros are preserved. Duplicate detection is based on the normalized key."
          ),
          fieldErrorBox.element,
          fieldsContainer,
        ]),
        el("div", { className: "ds-sticky-footer" }, [
          el("a", { href: isEdit ? `#/mappings/${mappingId}` : "#/mappings", className: "btn ds-btn-secondary" }, "Cancel"),
          saveBtn,
        ]),
      ]
    );

    const header = el(
      "header",
      { className: "ds-page-header d-flex align-items-start justify-content-between gap-3 flex-wrap" },
      [
        el("div", {}, [
          el("nav", { "aria-label": "Breadcrumb", className: "ds-meta mb-1" }, [
            el("a", { href: "#/mappings", className: "text-decoration-none" }, "Mappings"),
            " / ",
            isEdit ? `${loadedName} / Edit` : "New mapping",
          ]),
          el("h1", { id: "page-heading", tabindex: "-1" }, isEdit ? `Edit ${loadedName}` : "New column mapping"),
        ]),
        el("div", {}, headerDeleteBtn ? [headerDeleteBtn] : []),
      ]
    );

    body.appendChild(statusLive);
    body.appendChild(header);
    body.appendChild(form);
    renderFields();
  };

  if (!isEdit) {
    renderForm();
    return () => {
      clearDirty();
      controller.abort();
    };
  }

  body.appendChild(createLoadingState("Loading mapping…"));
  apiRequest("GET", `/mappings/${mappingId}`, { org: true, signal: controller.signal })
    .then((m) => {
      profileName = m.name || "";
      profileDescription = m.description || "";
      profileScenario = m.scenario || "custom";
      fields = (m.fields || []).map((f) => ({
        uid: `f-${f.id}-${Math.random().toString(36).slice(2, 6)}`,
        dataset_a_column: f.dataset_a_column || "",
        dataset_b_column: f.dataset_b_column || "",
        is_key: Boolean(f.is_key),
        comparison_type: f.comparison_type || "string",
        normalize_whitespace: Boolean(f.normalize_whitespace),
        normalize_case: Boolean(f.normalize_case),
        is_required: Boolean(f.is_required),
        numeric_tolerance:
          f.numeric_tolerance !== null && f.numeric_tolerance !== undefined ? String(f.numeric_tolerance) : "",
        date_formats_text: Array.isArray(f.date_formats) ? f.date_formats.join(", ") : "",
        suggested: false,
      }));
      if (fields.length === 0) fields = [makeEmptyField()];
      renderForm(m.name);
    })
    .catch((err) => {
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
          onRetry: () => window.location.reload(),
        })
      );
    });

  return () => {
    clearDirty();
    controller.abort();
  };
}
