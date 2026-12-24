/* Safe DOM builders and UI helpers (zero innerHTML / no HTML string sinks). */

const SAFE_ATTR_RE = /^(id|class|type|name|value|placeholder|for|role|title|href|src|alt|width|height|maxlength|minlength|autocomplete|tabindex|disabled|checked|required|readonly|selected|list|inputmode|open|colspan|scope|target|rel|min|max|step|rows|aria-[a-z-]+|data-[a-z-]+)$/;

export function el(tag, attrs = {}, children = []) {
  const node = document.createElement(tag);
  if (attrs && typeof attrs === "object") {
    for (const [key, val] of Object.entries(attrs)) {
      if (val === undefined || val === null || val === false) continue;
      if (key === "className") {
        node.className = String(val);
        continue;
      }
      if (key === "on" && typeof val === "object") {
        for (const [eventName, handler] of Object.entries(val)) {
          if (typeof handler === "function") {
            node.addEventListener(eventName, handler);
          }
        }
        continue;
      }
      if (!SAFE_ATTR_RE.test(key)) continue;
      if ((key === "href" || key === "src") && /^\s*javascript:/i.test(String(val))) {
        continue;
      }
      if (val === true) {
        node.setAttribute(key, "");
      } else {
        node.setAttribute(key, String(val));
      }
    }
  }

  const list = Array.isArray(children) ? children : [children];
  for (const child of list) {
    if (child === undefined || child === null || child === false) continue;
    if (child instanceof Node) {
      node.appendChild(child);
    } else {
      node.appendChild(document.createTextNode(String(child)));
    }
  }
  return node;
}

export function clear(node) {
  if (!node) return;
  while (node.firstChild) {
    node.removeChild(node.firstChild);
  }
}

export function icon(name, extraClass = "") {
  return el("i", {
    className: extraClass ? `bi bi-${name} ${extraClass}` : `bi bi-${name}`,
    "aria-hidden": "true",
  });
}

export function setBusy(button, busy, busyLabel, idleLabel) {
  if (!button) return;
  if (busy) {
    if (!button.dataset.idleLabel) {
      button.dataset.idleLabel = idleLabel || button.textContent || "";
    }
    button.disabled = true;
    clear(button);
    button.appendChild(
      el("span", {
        className: "spinner-border spinner-border-sm me-2",
        role: "status",
        "aria-hidden": "true",
      })
    );
    button.appendChild(document.createTextNode(busyLabel));
  } else {
    button.disabled = false;
    const label = idleLabel || button.dataset.idleLabel || button.textContent || "";
    clear(button);
    button.appendChild(document.createTextNode(label));
  }
}

export function initialsForName(fullName) {
  const parts = String(fullName || "")
    .trim()
    .split(/\s+/)
    .filter(Boolean);
  if (parts.length === 0) return "?";
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
}
