"""Render docs/PROJECT_REPORT.md (+ database design appendix) to HTML for PDF printing.
    .\.venv\Scripts\python.exe scripts\build_report_pdf.py   (then Edge --print-to-pdf, see README)"""
from pathlib import Path

import markdown

DOCS = Path(__file__).resolve().parent.parent / "docs"
CSS = """
body { font-family: 'Segoe UI', Arial, sans-serif; font-size: 10.5pt; line-height: 1.5; color: #17201c; max-width: 820px; margin: 0 auto; }
h1 { font-size: 22pt; color: #1f6f50; border-bottom: 3px solid #1f6f50; padding-bottom: 6px; }
h2 { font-size: 14pt; color: #1f6f50; margin-top: 22px; border-bottom: 1px solid #d5e3dc; padding-bottom: 3px; page-break-after: avoid; }
h3 { font-size: 11.5pt; page-break-after: avoid; }
table { border-collapse: collapse; width: 100%; margin: 8px 0 14px; font-size: 9.5pt; page-break-inside: avoid; }
th, td { border: 1px solid #cfdad4; padding: 4px 7px; text-align: left; vertical-align: top; }
th { background: #eaf3ee; }
code { font-family: Consolas, monospace; font-size: 9pt; background: #f0f3f1; padding: 0 3px; }
pre { background: #f4f6f5; border: 1px solid #dde5e0; padding: 8px 10px; font-size: 8.5pt; white-space: pre-wrap; page-break-inside: avoid; }
pre code { background: none; }
img { max-width: 100%; border: 1px solid #dde5e0; }
blockquote { color: #55625c; border-left: 3px solid #9fcab4; margin: 0; padding-left: 10px; }
.page-break { page-break-before: always; }
"""
report = (DOCS / "PROJECT_REPORT.md").read_text(encoding="utf-8")
design = (DOCS / "DATABASE_DESIGN.md").read_text(encoding="utf-8").replace("# ReLoop – Database Design", "# Appendix A – Database Design", 1)
design = design.replace("![ER diagram](er_diagram.svg)", "")
md = markdown.Markdown(extensions=["tables", "fenced_code"])
norm = (DOCS / "NORMALIZATION.md").read_text(encoding="utf-8").replace(
    "# ReLoop – Normalization Analysis", "# Appendix B – Normalization Analysis", 1)
body = (md.convert(report) + '<div class="page-break"></div>' + markdown.markdown(design, extensions=["tables", "fenced_code"])
        + '<div class="page-break"></div>' + markdown.markdown(norm, extensions=["tables", "fenced_code"]))
html = f"<!doctype html><html><head><meta charset='utf-8'><title>ReLoop Project Report</title><style>{CSS}</style></head><body>{body}</body></html>"
(DOCS / "report_print.html").write_text(html, encoding="utf-8")
print("wrote docs/report_print.html")
