"""Static checks for Phase 3 frontend foundation and vendored assets."""

from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
FRONTEND_DIR = REPO_ROOT / "frontend"
VENDOR_DIR = FRONTEND_DIR / "assets" / "vendor"

_EXTERNAL_URL_RE = re.compile(r"https?://", re.IGNORECASE)


def test_vendored_assets_and_licenses_exist() -> None:
    required = [
        VENDOR_DIR / "bootstrap" / "bootstrap.min.css",
        VENDOR_DIR / "bootstrap" / "bootstrap.bundle.min.js",
        VENDOR_DIR / "bootstrap" / "LICENSE",
        VENDOR_DIR / "bootstrap-icons" / "bootstrap-icons.min.css",
        VENDOR_DIR / "bootstrap-icons" / "fonts" / "bootstrap-icons.woff2",
        VENDOR_DIR / "bootstrap-icons" / "fonts" / "bootstrap-icons.woff",
        VENDOR_DIR / "bootstrap-icons" / "LICENSE",
        VENDOR_DIR / "chart.js" / "chart.umd.js",
        VENDOR_DIR / "chart.js" / "LICENSE.md",
        VENDOR_DIR / "fonts" / "manrope" / "manrope-latin-400-normal.woff2",
        VENDOR_DIR / "fonts" / "manrope" / "manrope-latin-500-normal.woff2",
        VENDOR_DIR / "fonts" / "manrope" / "manrope-latin-600-normal.woff2",
        VENDOR_DIR / "fonts" / "manrope" / "manrope-latin-700-normal.woff2",
        VENDOR_DIR / "fonts" / "manrope" / "LICENSE",
        VENDOR_DIR / "fonts" / "jetbrains-mono" / "jetbrains-mono-latin-400-normal.woff2",
        VENDOR_DIR / "fonts" / "jetbrains-mono" / "jetbrains-mono-latin-500-normal.woff2",
        VENDOR_DIR / "fonts" / "jetbrains-mono" / "jetbrains-mono-latin-600-normal.woff2",
        VENDOR_DIR / "fonts" / "jetbrains-mono" / "LICENSE",
    ]
    missing = [str(p.relative_to(REPO_ROOT)) for p in required if not p.is_file() or p.stat().st_size == 0]
    assert missing == [], f"Missing or empty vendored files: {missing}"


def test_first_party_css_and_js_have_no_cdn_urls() -> None:
    first_party_files = [
        p
        for p in FRONTEND_DIR.rglob("*")
        if p.is_file()
        and p.suffix in {".html", ".css", ".js"}
        and "vendor" not in p.parts
    ]
    assert first_party_files, "Expected first-party frontend foundation files"

    offenders: list[str] = []
    for path in first_party_files:
        text = path.read_text(encoding="utf-8")
        for match in _EXTERNAL_URL_RE.finditer(text):
            line_no = text.count("\n", 0, match.start()) + 1
            offenders.append(f"{path.relative_to(REPO_ROOT)}:{line_no}")
    assert offenders == [], f"External URLs found in first-party assets: {offenders}"


def test_design_tokens_and_theme_init_contract() -> None:
    tokens = (FRONTEND_DIR / "assets" / "css" / "tokens.css").read_text(encoding="utf-8")
    for token in (
        "--ds-canvas",
        "--ds-surface",
        "--ds-ink",
        "--ds-rail",
        "--ds-primary",
        "--ds-accent",
        "--ds-focus",
        "--ds-focus-on-rail",
        "--ds-success-fg",
        "--ds-warning-fg",
        "--ds-danger-fg",
        "--ds-info-fg",
        "--ds-duplicate-fg",
        "--ds-neutral-fg",
    ):
        assert token in tokens, f"Missing token {token}"
    assert '[data-theme="dark"]' in tokens

    theme_init = (FRONTEND_DIR / "assets" / "js" / "theme-init.js").read_text(encoding="utf-8")
    assert "datasync.theme" in theme_init
    assert "data-theme" in theme_init
    assert "data-bs-theme" in theme_init


def test_first_party_frontend_has_no_unsafe_dom_sinks_or_inline_scripts() -> None:
    forbidden_js_patterns = (
        r"\.innerHTML\s*=",
        r"\.outerHTML\s*=",
        r"insertAdjacentHTML\s*\(",
        r"document\.write\s*\(",
        r"\beval\s*\(",
        r"new\s+Function\s*\(",
    )
    js_files = [p for p in FRONTEND_DIR.rglob("*.js") if "vendor" not in p.parts]
    html_files = list(FRONTEND_DIR.glob("*.html"))
    assert len(html_files) == 3  # login.html, register.html, index.html

    for path in js_files:
        text = path.read_text(encoding="utf-8")
        for pat in forbidden_js_patterns:
            assert re.search(pat, text) is None, f"Unsafe DOM sink {pat} in {path.relative_to(REPO_ROOT)}"

    for path in html_files:
        text = path.read_text(encoding="utf-8")
        assert re.search(r"<script(?![^>]*\bsrc=)[^>]*>", text, re.IGNORECASE) is None, (
            f"Inline <script> found in {path.name}"
        )
        assert re.search(r"\son[a-z]+\s*=", text, re.IGNORECASE) is None, (
            f"Inline event handler found in {path.name}"
        )

