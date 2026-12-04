"""Vector figures used by the lecture PDFs. All dimensions are in points."""
from reportlab.lib.colors import HexColor

INK = HexColor("#142536")
BLUE = HexColor("#185e99")
PALE = HexColor("#eaf3fa")
MUTED = HexColor("#43596d")
LINE = HexColor("#92a5b3")
GREEN = HexColor("#cde7dc")
GRAY = HexColor("#edf1f3")


def label(c, x, y, text, size=17, bold=False, color=INK):
    c.setFillColor(color)
    c.setFont("CourseBold" if bold else "Course", size)
    c.drawString(x, y, text)


def block(c, x, y, width, title, caption, fill=PALE):
    c.setFillColor(fill)
    c.roundRect(x, y, width, 49, 5, fill=1, stroke=0)
    label(c, x + 13, y + 28, title, 15, True)
    label(c, x + 13, y + 8, caption, 14, color=MUTED)


def branch(c, x1, x2, center, upper, lower):
    middle = (x1 + x2) / 2
    c.setLineWidth(2)
    c.setStrokeColor(LINE)
    c.line(x1, center, middle, center)
    c.line(middle, lower, middle, upper)
    for y in (upper, lower):
        c.line(middle, y, x2, y)


def shared_prefix(c):
    branch(c, 296, 366, 69, 106, 32)
    block(c, 21, 44.5, 275, "Prefix [7, 8]", "Owners before finish: A, B")
    block(c, 366, 81.5, 240, "A continues [1, 2]", "Complete suffix block")
    block(c, 366, 7.5, 240, "B continues [1, 3]", "Complete suffix block")
    label(c, 625, 99, "After A ends: idle", 17, color=MUTED)
    label(c, 625, 25, "After A ends: live", 17, True, BLUE)


def worker_time(c):
    start, unit = 122, 72
    for name, y, compute in (("Rank 0", 83, 4), ("Rank 1", 40, 7)):
        label(c, 12, y + 9, name, 17, True)
        pieces = [(0, compute, "compute", PALE), (compute, 7, "wait", GRAY), (7, 9, "sync", GREEN)]
        for left, right, verb, fill in pieces:
            if right > left:
                x, width = start + left * unit, (right - left) * unit
                c.setFillColor(fill)
                c.rect(x, y, width, 31, fill=1, stroke=0)
                label(c, x + 12, y + 9, verb, 15)
    c.setStrokeColor(LINE)
    c.setLineWidth(1)
    c.line(start, 30, start + 9 * unit, 30)
    for tick in (0, 4, 7, 9):
        x = start + tick * unit
        c.line(x, 30, x, 24)
        label(c, x - 3, 6, str(tick), 14, color=MUTED)
    label(c, start + 9 * unit + 18, 6, "ms", 14, color=MUTED)


def completion_tree(c):
    branch(c, 209, 320, 69, 105, 33)
    block(c, 10, 44.5, 199, "Partial attempt", "One object placed")
    block(c, 320, 80.5, 229, "Left bin", "Chosen 1/4 of the time")
    block(c, 320, 8.5, 229, "Right bin", "Chosen 3/4 of the time")
    label(c, 575, 99, "P(finish | left) = 1", 20, True, BLUE)
    label(c, 575, 27, "P(finish | right) = 1/3", 20, True, BLUE)


FIGURES = {"shared-prefix": shared_prefix, "worker-time": worker_time, "completion-tree": completion_tree}


def draw_figure(canvas, name, x, top, width, height):
    canvas.saveState()
    try:
        scale = min(width / 850, height / 138)
        canvas.translate(x + (width - 850 * scale) / 2, top - 138 * scale)
        canvas.scale(scale, scale)
        FIGURES[name](canvas)
    finally:
        canvas.restoreState()
