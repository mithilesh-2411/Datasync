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
