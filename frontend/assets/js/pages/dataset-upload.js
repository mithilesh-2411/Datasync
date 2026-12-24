/* P06 — Dataset upload page with XHR progress (#/datasets/upload). */

import { uploadFile } from "../api.js";
import { createErrorState } from "../components/data-state.js";
import {
  applyServerErrors,
  clearFieldError,
  createAlertBox,
  showFieldError,
  startRetryCountdown,
} from "../components/form.js";
import { showToast } from "../components/toast.js";
import { formatBytes } from "../format.js";
import { canUploadDatasets } from "../permissions.js";
import { getState } from "../state.js";
import { clear, el, icon } from "../ui.js";

function stemOf(filename) {
  const idx = filename.lastIndexOf(".");
  return idx > 0 ? filename.slice(0, idx) : filename;
}

export function mountDatasetUpload({ root, setDirty }) {
  clear(root);
  if (!canUploadDatasets(getState().activeRole)) {
    root.appendChild(
      el("section", { className: "ds-panel" }, [
        createErrorState({
          title: "Access forbidden",
          message: "Viewers have read-only access and cannot upload datasets.",
        }),
      ])
    );
    return () => {};
  }

  let selectedFile = null;
  let activeController = null;
  let stopCountdown = null;

  const alertBox = createAlertBox();
  const fileError = el("div", { id: "upload-file-error", className: "ds-field-error mt-2", role: "alert" });
  fileError.hidden = true;

  const fileInput = el("input", {
    id: "upload-file-input",
    type: "file",
    className: "sr-only",
    accept: ".csv,.xlsx",
  });

  const filePreview = el("div", { className: "mt-3" });
  const dropzone = el("label", { for: "upload-file-input", className: "ds-dropzone" }, [
    icon("cloud-arrow-up", "fs-2"),
    el("div", { className: "fw-semibold" }, "Choose CSV or XLSX file"),
    el("div", { className: "ds-meta" }, "or drag and drop a file here"),
    fileInput,
  ]);

  const nameInput = el("input", {
    id: "upload-name",
    type: "text",
    className: "form-control",
    maxlength: 150,
    placeholder: "Optional display name",
  });
  const nameError = el("div", { id: "upload-name-error", className: "ds-field-error", role: "alert" });
  nameError.hidden = true;

  const descInput = el("textarea", {
    id: "upload-desc",
    className: "form-control",
    rows: 3,
    maxlength: 500,
  });
  const descError = el("div", { id: "upload-desc-error", className: "ds-field-error", role: "alert" });
  descError.hidden = true;
  const counter = el("div", { className: "ds-meta text-end mt-1" }, "0 / 500");
  descInput.addEventListener("input", () => {
    counter.textContent = `${descInput.value.length} / 500`;
  });

  const progressWrap = el("div", { className: "mb-3", hidden: true });
  const progressBar = el("div", {
    className: "progress-bar",
    role: "progressbar",
    "aria-valuemin": "0",
    "aria-valuemax": "100",
    "aria-valuenow": "0",
  });
  const progressText = el("div", { className: "ds-meta mt-1", "aria-live": "polite" });
  progressWrap.appendChild(el("div", { className: "progress" }, [progressBar]));
  progressWrap.appendChild(progressText);

  const submitBtn = el("button", { type: "submit", className: "btn ds-btn-primary" }, "Upload and validate");

  const renderFileCard = () => {
    clear(filePreview);
    if (!selectedFile) {
      nameInput.placeholder = "Optional display name";
      return;
    }
    nameInput.placeholder = stemOf(selectedFile.name);
    filePreview.appendChild(
      el("div", { className: "ds-file-card" }, [
        el("div", { className: "d-flex align-items-center gap-2 min-w-0" }, [
          icon("file-earmark-spreadsheet", "fs-4"),
          el("div", { className: "min-w-0" }, [
            el("div", { className: "fw-semibold text-truncate" }, selectedFile.name),
            el("div", { className: "ds-meta ds-mono" }, formatBytes(selectedFile.size)),
          ]),
        ]),
        el(
          "button",
          {
            type: "button",
            className: "btn ds-btn-secondary btn-sm",
            on: {
              click: () => {
                selectedFile = null;
                fileInput.value = "";
                clearFieldError(fileInput, fileError);
                renderFileCard();
              },
            },
          },
          "Remove"
        ),
      ])
    );
  };

  const acceptFile = (file) => {
    clearFieldError(fileInput, fileError);
    alertBox.hide();
    if (!file) return;
    const lower = file.name.toLowerCase();
    if (!lower.endsWith(".csv") && !lower.endsWith(".xlsx")) {
      showFieldError(fileInput, fileError, "Only .csv and .xlsx files are accepted.");
      selectedFile = null;
      renderFileCard();
      return;
    }
    if (file.size === 0) {
      showFieldError(fileInput, fileError, "The selected file is empty (0 bytes).");
      selectedFile = null;
      renderFileCard();
      return;
    }
    selectedFile = file;
    renderFileCard();
  };

  fileInput.addEventListener("change", () => acceptFile(fileInput.files && fileInput.files[0]));
  dropzone.addEventListener("dragover", (e) => {
    e.preventDefault();
    dropzone.classList.add("is-dragover");
  });
  dropzone.addEventListener("dragleave", () => dropzone.classList.remove("is-dragover"));
  dropzone.addEventListener("drop", (e) => {
    e.preventDefault();
    dropzone.classList.remove("is-dragover");
    const file = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
    acceptFile(file);
  });

  const form = el(
    "form",
    {
      novalidate: true,
      on: {
        submit: async (event) => {
          event.preventDefault();
          if (activeController) return;
          if (stopCountdown) {
            stopCountdown();
            stopCountdown = null;
          }
          alertBox.hide();
          clearFieldError(fileInput, fileError);
          clearFieldError(nameInput, nameError);
          clearFieldError(descInput, descError);

          if (!selectedFile) {
            showFieldError(fileInput, fileError, "Select a .csv or .xlsx file to upload.");
            dropzone.focus();
            return;
          }
          const trimmedName = nameInput.value.trim();
          if (trimmedName && trimmedName.length < 2) {
            showFieldError(nameInput, nameError, "Dataset name must be at least 2 characters.");
            nameInput.focus();
            return;
          }

          const formData = new FormData();
          formData.append("file", selectedFile);
          if (trimmedName) formData.append("name", trimmedName);
          if (descInput.value.trim()) formData.append("description", descInput.value.trim());

          activeController = new AbortController();
          if (typeof setDirty === "function") setDirty(true);
          submitBtn.disabled = true;
          submitBtn.textContent = "Uploading and validating…";
          progressWrap.hidden = false;
          progressBar.className = "progress-bar";
          progressBar.style.width = "0%";
          progressBar.setAttribute("aria-valuenow", "0");
          progressText.textContent = "Uploading… Keep this page open until validation finishes.";

          try {
            const detail = await uploadFile("/datasets/upload", formData, {
              org: true,
              signal: activeController.signal,
              onProgress: (pct) => {
                progressBar.style.width = `${pct}%`;
                progressBar.setAttribute("aria-valuenow", String(pct));
                if (pct >= 100) {
                  progressBar.classList.add("progress-bar-striped", "progress-bar-animated");
                  progressText.textContent = "Validating file…";
                } else {
                  progressText.textContent = `Uploading… ${pct}%`;
                }
              },
            });
            if (typeof setDirty === "function") setDirty(false);
            showToast("Dataset uploaded.", { variant: "success" });
            window.location.hash = `#/datasets/${detail.id}`;
          } catch (err) {
            if (err && err.name === "AbortError") return;
            progressWrap.hidden = true;
            if (typeof setDirty === "function") setDirty(false);
            if (err.status === 429) {
              stopCountdown = startRetryCountdown(submitBtn, err.retryAfter || 60, {
                alertBox,
                idleLabel: "Upload and validate",
              });
              return;
            }
            if (err.code === "dataset_validation_failed") {
              const items = Array.isArray(err.details) ? err.details : [];
              alertBox.show("The file could not be accepted.", {
                variant: "danger",
                requestId: err.requestId,
                extra: items.length
                  ? el("ul", { className: "mb-0 mt-1" }, items.map((d) => el("li", {}, d.message)))
                  : null,
              });
            } else {
              applyServerErrors(
                err,
                {
                  name: { input: nameInput, errorEl: nameError },
                  description: { input: descInput, errorEl: descError },
                },
                alertBox
              );
            }
            submitBtn.disabled = false;
            submitBtn.textContent = "Upload and validate";
          } finally {
            activeController = null;
          }
        },
      },
    },
    [
      alertBox.element,
      el("div", { className: "mb-3" }, [dropzone, filePreview, fileError]),
      el("div", { className: "mb-3" }, [
        el("label", { for: "upload-name", className: "form-label" }, "Dataset name (optional)"),
        nameInput,
        el("div", { className: "ds-meta mt-1" }, "Leave blank to use the filename."),
        nameError,
      ]),
      el("div", { className: "mb-3" }, [
        el("label", { for: "upload-desc", className: "form-label" }, "Description (optional)"),
        descInput,
        counter,
        descError,
      ]),
      progressWrap,
      el(
        "p",
        { className: "ds-meta mb-3" },
        "Accepted: .csv (UTF-8, comma-delimited) and .xlsx (non-macro; first worksheet only). Default limits: 25 MB, 100,000 rows, 100 columns, 32,767 characters per cell."
      ),
      el("div", { className: "d-flex align-items-center justify-content-end gap-2" }, [
        el("a", { href: "#/datasets", className: "btn ds-btn-secondary" }, "Cancel"),
        submitBtn,
      ]),
    ]
  );

  const header = el("header", { className: "ds-page-header" }, [
    el("div", { className: "ds-breadcrumb" }, [
      el("a", { href: "#/datasets" }, "Datasets"),
      "/",
      el("span", {}, "Upload dataset"),
    ]),
    el("h1", { id: "page-heading", tabindex: "-1" }, "Upload a dataset"),
    el(
      "p",
      { className: "ds-page-subtitle mb-0" },
      "Both files in a reconciliation are kept exactly as uploaded. Nothing here changes the source file."
    ),
  ]);

  const panel = el("section", { className: "ds-panel" }, [
    el("div", { className: "ds-panel-body" }, [form]),
  ]);

  const wrapper = el("div", { className: "mx-auto", style: undefined }, [header, panel]);
  root.appendChild(wrapper);

  return () => {
    if (stopCountdown) stopCountdown();
    if (activeController) activeController.abort();
    if (typeof setDirty === "function") setDirty(false);
  };
}
