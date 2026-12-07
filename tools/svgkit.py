"""Small helpers for drawing the diagrams in docs/ as SVG (standard library only)."""
import html, os, textwrap
W, H = 1500, 2010
out = []
def esc(t): return html.escape(t, quote=False)
def box(x, y, w, h, fill, stroke, rx=10, dash=False, sw=1.5):
    out.append('<rect x="%d" y="%d" width="%d" height="%d" rx="%d" fill="%s" stroke="%s" stroke-width="%s"%s/>'
               % (x, y, w, h, rx, fill, stroke, sw, ' stroke-dasharray="6 4"' if dash else ''))
def text(x, y, lines, size=12, weight="normal", color="#222", anchor="start", width=None, lh=None, italic=False):
    if isinstance(lines, str): lines = [lines]
    if width:
        wrapped = []
        for l in lines:
            wrapped += textwrap.wrap(l, width) or [""]
        lines = wrapped
    lh = lh or size * 1.35
    for i, l in enumerate(lines):
        out.append('<text x="%d" y="%.1f" font-size="%d" font-weight="%s" fill="%s" text-anchor="%s"%s>%s</text>'
                   % (x, y + i * lh, size, weight, color, anchor, ' font-style="italic"' if italic else '', esc(l)))
    return y + len(lines) * lh
def card(x, y, w, h, title, body, fill="#fff", stroke="#888", tsize=13, bsize=11.5, width=None, code=None):
    box(x, y, w, h, fill, stroke)
    yy = text(x + 10, y + 20, title, tsize, "bold")
    if code:
        yy = text(x + 10, yy + 2, code, 10.5, color="#555")
    text(x + 10, yy + 4, body, bsize, width=width or int(w / 6.3), color="#333")
def arrow(points, color="#444", dash=False, both=False, sw=1.8):
    d = "M %d %d " % points[0] + " ".join("L %d %d" % p for p in points[1:])
    out.append('<path d="%s" fill="none" stroke="%s" stroke-width="%s"%s marker-end="url(#a_%s)"%s/>'
               % (d, color, sw, ' stroke-dasharray="5 4"' if dash else '', color.strip("#"),
                  ' marker-start="url(#s_%s)"' % color.strip("#") if both else ''))
def num(x, y, n, color="#1f6feb"):
    out.append('<circle cx="%d" cy="%d" r="11" fill="%s"/>' % (x, y, color))
    out.append('<text x="%d" y="%d" font-size="12" font-weight="bold" fill="#fff" text-anchor="middle">%s</text>' % (x, y + 4, n))
def label(x, y, n, lines, width=30, color="#1f6feb"):
    num(x, y, n, color)
    text(x + 16, y + 4, lines, 11, color="#1b3a6b", width=width)

COLORS = ["#444", "#1f6feb", "#cf222e", "#2da44e", "#8250df"]


def start(w, h):
    defs = "".join('<marker id="a_%s" markerWidth="10" markerHeight="8" refX="9" refY="4" orient="auto"><path d="M0,0 L10,4 L0,8 z" fill="%s"/></marker>'
                   '<marker id="s_%s" markerWidth="10" markerHeight="8" refX="1" refY="4" orient="auto"><path d="M10,0 L0,4 L10,8 z" fill="%s"/></marker>'
                   % (c.strip("#"), c, c.strip("#"), c) for c in COLORS)
    out.append('<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d" font-family="Noto Sans, DejaVu Sans, Helvetica, Arial, sans-serif"><defs>%s</defs>' % (w, h, w, h, defs))
    out.append('<rect width="100%" height="100%" fill="#ffffff"/>')


def save(name):
    out.append("</svg>")
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "docs", name)
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(out))
    del out[:]
