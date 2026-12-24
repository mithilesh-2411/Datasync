/* In-memory session and workspace state.
 * Only datasync.active_organization_id (numeric string) is persisted.
 */

const ACTIVE_ORG_KEY = "datasync.active_organization_id";

const listeners = new Set();

const state = {
  ready: false,
  user: null,
  memberships: [],
  activeOrganizationId: null,
  activeRole: null,
};

function notify() {
  for (const listener of listeners) {
    try {
      listener(getState());
    } catch (_err) {
      // Never let a subscriber break state updates.
    }
  }
}

export function subscribe(listener) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function getState() {
  return {
    ready: state.ready,
    user: state.user,
    memberships: [...state.memberships],
    activeOrganizationId: state.activeOrganizationId,
    activeRole: state.activeRole,
  };
}

function readStoredOrgId() {
  try {
    const raw = window.localStorage ? window.localStorage.getItem(ACTIVE_ORG_KEY) : null;
    if (!raw || !/^\d+$/.test(raw)) return null;
    const id = Number(raw);
    return Number.isSafeInteger(id) && id > 0 ? id : null;
  } catch (_err) {
    return null;
  }
}

function persistOrgId(orgId) {
  try {
    if (!window.localStorage) return;
    if (orgId && Number.isSafeInteger(orgId) && orgId > 0) {
      window.localStorage.setItem(ACTIVE_ORG_KEY, String(orgId));
    } else {
      window.localStorage.removeItem(ACTIVE_ORG_KEY);
    }
  } catch (_err) {
    // Ignore storage failures.
  }
}

function resolveActiveOrg(user, memberships, preferredId = null) {
  const candidates = [];
  if (preferredId) candidates.push(preferredId);
  const stored = readStoredOrgId();
  if (stored && stored !== preferredId) candidates.push(stored);

  for (const id of candidates) {
    const match = memberships.find((m) => m.organization_id === id);
    if (match) {
      return {
        orgId: match.organization_id,
        role: user && user.system_role === "super_admin" ? "super_admin" : match.role,
      };
    }
  }

  if (memberships.length > 0) {
    const first = memberships[0];
    return {
      orgId: first.organization_id,
      role: user && user.system_role === "super_admin" ? "super_admin" : first.role,
    };
  }

  return {
    orgId: null,
    role: user && user.system_role === "super_admin" ? "super_admin" : null,
  };
}

export function setAuthContext(authContext, { preferredOrgId = null } = {}) {
  state.user = authContext ? authContext.user : null;
  state.memberships = authContext && Array.isArray(authContext.memberships)
    ? authContext.memberships
    : [];
  const resolved = resolveActiveOrg(state.user, state.memberships, preferredOrgId);
  state.activeOrganizationId = resolved.orgId;
  state.activeRole = resolved.role;
  persistOrgId(resolved.orgId);
  state.ready = true;
  notify();
}

export function setActiveOrganization(orgId) {
  const match = state.memberships.find((m) => m.organization_id === orgId);
  if (!match && !(state.user && state.user.system_role === "super_admin")) {
    return false;
  }
  state.activeOrganizationId = orgId;
  state.activeRole =
    state.user && state.user.system_role === "super_admin"
      ? "super_admin"
      : match
      ? match.role
      : null;
  persistOrgId(orgId);
  notify();
  return true;
}

export function clearSession() {
  state.ready = false;
  state.user = null;
  state.memberships = [];
  state.activeOrganizationId = null;
  state.activeRole = null;
  notify();
}

export function getActiveOrganization() {
  if (!state.activeOrganizationId) return null;
  return state.memberships.find((m) => m.organization_id === state.activeOrganizationId) || null;
}
