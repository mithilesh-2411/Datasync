/* Accessible pagination control (hidden when total === 0). */

import { el } from "../ui.js";

export function createPagination({ page, pageSize, total, pages, onPageChange }) {
  if (!total || total <= 0) {
    return el("div", { hidden: true });
  }
  const start = (page - 1) * pageSize + 1;
  const end = Math.min(total, page * pageSize);

  const prevBtn = el(
    "button",
    {
      type: "button",
      className: "btn ds-btn-secondary btn-sm",
      disabled: page <= 1,
      on: { click: () => onPageChange(page - 1) },
    },
    "Previous"
  );

  const nextBtn = el(
    "button",
    {
      type: "button",
      className: "btn ds-btn-secondary btn-sm",
      disabled: page >= pages,
      on: { click: () => onPageChange(page + 1) },
    },
    "Next"
  );

  const pageButtons = [];
  const startPage = Math.max(1, page - 2);
  const endPage = Math.min(pages, startPage + 4);
  for (let p = startPage; p <= endPage; p += 1) {
    const isCurrent = p === page;
    pageButtons.push(
      el(
        "button",
        {
          type: "button",
          className: isCurrent ? "btn ds-btn-primary btn-sm" : "btn ds-btn-secondary btn-sm",
          "aria-current": isCurrent ? "page" : undefined,
          on: { click: () => { if (!isCurrent) onPageChange(p); } },
        },
        String(p)
      )
    );
  }

  return el("nav", { className: "ds-pagination-bar", "aria-label": "Pagination" }, [
    el("span", { className: "ds-tabular" }, `Showing ${start}–${end} of ${total}`),
    el("div", { className: "d-flex align-items-center gap-1" }, [prevBtn, ...pageButtons, nextBtn]),
  ]);
}
