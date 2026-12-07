import io
import re
from datetime import datetime
from typing import Any, Dict, List
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import HRFlowable, Paragraph, SimpleDocTemplate, Spacer

from services.exceptions import ProcessingError


def format_duration(seconds: Any) -> str:
    """Format seconds into MM:SS or H:MM:SS string."""
    try:
        total = int(round(float(seconds)))
    except (TypeError, ValueError):
        return "Unknown"
    if total <= 0:
        return "Unknown"
    hours, rem = divmod(total, 3600)
    mins, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours}:{mins:02d}:{secs:02d}"
    return f"{mins}:{secs:02d}"


def build_safe_download_basename(title: str) -> str:
    """Create a filesystem-safe download filename stem."""
    cleaned = re.sub(r"[^A-Za-z0-9._ -]+", "", title or "videomind_summary").strip()
    cleaned = re.sub(r"\s+", "_", cleaned)[:64].strip("_.")
    return cleaned or "videomind_summary"


def generate_txt_bytes(video_meta: Dict[str, Any], summary_data: Dict[str, Any]) -> bytes:
    """Render the video summary as clean UTF-8 plain text."""
    try:
        title = video_meta.get("title") or video_meta.get("filename") or "Untitled Video"
        source = "YouTube Video" if video_meta.get("source_type") == "youtube" else "Uploaded Video"
        duration_str = format_duration(video_meta.get("duration_seconds"))
        generated_str = datetime.now().strftime("%Y-%m-%d %H:%M")

        lines: List[str] = [
            "============================================================",
            "VIDEOMIND AI — Less Watching. More Understanding.",
            "============================================================",
            f"Title:    {title}",
            f"Source:   {source}",
            f"Duration: {duration_str}",
            f"Exported: {generated_str}",
            "------------------------------------------------------------",
            "",
        ]

        sections = summary_data.get("sections") or []
        if sections:
            for idx, sec in enumerate(sections, start=1):
                lines.append(f"{idx}. {sec.get('title', 'Section').upper()}")
                lines.append("-" * 40)
                lines.append((sec.get("content") or "").strip())
                lines.append("")
        else:
            lines.append((summary_data.get("full_text") or "").strip())

        return "\n".join(lines).encode("utf-8")
    except Exception as exc:
        raise ProcessingError("Failed to generate TXT export.") from exc


def _markdown_inline_to_reportlab(text: str) -> str:
    """Escape XML entities and convert basic **bold** markdown to <b>bold</b>."""
    escaped = escape(text)
    return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", escaped)


def generate_pdf_bytes(video_meta: Dict[str, Any], summary_data: Dict[str, Any]) -> bytes:
    """Generate a professionally styled editorial PDF using ReportLab."""
    try:
        buffer = io.BytesIO()
        doc = SimpleDocTemplate(
            buffer,
            pagesize=LETTER,
            leftMargin=0.8 * inch,
            rightMargin=0.8 * inch,
            topMargin=0.75 * inch,
            bottomMargin=0.75 * inch,
            title="VideoMind AI Summary",
            author="VideoMind AI",
        )

        rose_primary = colors.HexColor("#CB7087")
        text_main = colors.HexColor("#38252D")
        text_muted = colors.HexColor("#6E5962")
        border_blush = colors.HexColor("#E8D6DC")

        base_styles = getSampleStyleSheet()
        brand_style = ParagraphStyle(
            "BrandHeader",
            parent=base_styles["Normal"],
            fontName="Helvetica-Bold",
            fontSize=10,
            textColor=rose_primary,
            spaceAfter=4,
            letterSpacing=1.2,
        )
        title_style = ParagraphStyle(
            "DocTitle",
            parent=base_styles["Heading1"],
            fontName="Helvetica-Bold",
            fontSize=20,
            leading=25,
            textColor=text_main,
            spaceAfter=6,
        )
        meta_style = ParagraphStyle(
            "DocMeta",
            parent=base_styles["Normal"],
            fontName="Helvetica",
            fontSize=9.5,
            leading=14,
            textColor=text_muted,
            spaceAfter=12,
        )
        section_heading_style = ParagraphStyle(
            "SectionHeading",
            parent=base_styles["Heading2"],
            fontName="Helvetica-Bold",
            fontSize=13,
            leading=17,
            textColor=rose_primary,
            spaceBefore=12,
            spaceAfter=5,
        )
        body_style = ParagraphStyle(
            "BodyTextVM",
            parent=base_styles["Normal"],
            fontName="Helvetica",
            fontSize=10.5,
            leading=15.5,
            textColor=text_main,
            spaceAfter=6,
        )
        bullet_style = ParagraphStyle(
            "BulletVM",
            parent=body_style,
            leftIndent=16,
            firstLineIndent=-10,
            spaceAfter=4,
        )

        title = video_meta.get("title") or video_meta.get("filename") or "Untitled Video"
        source = "YouTube Video" if video_meta.get("source_type") == "youtube" else "Uploaded Video"
        duration_str = format_duration(video_meta.get("duration_seconds"))
        generated_str = datetime.now().strftime("%B %d, %Y at %H:%M")

        story = [
            Paragraph("VIDEOMIND AI  •  LESS WATCHING. MORE UNDERSTANDING.", brand_style),
            Paragraph(escape(title), title_style),
            Paragraph(
                f"Source: {escape(source)} &nbsp;|&nbsp; Duration: {escape(duration_str)} &nbsp;|&nbsp; Generated: {escape(generated_str)}",
                meta_style,
            ),
            HRFlowable(width="100%", thickness=1, color=border_blush, spaceAfter=10),
        ]

        sections = summary_data.get("sections") or [
            {"title": "Summary", "content": summary_data.get("full_text") or ""}
        ]

        for sec in sections:
            sec_title = sec.get("title") or "Section"
            sec_content = (sec.get("content") or "").strip()
            story.append(Paragraph(escape(sec_title), section_heading_style))

            for raw_line in sec_content.splitlines():
                line = raw_line.strip()
                if not line:
                    story.append(Spacer(1, 4))
                    continue
                if line.startswith(("- ", "• ", "* ")):
                    clean_bullet = line[2:].strip()
                    story.append(Paragraph(f"&bull;&nbsp; {_markdown_inline_to_reportlab(clean_bullet)}", bullet_style))
                else:
                    story.append(Paragraph(_markdown_inline_to_reportlab(line), body_style))

        def draw_footer(canvas, doc_obj):
            canvas.saveState()
            canvas.setFont("Helvetica", 8.5)
            canvas.setFillColor(text_muted)
            canvas.drawString(0.8 * inch, 0.45 * inch, "Generated locally with VideoMind AI")
            canvas.drawRightString(LETTER[0] - 0.8 * inch, 0.45 * inch, f"Page {doc_obj.page}")
            canvas.restoreState()

        doc.build(story, onFirstPage=draw_footer, onLaterPages=draw_footer)
        return buffer.getvalue()
    except Exception as exc:
        raise ProcessingError("Failed to generate PDF export.") from exc
