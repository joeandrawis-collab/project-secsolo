# reporting/pdf_report.py
"""
PDF Vulnerability Report Generator
====================================
Consumes a list of Vulnerability dicts and produces a sorted PDF report.

Expected input schema (each vulnerability is a dict):
{
    "cve_id":      str,   # e.g. "CVE-2023-12345"
    "package":     str,   # e.g. "requests"
    "version":     str,   # e.g. "2.27.0"
    "ecosystem":   str,   # e.g. "PyPI" | "Maven"
    "severity":    str,   # "CRITICAL" | "HIGH" | "MEDIUM" | "LOW" | "UNKNOWN"
    "cvss_score":  float, # e.g. 9.8  (0.0 if unknown)
    "description": str,   # Human-readable summary
    "fix_version": str,   # e.g. "2.28.0" or "No fix available"
    "source":      str,   # "NVD" | "OSV"
    "reference":   str,   # URL to advisory
}

Usage:
    from reporting.pdf_report import generate_pdf_report
    generate_pdf_report(vulnerabilities, output_path="report.pdf", project_name="MyApp")
"""
import xml.etree.ElementTree as ET

import os
from datetime import datetime
from typing import Any

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import (
    HRFlowable,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

# ---------------------------------------------------------------------------
# Severity ordering & colour palette
# ---------------------------------------------------------------------------

SEVERITY_ORDER = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3, "UNKNOWN": 4}

SEVERITY_COLORS = {
    "CRITICAL": colors.HexColor("#C0392B"),
    "HIGH":     colors.HexColor("#E67E22"),
    "MEDIUM":   colors.HexColor("#F1C40F"),
    "LOW":      colors.HexColor("#27AE60"),
    "UNKNOWN":  colors.HexColor("#95A5A6"),
}

SEVERITY_TEXT_COLORS = {
    "CRITICAL": colors.white,
    "HIGH":     colors.white,
    "MEDIUM":   colors.HexColor("#1a1a1a"),
    "LOW":      colors.white,
    "UNKNOWN":  colors.white,
}

# Brand / theme colours
BRAND_DARK  = colors.HexColor("#1A1A2E")
BRAND_MID   = colors.HexColor("#16213E")
BRAND_ACCENT= colors.HexColor("#0F3460")
BRAND_LIGHT = colors.HexColor("#E94560")


# ---------------------------------------------------------------------------
# Helper: sort vulnerabilities by severity then CVSS score (descending)
# ---------------------------------------------------------------------------

def _sort_vulns(vulns: list[dict]) -> list[dict]:
    return sorted(
        vulns,
        key=lambda v: (
            SEVERITY_ORDER.get(v.get("severity", "UNKNOWN").upper(), 4),
            -(v.get("cvss_score") or 0.0),
        ),
    )


# ---------------------------------------------------------------------------
# Helper: severity badge (coloured pill rendered as a mini Table)
# ---------------------------------------------------------------------------

