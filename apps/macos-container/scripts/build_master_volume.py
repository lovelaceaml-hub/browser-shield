#!/usr/bin/env python3
"""
Master Volume Handbook & Article Compiler Script.
Uses python-docx 1.2.0 to compile single articles and multi-article Master Volume handbooks.
Includes Cover Page, Native Word Table of Contents field, Executive Summary table, and Chapter section breaks.
"""

import sys
import os
import re
import json
import argparse
from pathlib import Path
from typing import Dict, Any, List, Optional
from datetime import datetime

import docx
from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_ALIGN_VERTICAL
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import qn, nsdecls

def sanitize_filename(name: str) -> str:
    """Sanitize title for filesystem path."""
    name = re.sub(r'[\\/*?:"<>|]', "", name)
    name = re.sub(r'\s+', "_", name)
    return name.strip("_") or "master_volume"

# XML 1.0 (and so python-docx) rejects these C0 control characters; one in a
# page title or field otherwise makes the whole capture fail.
_XML_SPACE_CONTROLS = re.compile(r"[\x0b\x0c]")
_XML_ILLEGAL_CONTROLS = re.compile(r"[\x00-\x08\x0e-\x1f]")


def xml_safe(value: Any) -> Any:
    """Make a string safe for Word XML; other values pass through unchanged."""
    if not isinstance(value, str):
        return value
    return _XML_ILLEGAL_CONTROLS.sub("", _XML_SPACE_CONTROLS.sub(" ", value))


def add_toc_field(paragraph):
    """Insert a native Word Table of Contents field into a paragraph."""
    p_elt = paragraph._p
    fldSimple = OxmlElement('w:fldSimple')
    fldSimple.set(qn('w:instr'), r'TOC \o "1-3" \h \z \u')
    p_elt.append(fldSimple)

def set_cell_background(cell, hex_color: str):
    """Set background shading color of a table cell."""
    tcPr = cell._tc.get_or_add_tcPr()
    shd = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{hex_color}"/>')
    tcPr.append(shd)

