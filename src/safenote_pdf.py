"""
safenote_pdf.py — Generates a YC post-money SAFE note PDF.

Reads the official YC SAFE DOCX template (python-docx), fills in deal
details, then renders to PDF with ReportLab.  No Word or LibreOffice needed.

Supports three SAFE types (matching current YC templates):
  - valuation_cap    (Post-Money Safe: Valuation Cap, no Discount)
  - discount         (Post-Money Safe: Discount, no Valuation Cap)
  - mfn              (Post-Money Safe: MFN, no Valuation Cap, no Discount)
"""

import os
import re
import sys
from pathlib import Path

from docx import Document
from reportlab.lib.pagesizes import letter
from reportlab.lib.units import inch
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    PageBreak,
    Image,
)
from reportlab.lib import colors

TEMPLATE_DIR = Path(__file__).parent.parent / "templates"

TEMPLATE_FILES = {
    "valuation_cap": "valuation_cap.docx",
    "discount": "discount.docx",
    "mfn": "mfn.docx",
}

TAB = "\xa0" * 6  # non-breaking spaces to replace \t in rendered text


def fmt_money(val):
    if val is None:
        return "_____________"
    return f"{val:,.0f}"


# ---------------------------------------------------------------------------
# DOCX text replacement
# ---------------------------------------------------------------------------


def _replace_in_paragraph(paragraph, old, new):
    """Replace *old* with *new* inside a single paragraph, across runs."""
    full = "".join(r.text for r in paragraph.runs)
    if old not in full:
        return False

    for run in paragraph.runs:
        if old in run.text:
            run.text = run.text.replace(old, new, 1)
            return True

    texts = [r.text for r in paragraph.runs]
    combined = ""
    for end_idx, t in enumerate(texts):
        combined += t
        if old not in combined:
            continue
        start_pos = combined.index(old)
        char_count = 0
        start_idx = 0
        for j, t2 in enumerate(texts):
            if char_count + len(t2) > start_pos:
                start_idx = j
                break
            char_count += len(t2)
        merged = "".join(texts[start_idx : end_idx + 1])
        paragraph.runs[start_idx].text = merged.replace(old, new, 1)
        for j in range(start_idx + 1, end_idx + 1):
            paragraph.runs[j].text = ""
        return True
    return False


def _replace_in_doc(doc, old, new):
    for para in doc.paragraphs:
        _replace_in_paragraph(para, old, new)


def _replace_nth(doc, old, new, n):
    """Replace the nth occurrence (1-based) of *old* across all paragraphs."""
    count = 0
    for para in doc.paragraphs:
        full = "".join(r.text for r in para.runs)
        if old in full:
            count += 1
            if count == n:
                _replace_in_paragraph(para, old, new)
                return True
    return False


# ---------------------------------------------------------------------------
# DOCX → filled Document
# ---------------------------------------------------------------------------


def _fill_placeholders(doc, p):
    """Replace all bracket placeholders in the loaded DOCX template."""
    _replace_in_doc(doc, "[Company Name]", p.get("company_name", ""))
    _replace_in_doc(doc, "[COMPANY NAME]", p.get("company_name", "").upper())
    _replace_in_doc(doc, "[COMPANY]", p.get("company_name", ""))
    _replace_in_doc(doc, "[Investor Name]", p.get("investor_name", ""))
    _replace_in_doc(doc, "[Date of Safe]", p.get("date", ""))
    _replace_in_doc(
        doc, "[State of Incorporation]", p.get("state_of_incorporation", "Delaware")
    )
    _replace_in_doc(
        doc, "[Governing Law Jurisdiction]", p.get("governing_law", "Delaware")
    )
    # [name]/[title] appear twice: first for company signer, second for investor
    _replace_nth(doc, "[name]", p.get("signer_name", ""), 1)
    _replace_nth(doc, "[title]", p.get("signer_title", ""), 1)
    _replace_nth(doc, "[name]", p.get("investor_name", ""), 1)
    _replace_nth(doc, "[title]", p.get("investor_title", ""), 1)

    purchase_str = fmt_money(p.get("purchase_amount"))
    for para in doc.paragraphs:
        if "Purchase Amount" in para.text and "$[" in para.text:
            _replace_in_paragraph(para, "$[_____________]", f"${purchase_str}")
            _replace_in_paragraph(para, "$[__________]", f"${purchase_str}")
            break

    if p["type"] == "valuation_cap":
        cap_str = fmt_money(p.get("valuation_cap"))
        for para in doc.paragraphs:
            if "Post-Money Valuation Cap" in para.text and "$[" in para.text:
                _replace_in_paragraph(para, "$[_____________]", f"${cap_str}")
                break

    if p["type"] == "discount":
        discount = p.get("discount", 0) or 0
        rate = int((1 - discount) * 100)
        _replace_in_doc(doc, "[100 minus the discount]", str(rate))


