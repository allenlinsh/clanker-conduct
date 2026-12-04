from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

import reportlab
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Paragraph

from figures import draw_figure


SLIDE = (960, 540)
INK = colors.HexColor("#142536")
MUTED = colors.HexColor("#43596d")
BLUE = colors.HexColor("#185e99")
PALE = colors.HexColor("#eaf3fa")
RULE = colors.HexColor("#c4d3de")
FONTS = Path(reportlab.__file__).parent / "fonts"
for name, filename in [("Course", "Vera.ttf"), ("CourseBold", "VeraBd.ttf")]:
    pdfmetrics.registerFont(TTFont(name, FONTS / filename))

# Symbol ships with PDF readers. Vera covers Latin and the remaining math signs.
SYMBOL_GLYPHS = set("→↔αβγδεζηθικλμνξοπρστυφχψωΓΔΘΛΞΠΣΦΨΩ∇∈")
SUBSCRIPTS = {"₀": "0", "₁": "1", "₂": "2", "ₜ": "t"}


class LayoutError(ValueError):
    """A page cannot fit its content at a legible size."""


def paragraph(text, width, size, *, bold=False, color=INK, leading=1.33):
    font = "CourseBold" if bold else "Course"
    glyphs = pdfmetrics.getFont(font).face.charToGlyph
    parts = []
    for ch in str(text):
        if ch == "\n":
            parts.append("<br/>")
        elif ch in SYMBOL_GLYPHS:
            parts.append(f'<font name="Symbol">{ch}</font>')
        elif ch in SUBSCRIPTS:
            parts.append(f"<sub>{SUBSCRIPTS[ch]}</sub>")
        elif ord(ch) in glyphs or ch.isspace():
            parts.append(escape(ch))
        else:
            raise ValueError(f"Unsupported character {ch!r} in {text!r}")
    style = ParagraphStyle("course", fontName=font, fontSize=size, leading=size * leading,
                           textColor=color, splitLongWords=True, spaceAfter=0)
    item = Paragraph("".join(parts), style)
    _, height = item.wrap(width, 10000)
    return item, height


def write(canvas, x, top, width, value, size, **style):
    item, height = paragraph(value, width, size, **style)
    if canvas is not None:
        item.drawOn(canvas, x, top - height)
    return top - height


def rule(canvas, x, y, width, color=RULE, weight=0.7):
    if canvas is not None:
        canvas.setStrokeColor(color)
        canvas.setLineWidth(weight)
        canvas.line(x, y, x + width, y)


def code_block(canvas, x, top, width, lines, scale):
    if not isinstance(lines, list) or not lines:
        raise ValueError("Code must be a nonempty list of lines.")
    size, pad = 20 * scale, 13 * scale
    line_height = size * 1.34
    bottom = top - 2 * pad - len(lines) * line_height
    for line in lines:
        if not isinstance(line, str) or any(not (" " <= c <= "~") for c in line):
            raise ValueError(f"Use printable ASCII and spaces in code: {line!r}")
        if pdfmetrics.stringWidth(line, "Courier", size) > width - 2 * pad:
            raise LayoutError(f"Code line too wide: {line!r}")
    if canvas is not None:
        canvas.setFillColor(PALE)
        canvas.rect(x, bottom, width, top - bottom, fill=1, stroke=0)
        canvas.setFont("Courier", size)
        canvas.setFillColor(INK)
        for i, line in enumerate(lines):
            canvas.drawString(x + pad, top - pad - size - i * line_height, line)
    return bottom


def table(canvas, x, y, width, rows, size, padding):
    if not rows or not rows[0] or any(len(row) != len(rows[0]) for row in rows):
        raise ValueError("Every table needs a header and equally many cells per row.")
    demand = []
    for col in zip(*rows):
        lengths = [pdfmetrics.stringWidth(str(value), "Course", size) for value in col]
        demand.append(max(max(lengths), 3 * size) ** 0.65)
    widths = [width * n / sum(demand) for n in demand]
    for row_index, row in enumerate(rows):
        header = row_index == 0
        cells = [paragraph(value, w - 2 * padding, size, bold=header,
                           color=BLUE if header else INK, leading=1.25)
                 for value, w in zip(row, widths)]
        height = max(h for _, h in cells) + 1.5 * padding
        if canvas is not None:
            if header:
                canvas.setFillColor(PALE)
                canvas.rect(x, y - height, width, height, stroke=0, fill=1)
            left = x
            for (item, cell_h), w in zip(cells, widths):
                item.drawOn(canvas, left + padding, y - 0.75 * padding - cell_h)
                left += w
        y -= height
        rule(canvas, x, y, width)
    return y


def page_header(canvas, width, height, margin, label, detail, index, total):
    size = 11 if width == SLIDE[0] else 9
    y = height - margin / 1.65
    right = f"{index} / {total}"
    page_width = width - margin * 2
    available = page_width - pdfmetrics.stringWidth(right, "Course", size) - 20
    end = y - 1.33 * size
    if detail is not None:
        end = write(canvas, margin, y, available, f"{label}   /   {detail}", size,
                    bold=True, color=BLUE)
    if canvas is not None:
        canvas.setFillColor(MUTED)
        canvas.setFont("Course", size)
        canvas.drawRightString(width - margin, y - size, right)
    rule(canvas, margin, end - 10, page_width)
    return end - 10


