/* Authenticated blob downloader for /api/v1/reports/{id}/download. */

import { ApiError } from "../api.js";
import { getState } from "../state.js";

function filenameFromHeader(headerValue, fallback) {
  if (!headerValue) return fallback;
  const m = /filename="([^"]+)"/i.exec(headerValue);
  if (m && m[1]) return m[1];
  const m2 = /filename=([^;]+)/i.exec(headerValue);
  if (m2 && m2[1]) return m2[1].trim();
  return fallback;
}

export async function downloadReportFile(reportId, fallbackFilename = "datasync-report") {
  const { activeOrganizationId } = getState();
  if (!activeOrganizationId) {
    throw new ApiError({
      status: 400,
      code: "organization_required",
      message: "Select an organization workspace before downloading a report.",
    });
  }

  let response;
  try {
    response = await fetch(`/api/v1/reports/${reportId}/download`, {
      method: "GET",
      credentials: "same-origin",
      cache: "no-store",
      headers: {
        "X-Organization-Id": String(activeOrganizationId),
      },
    });
  } catch (_err) {
    throw new ApiError({
      status: 0,
      code: "network_error",
      message: "Unable to reach the server to download the report.",
    });
  }

  const requestId = response.headers.get("X-Request-ID") || "";
  if (!response.ok) {
    let data = null;
    try {
      data = await response.json();
    } catch (_err) {
      data = null;
    }
    const errPayload = data && data.error ? data.error : null;
    throw new ApiError({
      status: response.status,
      code: errPayload && errPayload.code ? errPayload.code : "download_failed",
      message: errPayload && errPayload.message ? errPayload.message : "Could not download report.",
      details: errPayload && Array.isArray(errPayload.details) ? errPayload.details : [],
      requestId: (errPayload && errPayload.request_id) || requestId,
    });
  }

  const blob = await response.blob();
  const filename = filenameFromHeader(response.headers.get("Content-Disposition"), fallbackFilename);
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  anchor.rel = "noopener";
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
  return filename;
}
