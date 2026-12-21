"""Build the illustrated HTML and PDF user manuals from the shared documentation source.

Reads from codex_manager.help_content and renders:
  docs/manual/index.html   (offline HTML manual, screenshots embedded)
  docs/manual/codex-manager-manual.pdf  (via WeasyPrint)

Nothing here invokes inference, reads credentials, or contacts an external service.
"""

from __future__ import annotations

import html as ihtml
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from codex_manager import __version__
from codex_manager.help_content import (
    ARTICLES,
    DISTINCTIONS,
    OPTIMIZATION_FORMULA,
    SETTINGS_REFERENCE,
    articles_by_category,
    article_by_id,
)

MANUAL_DIR = Path(__file__).resolve().parent / "manual"
MANUAL_DIR.mkdir(parents=True, exist_ok=True)

SCREENSHOT_DIR = Path(__file__).resolve().parents[1] / "docs" / "evidence" / "screenshots"

WORKSPACE_ORDER = [
    ("overview", "Overview"),
    ("catalog", "Model Catalog"),
    ("profiles", "Profiles"),
    ("subagents", "Subagents"),
    ("usage", "Usage Intelligence"),
    ("optimization", "Optimization"),
    ("updates", "Updates & Migration"),
    ("recovery", "Backups & Recovery"),
    ("activity", "Activity Log"),
    ("settings", "Settings"),
    ("help", "Help & Documentation"),
]


def esc(text: str) -> str:
    return ihtml.escape(text, quote=True)


def screenshot_img(workspace: str, theme: str = "light", width: str = "100%") -> str:
    """Return an  tag for a workspace screenshot if it exists."""
    for cand in (
        MANUAL_DIR.parent.parent
        / "docs"
        / "evidence"
        / "screenshots"
        / f"{workspace}-{theme}.png",
        SCREENSHOT_DIR / f"{workspace}-{theme}.png",
        Path(f"docs/evidence/screenshots/{workspace}-{theme}.png"),
    ):
        if cand.exists():
            return f'<img src="{cand}" style="max-width:{width}; height:auto; border:1px solid #ccc; border-radius:8px;" alt="{esc(workspace)} {theme}"/>'
    return f'<p class="missing">(screenshot not available: {workspace} {theme})</p>'


def settings_rows() -> str:
    rows = []
    for ref in SETTINGS_REFERENCE:
        rows.append(
            f"""
            <tr>
              <td style="padding:6px 10px; border-bottom:1px solid #e1e7f0;"><strong>{esc(ref['title'])}</strong></td>
              <td style="padding:6px 10px; border-bottom:1px solid #e1e7f0;">{esc(ref.get('purpose',''))}</td>
              <td style="padding:6px 10px; border-bottom:1px solid #e1e7f0; font-family: monospace;">{esc(str(ref.get('default','')))}</td>
              <td style="padding:6px 10px; border-bottom:1px solid #e1e7f0;">{esc(ref.get('range',''))}</td>
              <td style="padding:6px 10px; border-bottom:1px solid #e1e7f0;">{esc(ref.get('units',''))}</td>
              <td style="padding:6px 10px; border-bottom:1px solid #e1e7f0;">{esc(ref.get('recommended',''))}</td>
            </tr>
            """
        )
    return "".join(rows)


def formula_html() -> str:
    steps = "".join(f"<li>{esc(s)}</li>" for s in OPTIMIZATION_FORMULA["steps"])
    gates = "".join(f"<li>{esc(g)}</li>" for g in OPTIMIZATION_FORMULA["gates"])
    return f"""
    <div class="card">
      <h3>{esc(OPTIMIZATION_FORMULA['title'])}</h3>
      <p>{esc(OPTIMIZATION_FORMULA['lead'])}</p>
      <h4>Steps</h4><ol>{steps}</ol>
      <h4>Gates (all must pass)</h4><ul>{gates}</ul>
      <p class="note">{esc(OPTIMIZATION_FORMULA['note'])}</p>
    </div>
    """


def distinctions_html() -> str:
    items = "".join(
        f"<li><strong>{esc(d['pair'])}:</strong> {esc(d['explanation'])}</li>"
        for d in DISTINCTIONS
    )
    return f'<div class="card"><h3>Commonly Confused Distinctions</h3><ul>{items}</ul></div>'