# ---------------------------------------------------------------------------
# ReportLab styles
# ---------------------------------------------------------------------------


def _get_styles():
    base = getSampleStyleSheet()
    return {
        "disclaimer": ParagraphStyle(
            "Disclaimer",
            parent=base["Normal"],
            fontSize=7.5,
            leading=9,
            alignment=TA_CENTER,
            fontName="Times-Bold",
            spaceAfter=12,
        ),
        "company_header": ParagraphStyle(
            "CompanyHeader",
            parent=base["Normal"],
            fontSize=12,
            leading=15,
            alignment=TA_CENTER,
            fontName="Times-Bold",
            spaceBefore=12,
            spaceAfter=6,
        ),
        "title": ParagraphStyle(
            "SafeTitle",
            parent=base["Title"],
            fontSize=14,
            leading=18,
            alignment=TA_CENTER,
            fontName="Times-Bold",
            spaceAfter=2,
        ),
        "subtitle": ParagraphStyle(
            "SafeSubtitle",
            parent=base["Normal"],
            fontSize=12,
            leading=15,
            alignment=TA_CENTER,
            fontName="Times-Bold",
            spaceAfter=12,
        ),
        "section_heading": ParagraphStyle(
            "SectionHeading",
            parent=base["Normal"],
            fontSize=10,
            leading=13,
            fontName="Times-Bold",
            spaceBefore=12,
            spaceAfter=6,
        ),
        "body": ParagraphStyle(
            "Body",
            parent=base["Normal"],
            fontSize=10,
            leading=13,
            fontName="Times-Roman",
            alignment=TA_JUSTIFY,
            spaceAfter=6,
        ),
        "body_indent": ParagraphStyle(
            "BodyIndent",
            parent=base["Normal"],
            fontSize=10,
            leading=13,
            fontName="Times-Roman",
            alignment=TA_JUSTIFY,
            spaceAfter=4,
            leftIndent=36,
        ),
        "sig_label": ParagraphStyle(
            "SigLabel",
            parent=base["Normal"],
            fontSize=10,
            leading=13,
            fontName="Times-Roman",
        ),
        "sig_value": ParagraphStyle(
            "SigValue",
            parent=base["Normal"],
            fontSize=10,
            leading=13,
            fontName="Times-Bold",
        ),
    }


# ---------------------------------------------------------------------------
# DOCX runs → ReportLab markup
# ---------------------------------------------------------------------------


def _runs_to_markup(runs):
    """Convert DOCX runs to ReportLab Paragraph XML markup."""
    parts = []
    for run in runs:
        text = run.text
        if not text:
            continue
        text = text.replace("\t", TAB)
        text = text.replace("&", "&amp;")
        text = text.replace("<", "&lt;")
        text = text.replace(">", "&gt;")
        if run.bold and run.italic:
            text = f"<b><i>{text}</i></b>"
        elif run.bold:
            text = f"<b>{text}</b>"
        elif run.italic:
            text = f"<i>{text}</i>"
        parts.append(text)
    return "".join(parts)


def _classify(para, params):
    """Return a style key for the paragraph."""
    text = para.text.strip()
    if not text:
        return None
    if text.startswith("THIS INSTRUMENT AND ANY SECURITIES"):
        return "disclaimer"
    if text.upper() == params.get("company_name", "\x00").upper():
        return "company_header"
    if text == "SAFE":
        return "title"
    if text.startswith("(Simple Agreement"):
        return "subtitle"
    if re.match(r"^\d+\.\s", text.replace("\t", " ")):
        return "section_heading"
    if "Signature page follows" in text:
        return "sig_marker"
    if para.style.name == "List Paragraph":
        return "body_indent"
    return "body"


# ---------------------------------------------------------------------------
# Signature page (ReportLab)
# ---------------------------------------------------------------------------