def balance_heading(title, width, size):
    """Balance two-line headings while keeping the author's explicit line breaks."""
    if "\n" in title or pdfmetrics.stringWidth(title, "CourseBold", size) <= width:
        return title
    words = title.split()
    best_title, closest = title, float("inf")
    for i in range(1, len(words)):
        first, second = " ".join(words[:i]), " ".join(words[i:])
        first_width = pdfmetrics.stringWidth(first, "CourseBold", size)
        second_width = pdfmetrics.stringWidth(second, "CourseBold", size)
        difference = abs(first_width - second_width)
        if max(first_width, second_width) <= width and difference < closest:
            best_title, closest = f"{first}\n{second}", difference
    return best_title


def heading_page(canvas, title, subtitle, kicker, deck, label, index, total, scale):
    w, h = SLIDE
    margin, width = 55, w - 110
    if canvas is not None:
        canvas.setFillColor(PALE)
        canvas.rect(0, 0, w, h, stroke=0, fill=1)
    page_header(canvas, w, h, margin, label, deck if index > 1 else None, index, total)
    write(canvas, margin, 330, width, kicker, 15, color=BLUE, bold=True)
    size = 44 * scale
    y = write(canvas, margin, 296, width, balance_heading(title, width, size), size,
              bold=True, leading=1.12)
    if subtitle:
        y = write(canvas, margin, y - 22, width, subtitle, 20 * scale, color=MUTED)
    if y < 40:
        raise LayoutError(f"Heading {title!r} extends below the available area.")


def lecture_page(canvas, record, deck, label, index, total, scale):
    w, h = SLIDE
    x, width = 55, w - 110
    top = page_header(canvas, w, h, x, label, deck, index, total)
    y = write(canvas, x, top - 25, width, record["title"], 36 * scale, bold=True, leading=1.12)
    y -= 22 * scale
    if sum(key in record for key in ("figure", "table", "code", "image")) > 1:
        raise ValueError("Choose one table, figure, code block or image per slide.")
    limit = 24
    if record.get("takeaway"):
        item, height = paragraph(record["takeaway"], width - 20, 19 * scale, color=BLUE)
        limit = 32 + height + 13
    for key in ("body", "table", "code", "figure", "image"):
        if record.get(key):
            if key == "body":
                y = write(canvas, x, y, width, record[key], 22 * scale)
            elif key == "table":
                y = table(canvas, x, y, width, record[key], 18 * scale, 11 * scale)
            elif key == "code":
                y = code_block(canvas, x, y, width, record[key], scale)
            elif key == "image":
                available = y - limit - 20 * scale
                if available < 120 * scale:
                    raise LayoutError(f"{record['title']!r} needs more space for the image.")
                iw, ih = record[key].getSize()
                factor = min(width / iw, available / ih)
                iw, ih = iw * factor, ih * factor
                y -= ih
                if canvas is not None:
                    canvas.drawImage(record[key], x + (width - iw) / 2, y, iw, ih, mask="auto")
            else:
                figure_height = 138 * scale
                if canvas is not None:
                    draw_figure(canvas, record[key], x, y, width, figure_height)
                y -= figure_height
            y -= 19 * scale

    if record.get("takeaway"):
        if canvas is not None:
            canvas.setFillColor(BLUE)
            canvas.rect(x, 32, 3, height, stroke=0, fill=1)
            item.drawOn(canvas, x + 17, 32)
    if y < limit:
        raise LayoutError(f"{record['title']!r} extends below the available area.")


def fit_slide(canvas, page, *args):
    for scale in (1.0, 0.94, 0.88, 0.82):
        try:
            page(None, *args, scale)
        except LayoutError:
            if scale == 0.82:
                raise
        else:
            page(canvas, *args, scale)
            canvas.showPage()
            return


def validate_outline(record, pages):
    if not pages:
        raise ValueError("Give the deck at least one content slide.")
    if "subtitle" in record and not (isinstance(record["subtitle"], str) and record["subtitle"].strip()):
        raise ValueError("The deck subtitle must contain text.")
    for i, page in enumerate(pages):
        if "section" not in page:
            continue
        if page.keys() - {"section", "subtitle"}:
            raise ValueError("A section divider accepts only section and subtitle.")
        if not all(isinstance(value, str) and value.strip() for value in page.values()):
            raise ValueError("Section titles and subtitles must contain text.")
        if i == 0 or i == len(pages) - 1 or "section" in pages[i-1]:
            raise ValueError("Place each section divider between two content slides.")


def render_lecture(record, label, source_dir):
    deck = record["title"]
    slides = record["slides"]
    validate_outline(record, slides)
    total = len(slides) + 1
    stream = BytesIO()
    canvas = Canvas(stream, pagesize=SLIDE, pageCompression=1, invariant=1)
    canvas.setTitle(f"{label} | {deck}")
    canvas.setAuthor(record.get("author", ""))
    fit_slide(canvas, heading_page, deck, record.get("subtitle"), label, deck, label, 1, total)
    section_number = 1
    for i, slide in enumerate(slides, 2):
        if "section" in slide:
            section_number += 1
            fit_slide(canvas, heading_page, slide["section"], slide.get("subtitle"),
                      f"Section {section_number}", deck, label, i, total)
            continue
        if "image" in slide:
            path = Path(slide["image"])
            if path.is_absolute() or path.suffix.lower() not in {".png", ".jpg", ".jpeg"}:
                raise ValueError(f"Slide {i}: choose a PNG or JPEG path relative to the JSON.")
            file = source_dir / path
            if not file.is_file():
                raise ValueError(f"Slide {i}: image file missing: {file}")
            slide = {**slide, "image": ImageReader(str(file))}
        fit_slide(canvas, lecture_page, slide, deck, label, i, total)
    canvas.save()
    return stream.getvalue()