def build_html() -> str:
    cat_sections = ""
    for category, arts in articles_by_category().items():
        items = "".join(
            f'<li><a href="#{a["id"]}">{esc(a["title"])}</a></li>' for a in arts
        )
        cat_sections += f"""
        <div class="cat">
          <h3>{esc(category)}</h3>
          <ul>{items}</ul>
        </div>
        """

    article_blocks = ""
    for article in ARTICLES:
        sections = ""
        for heading, paragraphs in article["sections"]:
            sections += f"<h4>{esc(heading)}</h4>"
            for para in paragraphs:
                sections += f"<p>{esc(para)}</p>"
        see_also = ""
        if article["see_also"]:
            links = ", ".join(
                f'<a href="#{r}">{esc(article_by_id(r)["title"] if article_by_id(r) else r)}</a>'
                for r in article["see_also"]
            )
            see_also = f"<p class=" + '"seealso"' + f">See also: {links}</p>"
        article_blocks += f"""
        <div class="article" id="{esc(article['id'])}">
          <h2>{esc(article['title'])}</h2>
          <p class="lead">{esc(article['lead'])}</p>
          {sections}
          {see_also}
        </div>
        """

    workspaces_html = ""
    for key, label in WORKSPACE_ORDER:
        workspaces_html += f"""
        <div class="workspace">
          <h3>{esc(label)}</h3>
          {screenshot_img(key, "light")}
          {screenshot_img(key, "dark")}
        </div>
        """

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Codex Manager {__version__} — User Manual</title>
<style>
  @page {{ size: A4; margin: 2cm; }}
  body {{ font-family: "Noto Sans", "Ubuntu", "DejaVu Sans", sans-serif; font-size: 13px; color: #182234; line-height: 1.5; }}
  h1, h2, h3, h4 {{ font-weight: 700; color: #2559D8; }}
  h1 {{ font-size: 26px; border-bottom: 2px solid #2559D8; padding-bottom: 6px; }}
  h2 {{ font-size: 20px; }}
  h3 {{ font-size: 16px; }}
  h4 {{ font-size: 14px; }}
  p {{ margin: 6px 0; }}
  .cover {{ text-align: center; padding-top: 18%; }}
  .cover h1 {{ font-size: 40px; }}
  .cover .version {{ font-size: 18px; color: #5F6C84; margin-top: 10px; }}
  .toc {{ max-width: 900px; margin: 0 auto; }}
  .toc h2 {{ border-bottom: 1px solid #e1e7f0; }}
  .cat {{ margin-bottom: 18px; }}
  .cat h3 {{ color: #182234; border-bottom: 1px solid #e1e7f0; padding-bottom: 4px; }}
  .cat ul {{ list-style: none; padding: 0; margin: 6px 0 0 0; }}
  .cat li {{ margin: 3px 0; }}
  .article {{ margin-bottom: 30px; page-break-inside: avoid; }}
  .article h2 {{ border-bottom: 1px solid #e1e7f0; padding-bottom: 4px; }}
  .lead {{ font-style: italic; color: #5F6C84; }}
  table {{ width: 100%; border-collapse: collapse; margin: 12px 0; }}
  th {{ background: #eaf0ff; color: #2559D8; text-align: left; padding: 6px 10px; }}
  td {{ padding: 6px 10px; border-bottom: 1px solid #e1e7f0; vertical-align: top; }}
  .card {{ background: #f7f9fc; border: 1px solid #e1e7f0; border-radius: 8px; padding: 12px 16px; margin: 12px 0; }}
  .card h3 {{ margin-top: 0; color: #2559D8; }}
  .note {{ font-size: 12px; color: #5F6C84; }}
  .missing {{ color: #9a5a06; font-style: italic; }}
  .workspace {{ margin: 16px 0; page-break-inside: avoid; }}
  .workspace h3 {{ color: #2559D8; }}
  .seealso {{ font-size: 12px; color: #64708A; }}
  .seealso a {{ color: #2559D8; text-decoration: none; }}
  .seealso a:hover {{ text-decoration: underline; }}
  @media print {{
    .no-print {{ display: none; }}
    body {{ font-size: 12px; }}
  }}
</style>
</head>
<body>

<div class="cover">
  <h1>Codex Manager</h1>
  <div class="version">User Manual · Version {__version__}</div>
  <p style="margin-top: 30px; font-size: 15px; color: #5F6C84;">
    Native desktop manager for monitoring and maintaining the local Codex (ChatGPT desktop CLI) environment.<br>
    Read-only by default · transactional edits with verified backup and rollback · no model inference unless explicitly authorized.
  </p>
</div>

<h2>Table of Contents</h2>
<div class="toc">
{cat_sections}
</div>

<h2>Workspaces (Illustrated)</h2>
{workspaces_html}

<h2>Settings Reference</h2>
<table>
  <thead>
    <tr><th>Setting</th><th>Purpose</th><th>Default</th><th>Range</th><th>Units</th><th>Recommended</th></tr>
  </thead>
  <tbody>{settings_rows()}</tbody>
</table>

{formula_html()}
{distinctions_html()}

<h2>Help Articles</h2>
{article_blocks}

</body>
</html>
"""
    return html


def main() -> None:
    html = build_html()
    html_path = MANUAL_DIR / "index.html"
    html_path.write_text(html, encoding="utf-8")
    print(f"Wrote {html_path}")

    try:
        from weasyprint import HTML  # type: ignore
        pdf_path = MANUAL_DIR / "codex-manager-manual.pdf"
        HTML(str(html_path)).write_pdf(str(pdf_path))
        print(f"Wrote {pdf_path}")
    except Exception as exc:  # pragma: no cover - best effort
        print(f"PDF generation skipped: {exc}")


if __name__ == "__main__":
    main()
