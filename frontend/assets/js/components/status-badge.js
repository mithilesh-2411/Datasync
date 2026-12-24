/* Status badge component pairing icon + label + tinted tone. */

import { el, icon } from "../ui.js";

export function createBadge({ label, tone = "neutral", iconName = null }) {
  const children = [];
  if (iconName) {
    children.push(icon(iconName));
  }
  children.push(label);
  return el("span", { className: `ds-badge ds-badge-${tone}` }, children);
}