def _build_signature_page(p, styles):
    elements = []
    s = styles

    elements.append(Spacer(1, 20))
    elements.append(
        Paragraph(
            "IN WITNESS WHEREOF, the undersigned have caused this "
            "Safe to be duly executed and delivered.",
            s["body"],
        )
    )
    elements.append(Spacer(1, 16))

    # --- COMPANY ---
    elements.append(Paragraph(f"<b>{p['company_name']}</b>", s["sig_value"]))
    elements.append(Spacer(1, 10))

    sig_path = p.get("signature_image")
    if sig_path and os.path.isfile(sig_path):
        try:
            from reportlab.lib.utils import ImageReader

            reader = ImageReader(sig_path)
            iw, ih = reader.getSize()
            max_w, max_h = 1.5 * inch, 0.5 * inch
            scale = min(max_w / iw, max_h / ih, 1.0)
            img = Image(sig_path, width=iw * scale, height=ih * scale, hAlign="LEFT")
            elements.append(img)
        except Exception:
            elements.append(Spacer(1, 24))
    else:
        elements.append(Spacer(1, 24))

    elements.append(Paragraph(f"Name: {p['signer_name']}", s["sig_label"]))
    elements.append(Paragraph(f"Title: {p['signer_title']}", s["sig_label"]))

    if p.get("company_address_line1"):
        elements.append(Spacer(1, 4))
        addr = f"Address: {p['company_address_line1']}"
        elements.append(Paragraph(addr, s["sig_label"]))
    if p.get("company_address_line2"):
        elements.append(
            Paragraph(
                f"\xa0\xa0\xa0\xa0\xa0\xa0\xa0\xa0\xa0\xa0\xa0\xa0\xa0"
                f"{p['company_address_line2']}",
                s["sig_label"],
            )
        )
    if p.get("company_email"):
        elements.append(Paragraph(f"Email: {p['company_email']}", s["sig_label"]))

    elements.append(Spacer(1, 30))

    # --- INVESTOR ---
    elements.append(Paragraph("<b>INVESTOR:</b>", s["sig_label"]))
    elements.append(Spacer(1, 6))

    inv_label = p.get("investor_name", "")
    if p.get("investor_type") == "entity" and p.get("investor_entity"):
        inv_label = p["investor_entity"]
    elements.append(Paragraph(f"<b>{inv_label}</b>", s["sig_value"]))
    elements.append(Spacer(1, 10))

    elements.append(Spacer(1, 40))
    elements.append(Paragraph(f"Name: {p.get('investor_name', '')}", s["sig_label"]))

    if p.get("investor_type") == "entity" and p.get("investor_title"):
        elements.append(Paragraph(f"Title: {p['investor_title']}", s["sig_label"]))

    elements.append(Spacer(1, 10))
    elements.append(Paragraph("Date:", s["sig_label"]))

    if p.get("investor_address_line1"):
        elements.append(Spacer(1, 4))
        elements.append(
            Paragraph(
                f"Address: {p['investor_address_line1']}",
                s["sig_label"],
            )
        )
    if p.get("investor_address_line2"):
        elements.append(
            Paragraph(
                f"\xa0\xa0\xa0\xa0\xa0\xa0\xa0\xa0\xa0\xa0\xa0\xa0\xa0"
                f"{p['investor_address_line2']}",
                s["sig_label"],
            )
        )
    if p.get("investor_email"):
        elements.append(Paragraph(f"Email: {p['investor_email']}", s["sig_label"]))

    return elements


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def generate_safe_pdf(p: dict, output_path: str):
    """Generate a SAFE note PDF from the official YC DOCX template."""

    safe_type = p["type"]
    template_name = TEMPLATE_FILES.get(safe_type)
    if not template_name:
        supported = ", ".join(TEMPLATE_FILES)
        print(
            f"Error: unsupported SAFE type '{safe_type}'. Supported: {supported}",
            file=sys.stderr,
        )
        sys.exit(1)

    template_path = TEMPLATE_DIR / template_name
    if not template_path.exists():
        print(f"Error: template not found at {template_path}", file=sys.stderr)
        sys.exit(1)

    # --- load & fill template ---
    doc = Document(str(template_path))
    _fill_placeholders(doc, p)

    # --- convert filled DOCX paragraphs to ReportLab story ---
    styles = _get_styles()
    story = []

    for para in doc.paragraphs:
        kind = _classify(para, p)
        if kind is None:
            continue
        if kind == "sig_marker":
            story.append(PageBreak())
            break
        markup = _runs_to_markup(para.runs)
        story.append(Paragraph(markup, styles[kind]))

    # --- signature page (custom ReportLab layout) ---
    story.extend(_build_signature_page(p, styles))

    # --- render PDF ---
    pdf = SimpleDocTemplate(
        output_path,
        pagesize=letter,
        leftMargin=1 * inch,
        rightMargin=1 * inch,
        topMargin=0.8 * inch,
        bottomMargin=0.8 * inch,
    )
    pdf.build(story)