def parse_html_to_docx(doc: Document, html_content: str):
    """Parse HTML string, Markdown, or plain text into docx elements."""
    if not html_content:
        return
        
    try:
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(html_content, 'html.parser')
        
        container_tags = {
            'div', 'article', 'section', 'main', 'body', 'header', 'footer',
            'aside', 'nav', 'form', 'figure', 'figcaption', 'center'
        }

        def _process_element(elem):
            if not hasattr(elem, 'name') or elem.name is None:
                txt = str(elem).strip()
                if txt:
                    p = doc.add_paragraph()
                    p.paragraph_format.space_after = Pt(6)
                    r = p.add_run(txt)
                    r.font.name = 'Calibri'
                    r.font.size = Pt(11)
                return

            tag_name = elem.name.lower()

            if tag_name in ['h1', 'h2', 'h3', 'h4', 'h5', 'h6']:
                level = int(tag_name[1])
                txt = elem.get_text().strip()
                if txt:
                    h = doc.add_heading(level=min(level, 3))
                    r = h.add_run(txt)
                    r.font.name = 'Arial'
                    r.font.color.rgb = RGBColor(0x1F, 0x29, 0x37)
            elif tag_name == 'p':
                txt = elem.get_text().strip()
                if txt:
                    p = doc.add_paragraph()
                    p.paragraph_format.space_after = Pt(6)
                    p.paragraph_format.line_spacing = 1.15
                    r = p.add_run(txt)
                    r.font.name = 'Calibri'
                    r.font.size = Pt(11)
            elif tag_name in ['ul', 'ol']:
                lis = elem.find_all('li', recursive=False) or elem.find_all('li')
                for li in lis:
                    txt = li.get_text().strip()
                    if txt:
                        p = doc.add_paragraph(style='List Bullet' if tag_name == 'ul' else 'List Number')
                        p.paragraph_format.space_after = Pt(3)
                        r = p.add_run(txt)
                        r.font.name = 'Calibri'
                        r.font.size = Pt(11)
            elif tag_name == 'table':
                rows = elem.find_all('tr')
                if rows:
                    num_cols = max(len(r.find_all(['td', 'th'])) for r in rows)
                    if num_cols > 0:
                        t = doc.add_table(rows=len(rows), cols=num_cols)
                        t.alignment = WD_TABLE_ALIGNMENT.CENTER
                        for r_idx, r_elem in enumerate(rows):
                            cells = r_elem.find_all(['td', 'th'])
                            for c_idx, c_elem in enumerate(cells):
                                if c_idx < num_cols:
                                    cell = t.rows[r_idx].cells[c_idx]
                                    txt = c_elem.get_text().strip()
                                    p = cell.paragraphs[0]
                                    r = p.add_run(txt)
                                    r.font.name = 'Calibri'
                                    r.font.size = Pt(9.5)
                                    if c_elem.name == 'th' or r_idx == 0:
                                        r.font.bold = True
                                        set_cell_background(cell, "F3F4F6")
            elif tag_name == 'blockquote':
                txt = elem.get_text().strip()
                if txt:
                    p = doc.add_paragraph()
                    p.paragraph_format.left_indent = Inches(0.5)
                    p.paragraph_format.space_after = Pt(6)
                    r = p.add_run(txt)
                    r.font.name = 'Calibri'
                    r.font.italic = True
                    r.font.color.rgb = RGBColor(0x4B, 0x55, 0x63)
            elif tag_name in ['pre', 'code']:
                txt = elem.get_text().strip()
                if txt:
                    p = doc.add_paragraph()
                    p.paragraph_format.left_indent = Inches(0.25)
                    p.paragraph_format.space_after = Pt(6)
                    r = p.add_run(txt)
                    r.font.name = 'Courier New'
                    r.font.size = Pt(9.5)
                    r.font.color.rgb = RGBColor(0x37, 0x41, 0x51)
            elif tag_name in container_tags:
                for child in elem.children:
                    _process_element(child)
            else:
                child_tags = [c for c in getattr(elem, 'children', []) if hasattr(c, 'name') and c.name]
                if child_tags:
                    for child in elem.children:
                        _process_element(child)
                else:
                    txt = elem.get_text().strip()
                    if txt:
                        p = doc.add_paragraph()
                        p.paragraph_format.space_after = Pt(6)
                        r = p.add_run(txt)
                        r.font.name = 'Calibri'
                        r.font.size = Pt(11)

        for child in soup.children:
            _process_element(child)
    except Exception:
        lines = html_content.splitlines()
        for line in lines:
            line_str = line.strip()
            if not line_str:
                continue
            if line_str.startswith("### "):
                h = doc.add_heading(level=3)
                r = h.add_run(line_str[4:])
                r.font.name = 'Arial'
            elif line_str.startswith("## "):
                h = doc.add_heading(level=2)
                r = h.add_run(line_str[3:])
                r.font.name = 'Arial'
            elif line_str.startswith("# "):
                h = doc.add_heading(level=1)
                r = h.add_run(line_str[2:])
                r.font.name = 'Arial'
            else:
                p = doc.add_paragraph()
                p.paragraph_format.space_after = Pt(6)
                r = p.add_run(line_str)
                r.font.name = 'Calibri'
                r.font.size = Pt(11)

