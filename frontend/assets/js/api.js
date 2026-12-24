/* Single HTTP client boundary for /api/v1.
 * Enforces same-origin cookies, X-CSRF-Token on unsafe methods, X-Organization-Id
 * for org-scoped calls, cache: 'no-store', normalized ApiError, and 401 handling.
 */

import { getState } from "./state.js";

const API_BASE = "/api/v1";
const CSRF_COOKIE_NAME = "datasync_csrf";
const SAFE_METHODS = new Set(["GET", "HEAD", "OPTIONS"]);

let unauthorizedHandler = null;

export class ApiError extends Error {
  constructor({ status, code, message, details = [], requestId = "", retryAfter = null }) {
    super(message || "Request failed.");
    this.name = "ApiError";
    this.status = status;
    this.code = code || "internal_error";
    this.details = Array.isArray(details) ? details : [];
    this.requestId = requestId || "";
    this.retryAfter = retryAfter;
  }
}

export function setUnauthorizedHandler(fn) {
  unauthorizedHandler = typeof fn === "function" ? fn : null;
}

function readCsrfCookie() {
  const cookies = document.cookie ? document.cookie.split(";") : [];
  for (const raw of cookies) {
    const idx = raw.indexOf("=");
    if (idx === -1) continue;
    const key = raw.slice(0, idx).trim();
    if (key === CSRF_COOKIE_NAME) {
      return decodeURIComponent(raw.slice(idx + 1).trim());
    }
  }
  return "";
}

function parseRetryAfter(headerValue) {
  if (!headerValue) return 60;
  const seconds = Number(headerValue);
  if (Number.isFinite(seconds) && seconds > 0) {
    return Math.ceil(seconds);
  }
  return 60;
}

function buildUrl(path, query) {
  const url = `${API_BASE}${path}`;
  if (!query || typeof query !== "object") return url;
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value === undefined || value === null || value === "") continue;
    params.append(key, String(value));
  }
  const qs = params.toString();
  return qs ? `${url}?${qs}` : url;
}

function fallbackMessageForStatus(status) {
  if (status === 413) return "The uploaded payload exceeds the allowed size limit.";
  if (status === 429) return "Too many requests. Please wait before trying again.";
  if (status >= 500) return "The server encountered an unexpected error. Please try again.";
  return "The request could not be completed.";
}

export async function apiRequest(
  method,
  path,
  { body = undefined, query = null, org = false, signal = undefined, skipUnauthorized = false } = {}
) {
  const upperMethod = method.toUpperCase();
  const headers = {
    Accept: "application/json",
  };

  if (org) {
    const { activeOrganizationId } = getState();
    if (!activeOrganizationId) {
      throw new ApiError({
        status: 400,
        code: "organization_required",
        message: "Select an organization workspace before performing this action.",
      });
    }
    headers["X-Organization-Id"] = String(activeOrganizationId);
  }

  if (!SAFE_METHODS.has(upperMethod)) {
    const csrfToken = readCsrfCookie();
    if (csrfToken) {
      headers["X-CSRF-Token"] = csrfToken;
    }
  }

  let fetchBody = undefined;
  if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    fetchBody = JSON.stringify(body);
  }

  let response;
  try {
    response = await fetch(buildUrl(path, query), {
      method: upperMethod,
      headers,
      body: fetchBody,
      credentials: "same-origin",
      cache: "no-store",
      signal,
    });
  } catch (err) {
    if (err && err.name === "AbortError") throw err;
    throw new ApiError({
      status: 0,
      code: "network_error",
      message: "Unable to reach the server. Check your connection and try again.",
    });
  }

  const requestId = response.headers.get("X-Request-ID") || "";

  if (response.status === 204) {
    return null;
  }

  const contentType = response.headers.get("content-type") || "";
  let data = null;
  if (contentType.includes("application/json")) {
    try {
      data = await response.json();
    } catch (_err) {
      data = null;
    }
  }

  if (!response.ok) {
    const errPayload = data && data.error ? data.error : null;
    const apiErr = new ApiError({
      status: response.status,
      code: errPayload && errPayload.code ? errPayload.code : "request_failed",
      message:
        errPayload && errPayload.message
          ? errPayload.message
          : fallbackMessageForStatus(response.status),
      details: errPayload && Array.isArray(errPayload.details) ? errPayload.details : [],
      requestId: (errPayload && errPayload.request_id) || requestId,
      retryAfter:
        response.status === 429 ? parseRetryAfter(response.headers.get("Retry-After")) : null,
    });

    if (response.status === 401 && !skipUnauthorized && unauthorizedHandler) {
      unauthorizedHandler(apiErr);
    }
    throw apiErr;
  }

  return data;
}

export function uploadFile(path, formData, { org = true, onProgress = null, signal = undefined } = {}) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", `${API_BASE}${path}`, true);
    xhr.withCredentials = true;
    xhr.setRequestHeader("Accept", "application/json");

    if (org) {
      const { activeOrganizationId } = getState();
      if (!activeOrganizationId) {
        reject(
          new ApiError({
            status: 400,
            code: "organization_required",
            message: "Select an organization workspace before uploading a dataset.",
          })
        );
        return;
      }
      xhr.setRequestHeader("X-Organization-Id", String(activeOrganizationId));
    }

    const csrfToken = readCsrfCookie();
    if (csrfToken) {
      xhr.setRequestHeader("X-CSRF-Token", csrfToken);
    }

    if (xhr.upload && typeof onProgress === "function") {
      xhr.upload.addEventListener("progress", (event) => {
        if (event.lengthComputable) {
          const pct = Math.min(100, Math.round((event.loaded / event.total) * 100));
          onProgress(pct, event.loaded, event.total);
        }
      });
    }

    const onAbort = () => xhr.abort();
    if (signal) {
      if (signal.aborted) {
        reject(new DOMException("Aborted", "AbortError"));
        return;
      }
      signal.addEventListener("abort", onAbort, { once: true });
    }

    const cleanup = () => {
      if (signal) signal.removeEventListener("abort", onAbort);
    };

    xhr.addEventListener("abort", () => {
      cleanup();
      reject(new DOMException("Aborted", "AbortError"));
    });

    xhr.addEventListener("error", () => {
      cleanup();
      reject(
        new ApiError({
          status: 0,
          code: "network_error",
          message: "Unable to reach the server. Check your connection and try again.",
        })
      );
    });

    xhr.addEventListener("load", () => {
      cleanup();
      const requestId = xhr.getResponseHeader("X-Request-ID") || "";
      let data = null;
      const contentType = xhr.getResponseHeader("content-type") || "";
      if (contentType.includes("application/json") && xhr.responseText) {
        try {
          data = JSON.parse(xhr.responseText);
        } catch (_err) {
          data = null;
        }
      }

      if (xhr.status >= 200 && xhr.status < 300) {
        resolve(data);
        return;
      }

      const errPayload = data && data.error ? data.error : null;
      const apiErr = new ApiError({
        status: xhr.status,
        code: errPayload && errPayload.code ? errPayload.code : "request_failed",
        message:
          errPayload && errPayload.message
            ? errPayload.message
            : fallbackMessageForStatus(xhr.status),
        details: errPayload && Array.isArray(errPayload.details) ? errPayload.details : [],
        requestId: (errPayload && errPayload.request_id) || requestId,
        retryAfter:
          xhr.status === 429 ? parseRetryAfter(xhr.getResponseHeader("Retry-After")) : null,
      });

      if (xhr.status === 401 && unauthorizedHandler) {
        unauthorizedHandler(apiErr);
      }
      reject(apiErr);
    });

    xhr.send(formData);
  });
}
