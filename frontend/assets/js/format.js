/* Display formatters and enum label/tone/icon mappings. */

const ROLE_META = {
  super_admin: { label: "Super Admin", tone: "info", icon: "shield-lock" },
  user: { label: "User", tone: "neutral", icon: "person" },
  administrator: { label: "Administrator", tone: "success", icon: "key" },
  analyst: { label: "Analyst", tone: "info", icon: "graph-up" },
  viewer: { label: "Viewer", tone: "neutral", icon: "eye" },
};

export function roleMeta(role) {
  return ROLE_META[role] || { label: String(role || "Unknown"), tone: "neutral", icon: "person" };
}

export function formatDateTime(isoString) {
  if (!isoString) return "—";
  const parsed = new Date(isoString);
  if (Number.isNaN(parsed.getTime())) return String(isoString);
  try {
    return parsed.toLocaleString(undefined, {
      year: "numeric",
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch (_err) {
    return parsed.toISOString();
  }
}

export function formatDateOnly(isoString) {
  if (!isoString) return "—";
  const parsed = new Date(isoString);
  if (Number.isNaN(parsed.getTime())) return String(isoString);
  try {
    return parsed.toLocaleDateString(undefined, {
      year: "numeric",
      month: "short",
      day: "numeric",
    });
  } catch (_err) {
    return parsed.toISOString().slice(0, 10);
  }
}

export function isSafeInternalReturnTo(raw) {
  if (!raw || typeof raw !== "string") return false;
  return /^#\/[a-zA-Z0-9\-/_?=&%]*$/.test(raw);
}

export function formatBytes(bytes) {
  const num = Number(bytes);
  if (!Number.isFinite(num) || num < 0) return "—";
  if (num < 1024) return `${num} B`;
  const units = ["KB", "MB", "GB"];
  let value = num / 1024;
  let unitIdx = 0;
  while (value >= 1024 && unitIdx < units.length - 1) {
    value /= 1024;
    unitIdx += 1;
  }
  return `${value.toFixed(value >= 10 ? 1 : 2)} ${units[unitIdx]}`;
}

const SCENARIO_META = {
  employee: {
    label: "Employee (HR vs Payroll)",
    description: "Compare employee rosters, departments, and salary amounts across HR and Payroll exports.",
  },
  financial: {
    label: "Financial",
    description: "Compare ledger entries, invoices, settlement totals, and payment balances across systems.",
  },
  inventory: {
    label: "Inventory",
    description: "Compare SKU quantities, unit costs, and stock counts between warehouse and accounting.",
  },
  customer: {
    label: "Customer (CRM vs Billing)",
    description: "Match customer accounts, plans, and billed amounts between CRM and billing exports.",
  },
  custom: {
    label: "Custom",
    description: "Define any custom column pairs and comparison rules for your two exports.",
  },
};

export const SCENARIO_OPTIONS = Object.entries(SCENARIO_META).map(([value, meta]) => ({
  value,
  label: meta.label,
  description: meta.description,
}));

export function scenarioMeta(scenario) {
  return SCENARIO_META[scenario] || { label: String(scenario || "Custom"), description: "" };
}

const JOB_STATUS_META = {
  queued: { label: "Queued", tone: "neutral", icon: "clock" },
  running: { label: "Running", tone: "info", icon: "arrow-repeat" },
  completed: { label: "Completed", tone: "success", icon: "check-circle" },
  failed: { label: "Failed", tone: "danger", icon: "x-circle" },
};

export function jobStatusMeta(status) {
  return JOB_STATUS_META[status] || { label: String(status || "Unknown"), tone: "neutral", icon: "question-circle" };
}

const CLASSIFICATION_META = {
  matched: { label: "Matched", tone: "success", icon: "check-circle" },
  mismatched: { label: "Mismatched", tone: "warning", icon: "exclamation-triangle" },
  missing_in_a: { label: "Missing in A", tone: "danger", icon: "dash-circle" },
  missing_in_b: { label: "Missing in B", tone: "danger", icon: "dash-circle" },
  duplicate: { label: "Duplicate", tone: "duplicate", icon: "files" },
  invalid: { label: "Invalid", tone: "danger", icon: "exclamation-octagon" },
  unprocessed: { label: "Unprocessed", tone: "neutral", icon: "slash-circle" },
};

export function classificationMeta(classification) {
  return (
    CLASSIFICATION_META[classification] || {
      label: String(classification || "Unknown"),
      tone: "neutral",
      icon: "question-circle",
    }
  );
}

const EXCEPTION_STATUS_META = {
  open: { label: "Open", tone: "danger", icon: "exclamation-circle" },
  in_progress: { label: "In progress", tone: "info", icon: "hourglass-split" },
  resolved: { label: "Resolved", tone: "success", icon: "check-circle" },
  reopened: { label: "Reopened", tone: "warning", icon: "arrow-counterclockwise" },
  closed: { label: "Closed", tone: "neutral", icon: "archive" },
};

export function exceptionStatusMeta(status) {
  return (
    EXCEPTION_STATUS_META[status] || {
      label: String(status || "Open"),
      tone: "neutral",
      icon: "circle",
    }
  );
}

const DETAIL_TYPE_META = {
  value_mismatch: "Value mismatch",
  invalid_value: "Invalid value",
  duplicate_key: "Duplicate key",
  record_error: "Record error",
  unprocessed: "Unprocessed",
};

export function detailTypeLabel(detailType) {
  return DETAIL_TYPE_META[detailType] || String(detailType || "Difference");
}

export function formatDurationMs(ms) {
  if (ms === null || ms === undefined || !Number.isFinite(Number(ms))) return "—";
  const value = Math.max(0, Number(ms));
  if (value < 1000) return `${Math.round(value)} ms`;
  const totalSeconds = value / 1000;
  if (totalSeconds < 60) return `${totalSeconds.toFixed(1)} s`;
  const minutes = Math.floor(totalSeconds / 60);
  const seconds = Math.round(totalSeconds - minutes * 60);
  return `${minutes} m ${String(seconds).padStart(2, "0")} s`;
}

export function formatPercent(rate) {
  if (rate === null || rate === undefined || !Number.isFinite(Number(rate))) return "—";
  return `${Number(rate).toFixed(2)}%`;
}

export function formatUtcTitle(isoString) {
  if (!isoString) return "";
  const parsed = new Date(isoString);
  if (Number.isNaN(parsed.getTime())) return String(isoString);
  return parsed.toISOString();
}

const EXCEPTION_CATEGORY_META = {
  field_mismatch: { label: "Field mismatch", icon: "exclamation-triangle", tone: "warning" },
  missing_in_a: { label: "Missing in A", icon: "dash-circle", tone: "danger" },
  missing_in_b: { label: "Missing in B", icon: "dash-circle", tone: "danger" },
  duplicate_key: { label: "Duplicate key", icon: "files", tone: "duplicate" },
  invalid_data: { label: "Invalid data", icon: "exclamation-octagon", tone: "danger" },
  unprocessed: { label: "Unprocessed", icon: "slash-circle", tone: "neutral" },
};

export const EXCEPTION_CATEGORY_OPTIONS = Object.entries(EXCEPTION_CATEGORY_META).map(([value, meta]) => ({
  value,
  label: meta.label,
}));

export const EXCEPTION_STATUS_OPTIONS = Object.entries(EXCEPTION_STATUS_META).map(([value, meta]) => ({
  value,
  label: meta.label,
}));

export function exceptionCategoryMeta(category) {
  return (
    EXCEPTION_CATEGORY_META[category] || {
      label: String(category || "Unknown"),
      icon: "question-circle",
      tone: "neutral",
    }
  );
}

export function formatShortDate(dateStr) {
  if (!dateStr) return "";
  const parsed = new Date(`${dateStr}T00:00:00Z`);
  if (Number.isNaN(parsed.getTime())) return String(dateStr);
  try {
    return parsed.toLocaleDateString(undefined, { month: "short", day: "numeric", timeZone: "UTC" });
  } catch (_err) {
    return String(dateStr);
  }
}

export function formatRelativeTime(isoString) {
  if (!isoString) return "—";
  const parsed = new Date(isoString);
  if (Number.isNaN(parsed.getTime())) return String(isoString);
  const diffSec = Math.round((Date.now() - parsed.getTime()) / 1000);
  if (diffSec < 60) return "just now";
  if (diffSec < 3600) return `${Math.floor(diffSec / 60)}m ago`;
  if (diffSec < 86400) return `${Math.floor(diffSec / 3600)}h ago`;
  return `${Math.floor(diffSec / 86400)}d ago`;
}