def build_master_volume_docx(
    articles: List[Dict[str, Any]],
    output_path: str,
    title: str = "Website Captures — Master Volume Handbook",
    subtitle: str = "Compiled Web Articles & Sovereignty Archive"
) -> str:
    """Build a complete Master Volume Handbook Word document."""
    title = xml_safe(title)
    subtitle = xml_safe(subtitle)
    articles = [
        {key: xml_safe(value) for key, value in art.items()} if isinstance(art, dict) else art
        for art in articles
    ]
    doc = Document()
    
    # ----------------------------------------------------
    # SECTION 1: COVER PAGE
    # ----------------------------------------------------
    p_title = doc.add_paragraph()
    p_title.paragraph_format.space_before = Pt(72)
    p_title.paragraph_format.space_after = Pt(12)
    r_title = p_title.add_run(title)
    r_title.font.name = 'Arial'
    r_title.font.size = Pt(26)
    r_title.font.bold = True
    r_title.font.color.rgb = RGBColor(0x11, 0x18, 0x27)
    
    p_sub = doc.add_paragraph()
    p_sub.paragraph_format.space_after = Pt(36)
    r_sub = p_sub.add_run(subtitle)
    r_sub.font.name = 'Arial'
    r_sub.font.size = Pt(14)
    r_sub.font.italic = True
    r_sub.font.color.rgb = RGBColor(0x3B, 0x82, 0xF6)
    
    p_cov_meta = doc.add_paragraph()
    p_cov_meta.paragraph_format.space_after = Pt(144)
    
    total_articles = len(articles)
    unique_domains = list(set([a.get('domain', 'Web') for a in articles if a.get('domain')]))
    domains_str = ", ".join(unique_domains[:5]) if unique_domains else "Web"
    compilation_time = datetime.now().strftime("%B %d, %Y at %I:%M %p")
    
    cov_text = (
        f"Compiled On: {compilation_time}\n"
        f"Articles Included: {total_articles}\n"
        f"Domains Archived: {domains_str}\n"
        f"Generated By: Browser Shield Ultimate Suite (Mac Daemon)"
    )
    r_cov_meta = p_cov_meta.add_run(cov_text)
    r_cov_meta.font.name = 'Calibri'
    r_cov_meta.font.size = Pt(10.5)
    r_cov_meta.font.color.rgb = RGBColor(0x6B, 0x72, 0x80)
    
    doc.add_page_break()
    
    # ----------------------------------------------------
    # SECTION 2: TABLE OF CONTENTS
    # ----------------------------------------------------
    h_toc = doc.add_heading(level=1)
    r_toc = h_toc.add_run("Table of Contents")
    r_toc.font.name = 'Arial'
    r_toc.font.size = Pt(18)
    r_toc.font.bold = True
    r_toc.font.color.rgb = RGBColor(0x11, 0x18, 0x27)
    
    p_toc = doc.add_paragraph()
    p_toc.paragraph_format.space_after = Pt(24)
    add_toc_field(p_toc)
    
    p_toc_note = doc.add_paragraph()
    r_note = p_toc_note.add_run("[Right-click and select 'Update Field' in Word to refresh page numbers if needed]")
    r_note.font.name = 'Arial'
    r_note.font.size = Pt(8.5)
    r_note.font.italic = True
    r_note.font.color.rgb = RGBColor(0x9C, 0xA3, 0xAF)
    
    doc.add_page_break()
    
    # ----------------------------------------------------
    # SECTION 3: EXECUTIVE SUMMARY METADATA TABLE
    # ----------------------------------------------------
    h_exec = doc.add_heading(level=1)
    r_exec = h_exec.add_run("Executive Summary & Volume Manifest")
    r_exec.font.name = 'Arial'
    r_exec.font.size = Pt(18)
    r_exec.font.bold = True
    r_exec.font.color.rgb = RGBColor(0x11, 0x18, 0x27)
    
    p_exec_intro = doc.add_paragraph()
    p_exec_intro.paragraph_format.space_after = Pt(12)
    r_ei = p_exec_intro.add_run("The following table lists all web articles captured and compiled within this volume.")
    r_ei.font.name = 'Calibri'
    r_ei.font.size = Pt(11)
    
    table = doc.add_table(rows=len(articles) + 1, cols=4)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    
    headers = ["#", "Article Title", "Domain", "Captured Date"]
    col_widths = [Inches(0.4), Inches(3.2), Inches(1.4), Inches(1.5)]
    
    hdr_cells = table.rows[0].cells
    for i, title_str in enumerate(headers):
        hdr_cells[i].width = col_widths[i]
        set_cell_background(hdr_cells[i], "1F2937")
        p = hdr_cells[i].paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT
        r = p.add_run(title_str)
        r.font.name = 'Arial'
        r.font.bold = True
        r.font.size = Pt(10)
        r.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
        
    for idx, art in enumerate(articles):
        row_cells = table.rows[idx + 1].cells
        bg_color = "F9FAFB" if idx % 2 == 1 else "FFFFFF"
        
        row_values = [
            str(idx + 1),
            art.get('title', 'Untitled Article'),
            art.get('domain', 'Web'),
            art.get('capturedAt', 'Recent')
        ]
        
        for i, val in enumerate(row_values):
            row_cells[i].width = col_widths[i]
            set_cell_background(row_cells[i], bg_color)
            p = row_cells[i].paragraphs[0]
            r = p.add_run(val)
            r.font.name = 'Calibri'
            r.font.size = Pt(9.5)
            r.font.color.rgb = RGBColor(0x1F, 0x29, 0x37)
            
    doc.add_paragraph().paragraph_format.space_after = Pt(24)
    doc.add_page_break()
    
    # ----------------------------------------------------
    # SECTION 4: CHAPTER SECTION BREAKS PER ARTICLE
    # ----------------------------------------------------
    for idx, art in enumerate(articles):
        if idx > 0:
            doc.add_section(docx.enum.section.WD_SECTION.NEW_PAGE)
            
        h_art = doc.add_heading(level=1)
        r_art = h_art.add_run(f"Chapter {idx + 1}: {art.get('title', 'Untitled Article')}")
        r_art.font.name = 'Arial'
        r_art.font.size = Pt(20)
        r_art.font.bold = True
        r_art.font.color.rgb = RGBColor(0x11, 0x18, 0x27)
        
        p_ameta = doc.add_paragraph()
        p_ameta.paragraph_format.space_after = Pt(14)
        meta_str = f"URL: {art.get('url', 'N/A')}  |  Domain: {art.get('domain', 'N/A')}  |  Captured: {art.get('capturedAt', 'N/A')}"
        r_ameta = p_ameta.add_run(meta_str)
        r_ameta.font.name = 'Arial'
        r_ameta.font.size = Pt(9)
        r_ameta.font.italic = True
        r_ameta.font.color.rgb = RGBColor(0x4B, 0x55, 0x63)
        
        content = art.get('content_html') or art.get('content') or art.get('text') or art.get('mainText') or ''
        parse_html_to_docx(doc, content)
        
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    doc.save(output_path)
    return output_path

