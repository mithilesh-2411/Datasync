/* Pure UI permission predicates (API remains authoritative). */

export function isSuperAdmin(user) {
  return Boolean(user && user.system_role === "super_admin");
}

export function canCreateOrganization(user, memberships = []) {
  if (isSuperAdmin(user)) return true;
  return memberships.some((m) => m.role === "administrator");
}

export function canManageOrganization(user, memberships = [], orgId = null) {
  if (isSuperAdmin(user)) return true;
  if (!orgId) return false;
  return memberships.some((m) => m.organization_id === orgId && m.role === "administrator");
}

export function canViewAuditLogs(user, activeRole) {
  return isSuperAdmin(user) || activeRole === "administrator";
}

export function canManageUsers(user) {
  return isSuperAdmin(user);
}

export function canUploadDatasets(activeRole) {
  return ["super_admin", "administrator", "analyst"].includes(activeRole);
}

export function canManageMappings(activeRole) {
  return ["super_admin", "administrator", "analyst"].includes(activeRole);
}

export function canRunReconciliation(activeRole) {
  return ["super_admin", "administrator", "analyst"].includes(activeRole);
}

export function canManageExceptions(activeRole) {
  return ["super_admin", "administrator", "analyst"].includes(activeRole);
}

export function canGenerateReports(activeRole) {
  return ["super_admin", "administrator", "analyst"].includes(activeRole);
}