def _severity_badge(severity: str) -> Table:
    sev = severity.upper() if severity else "UNKNOWN"
    bg  = SEVERITY_COLORS.get(sev, SEVERITY_COLORS["UNKNOWN"])
    fg  = SEVERITY_TEXT_COLORS.get(sev, colors.white)
    tbl = Table([[sev]], colWidths=[2.2 * cm], rowHeights=[0.45 * cm])
    tbl.setStyle(TableStyle([
        ("BACKGROUND",  (0, 0), (-1, -1), bg),
        ("TEXTCOLOR",   (0, 0), (-1, -1), fg),
        ("FONTNAME",    (0, 0), (-1, -1), "Helvetica-Bold"),
        ("FONTSIZE",    (0, 0), (-1, -1), 7),
        ("ALIGN",       (0, 0), (-1, -1), "CENTER"),
        ("VALIGN",      (0, 0), (-1, -1), "MIDDLE"),
        ("ROUNDEDCORNERS", [3]),
        ("TOPPADDING",  (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
    ]))
    return tbl


# ---------------------------------------------------------------------------
# Page template callbacks (header / footer on every page)
# ---------------------------------------------------------------------------

def _make_page_decorators(project_name: str, total: int):
    """Return onFirstPage and onLaterPages callbacks."""

    def _header_footer(canvas, doc):
        canvas.saveState()
        w, h = A4

        # ── Top bar ──────────────────────────────────────────────────────
        canvas.setFillColor(BRAND_DARK)
        canvas.rect(0, h - 1.2 * cm, w, 1.2 * cm, fill=1, stroke=0)
        canvas.setFont("Helvetica-Bold", 10)
        canvas.setFillColor(colors.white)
        canvas.drawString(1 * cm, h - 0.85 * cm, "SBOM Vulnerability Report")
        canvas.setFont("Helvetica", 8)
        canvas.drawRightString(w - 1 * cm, h - 0.85 * cm, project_name)

        # ── Bottom bar ────────────────────────────────────────────────────
        canvas.setFillColor(BRAND_DARK)
        canvas.rect(0, 0, w, 0.8 * cm, fill=1, stroke=0)
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(colors.white)
        canvas.drawString(1 * cm, 0.25 * cm,
                          f"Generated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}")
        canvas.drawCentredString(w / 2, 0.25 * cm, f"Total vulnerabilities: {total}")
        canvas.drawRightString(w - 1 * cm, 0.25 * cm, f"Page {doc.page}")

        canvas.restoreState()

    return _header_footer, _header_footer


# ---------------------------------------------------------------------------
# Summary section: counts per severity
# ---------------------------------------------------------------------------

def _build_summary_table(vulns: list[dict], styles) -> list[Any]:
    counts = {s: 0 for s in SEVERITY_ORDER}
    for v in vulns:
        sev = v.get("severity", "UNKNOWN").upper()
        counts[sev] = counts.get(sev, 0) + 1

    heading = Paragraph("Executive Summary", styles["SectionHeading"])
    desc = Paragraph(
        f"This report lists <b>{len(vulns)}</b> vulnerabilities discovered across scanned "
        "dependencies, ordered from highest to lowest severity.",
        styles["BodyText"],
    )

    # Summary counts table
    header = [Paragraph("<b>Severity</b>", styles["TableHeader"]),
              Paragraph("<b>Count</b>",    styles["TableHeader"])]
    rows = [header]
    for sev in ["CRITICAL", "HIGH", "MEDIUM", "LOW", "UNKNOWN"]:
        bg = SEVERITY_COLORS[sev]
        fg = SEVERITY_TEXT_COLORS[sev]
        badge = _severity_badge(sev)
        rows.append([badge, Paragraph(str(counts[sev]), styles["TableCell"])])

    tbl = Table(rows, colWidths=[3 * cm, 3 * cm], hAlign="LEFT")
    tbl.setStyle(TableStyle([
        ("BACKGROUND",    (0, 0), (-1, 0), BRAND_DARK),
        ("ROWBACKGROUNDS",(0, 1), (-1, -1),
         [colors.HexColor("#F8F9FA"), colors.white]),
        ("GRID",          (0, 0), (-1, -1), 0.4, colors.HexColor("#DEE2E6")),
        ("ALIGN",         (1, 1), (1, -1), "CENTER"),
        ("VALIGN",        (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING",    (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))

    return [heading, Spacer(1, 0.3 * cm), desc, Spacer(1, 0.5 * cm), tbl]


# ---------------------------------------------------------------------------
# Vulnerability detail cards
# ---------------------------------------------------------------------------

def _build_vuln_card(v: dict, idx: int, styles) -> list[Any]:
    """Build a single vulnerability card as a list of flowables."""
    sev      = (v.get("severity") or "UNKNOWN").upper()
    cve_id   = v.get("cve_id")   or "N/A"
    package  = v.get("package_name") or v.get("package")  or "unknown"
    version  = v.get("package_version") or v.get("version") or "unknown"
    eco      = v.get("ecosystem") or ""
    score    = v.get("cvss_score")
    desc     = v.get("description") or "No description available."
    fix      = v.get("fix_version")  or "No fix available"
    source   = v.get("source")       or ""
    ref      = v.get("reference")    or ""

    score_str = f"{score:.1f}" if score else "N/A"
    eco_str   = f" ({eco})" if eco else ""

    # Card header row: index + CVE ID + badge
    header_data = [[
        Paragraph(f"<b>#{idx}  {cve_id}</b>", styles["CardHeader"]),
        _severity_badge(sev),
    ]]
    header_tbl = Table(header_data, colWidths=[14 * cm, 2.5 * cm])
    header_tbl.setStyle(TableStyle([
        ("BACKGROUND",    (0, 0), (-1, -1), BRAND_MID),
        ("VALIGN",        (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING",   (0, 0), (0, -1), 8),
        ("RIGHTPADDING",  (1, 0), (1, -1), 6),
        ("TOPPADDING",    (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))

    # Detail rows
    detail_rows = [
        ["Package",     f"{package} {version}{eco_str}"],
        ["CVSS Score",  score_str],
        ["Source",      source],
        ["Fix Version", fix],
        ["Description", desc],
    ]
    if ref:
        detail_rows.append(["Reference", ref])

    detail_data = [
        [Paragraph(f"<b>{k}</b>", styles["DetailKey"]),
         Paragraph(str(val), styles["DetailVal"])]
        for k, val in detail_rows
    ]

    detail_tbl = Table(detail_data, colWidths=[3 * cm, 13.5 * cm])
    detail_tbl.setStyle(TableStyle([
        ("ROWBACKGROUNDS", (0, 0), (-1, -1),
         [colors.HexColor("#F8F9FA"), colors.white]),
        ("VALIGN",         (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING",    (0, 0), (-1, -1), 8),
        ("RIGHTPADDING",   (0, 0), (-1, -1), 8),
        ("TOPPADDING",     (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING",  (0, 0), (-1, -1), 5),
        ("LINEBELOW",      (0, -1), (-1, -1), 0.5, colors.HexColor("#DEE2E6")),
    ]))

    return [header_tbl, detail_tbl, Spacer(1, 0.4 * cm)]


# ---------------------------------------------------------------------------
# Mitigation recommendations section
# ---------------------------------------------------------------------------

def _build_mitigations(vulns: list[dict], styles) -> list[Any]:
    critical_high = [v for v in vulns
                     if v.get("severity", "").upper() in ("CRITICAL", "HIGH")]
    if not critical_high:
        return []

    items = [
        Paragraph("Mitigation Recommendations", styles["SectionHeading"]),
        Paragraph(
            "The following CRITICAL and HIGH severity packages should be prioritised "
            "for immediate remediation:",
            styles["BodyText"],
        ),
        Spacer(1, 0.3 * cm),
    ]

    for v in critical_high:
        fix = v.get("fix_version") or "No fix available"
        pkg = v.get("package_name") or v.get("package", "unknown")
        ver = v.get("package_version") or v.get("version", "")
        cve = v.get("cve_id", "N/A")
        if fix and fix != "No fix available":
            action = f"Upgrade <b>{pkg}</b> from <i>{ver}</i> to <b>{fix}</b>."
        else:
            action = (f"<b>{pkg} {ver}</b> has no known fix yet — monitor the advisory "
                      f"and consider replacing or isolating this dependency.")
        items.append(Paragraph(f"• [{cve}] {action}", styles["BulletText"]))

    return items


# ---------------------------------------------------------------------------
# Style sheet
# ---------------------------------------------------------------------------

def _build_styles() -> dict[str, ParagraphStyle]:
    base = getSampleStyleSheet()
    return {
        "SectionHeading": ParagraphStyle(
            "SectionHeading",
            fontSize=13, fontName="Helvetica-Bold",
            textColor=BRAND_DARK, spaceAfter=4,
        ),
        "CardHeader": ParagraphStyle(
            "CardHeader",
            fontSize=10, fontName="Helvetica-Bold",
            textColor=colors.white,
        ),
        "DetailKey": ParagraphStyle(
            "DetailKey",
            fontSize=8, fontName="Helvetica-Bold",
            textColor=BRAND_DARK,
        ),
        "DetailVal": ParagraphStyle(
            "DetailVal",
            fontSize=8, fontName="Helvetica",
            textColor=colors.HexColor("#2C3E50"),
        ),
        "BodyText": ParagraphStyle(
            "BodyText",
            fontSize=9, fontName="Helvetica",
            textColor=colors.HexColor("#2C3E50"), leading=14,
        ),
        "BulletText": ParagraphStyle(
            "BulletText",
            fontSize=9, fontName="Helvetica",
            textColor=colors.HexColor("#2C3E50"),
            leftIndent=10, spaceAfter=4,
        ),
        "TableHeader": ParagraphStyle(
            "TableHeader",
            fontSize=9, fontName="Helvetica-Bold",
            textColor=colors.white, alignment=TA_CENTER,
        ),
        "TableCell": ParagraphStyle(
            "TableCell",
            fontSize=9, fontName="Helvetica",
            textColor=BRAND_DARK, alignment=TA_CENTER,
        ),
        "TitleStyle": ParagraphStyle(
            "TitleStyle",
            fontSize=22, fontName="Helvetica-Bold",
            textColor=colors.white, alignment=TA_CENTER,
        ),
        "SubtitleStyle": ParagraphStyle(
            "SubtitleStyle",
            fontSize=11, fontName="Helvetica",
            textColor=colors.HexColor("#BDC3C7"), alignment=TA_CENTER,
        ),
    }


# ---------------------------------------------------------------------------
# Cover page
# ---------------------------------------------------------------------------

def _build_cover(project_name: str, total: int, styles) -> list[Any]:
    return [
        Spacer(1, 3 * cm),
        # Coloured banner
        Table(
            [[Paragraph("SBOM Vulnerability Report", styles["TitleStyle"])],
             [Paragraph(project_name, styles["SubtitleStyle"])],
             [Paragraph(
                 datetime.utcnow().strftime("%B %d, %Y — %H:%M UTC"),
                 styles["SubtitleStyle"],
             )]],
            colWidths=[17 * cm],
        ),
        Spacer(1, 1.5 * cm),
        HRFlowable(width="100%", thickness=2, color=BRAND_LIGHT),
        Spacer(1, 0.5 * cm),
        Paragraph(
            f"This report was automatically generated by the SBOM Generator CLI tool. "
            f"It contains <b>{total}</b> vulnerability findings sorted by severity.",
            styles["BodyText"],
        ),
        PageBreak(),
    ]


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def generate_pdf_report(
        vulnerabilities: list[dict],
        output_path: str = "vulnerability_report.pdf",
        project_name: str = "Project",
) -> str:
    """
    Generate a PDF vulnerability report.

    Args:
        vulnerabilities: List of vulnerability dicts (see module docstring for schema).
        output_path:     Where to write the PDF file.
        project_name:    Displayed in the report header and cover page.

    Returns:
        Absolute path to the generated PDF.
    """
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)

    styles  = _build_styles()
    vulns   = _sort_vulns(vulnerabilities)
    total   = len(vulns)
    on_first, on_later = _make_page_decorators(project_name, total)

    doc = SimpleDocTemplate(
        output_path,
        pagesize=A4,
        leftMargin=1.5 * cm,
        rightMargin=1.5 * cm,
        topMargin=1.8 * cm,
        bottomMargin=1.5 * cm,
        title=f"SBOM Vulnerability Report — {project_name}",
        author="SBOM Generator CLI",
    )

    story: list[Any] = []

    # 1. Cover page
    story += _build_cover(project_name, total, styles)

    # 2. Executive summary
    story += _build_summary_table(vulns, styles)
    story.append(Spacer(1, 0.8 * cm))
    story.append(HRFlowable(width="100%", thickness=1, color=colors.HexColor("#DEE2E6")))
    story.append(Spacer(1, 0.5 * cm))

    # 3. Vulnerability cards (sorted highest → lowest severity)
    story.append(Paragraph("Vulnerability Details", styles["SectionHeading"]))
    story.append(Spacer(1, 0.3 * cm))

    if not vulns:
        story.append(Paragraph("✅ No vulnerabilities found.", styles["BodyText"]))
    else:
        for i, v in enumerate(vulns, start=1):
            story += _build_vuln_card(v, i, styles)

    # 4. Mitigation recommendations
    story.append(Spacer(1, 0.5 * cm))
    story.append(HRFlowable(width="100%", thickness=1, color=colors.HexColor("#DEE2E6")))
    story.append(Spacer(1, 0.5 * cm))
    story += _build_mitigations(vulns, styles)

    doc.build(story, onFirstPage=on_first, onLaterPages=on_later)

    abs_path = os.path.abspath(output_path)
    print(f"[pdf_report] ✅  Report written → {abs_path}  ({total} vulnerabilities)")
    return abs_path