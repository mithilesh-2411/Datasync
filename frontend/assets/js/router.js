/* Hash router with route params, guards, dirty-leave confirmation, and focus handling. */

import { confirmDialog } from "./components/confirm-dialog.js";
import { mountAuditLogs } from "./pages/audit-logs.js";
import { mountDashboard } from "./pages/dashboard.js";
import { mountDatasetDetail } from "./pages/dataset-detail.js";
import { mountDatasetUpload } from "./pages/dataset-upload.js";
import { mountDatasets } from "./pages/datasets.js";
import { mountExceptionDetail } from "./pages/exception-detail.js";
import { mountExceptions } from "./pages/exceptions.js";
import { mountMappingDetail } from "./pages/mapping-detail.js";
import { mountMappingEdit } from "./pages/mapping-edit.js";
import { mountMappings } from "./pages/mappings.js";
import { mountOrganizationDetail } from "./pages/organization-detail.js";
import { mountOrganizations } from "./pages/organizations.js";
import { mountReconciliationDetail } from "./pages/reconciliation-detail.js";
import { mountReconciliationList } from "./pages/reconciliation-list.js";
import { mountReconciliationNew } from "./pages/reconciliation-new.js";
import { mountReports } from "./pages/reports.js";
import { mountSettings } from "./pages/settings.js";
import { mountUsers } from "./pages/users.js";
import { clear, el } from "./ui.js";

const ROUTES = [
  { pattern: /^\/dashboard$/, title: "Dashboard", mount: mountDashboard },
  { pattern: /^\/settings$/, title: "Account settings", mount: mountSettings },
  { pattern: /^\/datasets$/, title: "Datasets", mount: mountDatasets },
  { pattern: /^\/datasets\/upload$/, title: "Upload dataset", mount: mountDatasetUpload },
  {
    pattern: /^\/datasets\/(\d+)$/,
    title: "Dataset details",
    mount: mountDatasetDetail,
    paramNames: ["datasetId"],
  },
  { pattern: /^\/mappings$/, title: "Column mappings", mount: mountMappings },
  { pattern: /^\/mappings\/new$/, title: "New mapping", mount: mountMappingEdit },
  {
    pattern: /^\/mappings\/(\d+)\/edit$/,
    title: "Edit mapping",
    mount: mountMappingEdit,
    paramNames: ["mappingId"],
  },
  {
    pattern: /^\/mappings\/(\d+)$/,
    title: "Mapping details",
    mount: mountMappingDetail,
    paramNames: ["mappingId"],
  },
  { pattern: /^\/reconciliation$/, title: "Reconciliation results", mount: mountReconciliationList },
  { pattern: /^\/reconciliation\/new$/, title: "New reconciliation", mount: mountReconciliationNew },
  {
    pattern: /^\/reconciliation\/(\d+)$/,
    title: "Reconciliation details",
    mount: mountReconciliationDetail,
    paramNames: ["jobId"],
  },
  { pattern: /^\/exceptions$/, title: "Exceptions", mount: mountExceptions },
  {
    pattern: /^\/exceptions\/(\d+)$/,
    title: "Exception case",
    mount: mountExceptionDetail,
    paramNames: ["exceptionId"],
  },
  { pattern: /^\/reports$/, title: "Reports", mount: mountReports },
  { pattern: /^\/audit-logs$/, title: "Audit logs", mount: mountAuditLogs },
  { pattern: /^\/organizations$/, title: "Organizations", mount: mountOrganizations },
  {
    pattern: /^\/organizations\/(\d+)$/,
    title: "Organization details",
    mount: mountOrganizationDetail,
    paramNames: ["orgId"],
  },
  { pattern: /^\/users$/, title: "User management", mount: mountUsers },
];

export function createRouter({ contentRoot, onRouteChange, onLogout, refreshSession }) {
  let activeCleanup = null;
  let isDirty = false;
  let currentPath = "/dashboard";

  const setDirty = (flag) => {
    isDirty = Boolean(flag);
  };

  const renderNotFound = () => {
    clear(contentRoot);
    contentRoot.appendChild(
      el("section", { className: "ds-panel" }, [
        el("div", { className: "ds-state-block" }, [
          el("h1", { id: "page-heading", tabindex: "-1" }, "Page not found"),
          el("p", { className: "ds-meta mt-2" }, "The requested view is not available."),
          el("a", { href: "#/dashboard", className: "btn ds-btn-primary btn-sm mt-2" }, "Go to Dashboard"),
        ]),
      ])
    );
    document.title = "Not found — DataSync Enterprise";
  };

  const matchRoute = (path) => {
    for (const route of ROUTES) {
      const match = route.pattern.exec(path);
      if (match) {
        const params = {};
        if (route.paramNames) {
          route.paramNames.forEach((name, idx) => {
            params[name] = match[idx + 1];
          });
        }
        return { route, params };
      }
    }
    return null;
  };

  const navigateTo = async (force = false) => {
    const rawHash = window.location.hash || "#/dashboard";
    const path = rawHash.startsWith("#") ? rawHash.slice(1).split("?")[0] : "/dashboard";
    const normalized = path || "/dashboard";

    if (!force && isDirty && normalized !== currentPath) {
      const ok = await confirmDialog({
        title: "Discard unsaved changes?",
        message: "You have unsaved changes. Leaving this page will discard them.",
        confirmLabel: "Discard changes",
        danger: true,
      });
      if (!ok) {
        window.history.replaceState(null, "", `#${currentPath}`);
        return;
      }
      isDirty = false;
    }

    if (typeof activeCleanup === "function") {
      activeCleanup();
      activeCleanup = null;
    }

    if (normalized === "/") {
      window.location.hash = "#/dashboard";
      return;
    }

    const found = matchRoute(normalized);
    currentPath = normalized;
    if (!found) {
      renderNotFound();
      if (typeof onRouteChange === "function") onRouteChange(normalized);
      return;
    }

    document.title = `${found.route.title} — DataSync Enterprise`;
    activeCleanup =
      found.route.mount({
        root: contentRoot,
        params: found.params,
        setDirty,
        onLogout,
        refreshSession,
      }) || null;
    if (typeof onRouteChange === "function") onRouteChange(normalized);

    const heading = document.getElementById("page-heading");
    if (heading && typeof heading.focus === "function") {
      heading.focus();
    }
  };

  const onHashChange = () => navigateTo(false);
  window.addEventListener("hashchange", onHashChange);

  const onBeforeUnload = (event) => {
    if (isDirty) {
      event.preventDefault();
      event.returnValue = "";
    }
  };
  window.addEventListener("beforeunload", onBeforeUnload);

  return {
    start: () => navigateTo(true),
    reload: () => navigateTo(true),
    destroy: () => {
      window.removeEventListener("hashchange", onHashChange);
      window.removeEventListener("beforeunload", onBeforeUnload);
      if (typeof activeCleanup === "function") activeCleanup();
    },
  };
}