def compile_articles(input_data: Any, output_path: str, title: Optional[str] = None) -> str:
    """Main wrapper function to compile articles array or json into Master Volume docx."""
    if isinstance(input_data, str):
        if os.path.exists(input_data):
            with open(input_data, "r", encoding="utf-8") as f:
                data = json.load(f)
        else:
            data = json.loads(input_data)
    else:
        data = input_data
        
    if isinstance(data, list):
        articles = data
        doc_title = title or "Website Captures — Master Volume Handbook"
    elif isinstance(data, dict):
        articles = data.get("articles", [data])
        doc_title = title or data.get("title") or "Website Captures — Master Volume Handbook"
    else:
        raise ValueError("Invalid input format for article compiler.")
        
    if not articles:
        raise ValueError("No articles provided to compile.")
        
    return build_master_volume_docx(articles, output_path, title=doc_title)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Master Volume Handbook Compiler")
    parser.add_argument("--input", required=True, help="Path to articles JSON file or raw JSON string")
    parser.add_argument("--output", required=True, help="Output .docx file path")
    parser.add_argument("--title", default=None, help="Handbook Title override")
    
    args = parser.parse_args()
    try:
        out_file = compile_articles(args.input, args.output, title=args.title)
        print(f"SUCCESS: Compiled handbook to {out_file}")
    except Exception as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(1)
