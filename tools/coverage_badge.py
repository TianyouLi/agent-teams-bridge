"""Writes the README's coverage badge, an SVG: python3 tools/coverage_badge.py PERCENT OUT.svg

CI runs it after the tests and puts the badge on the `badges` branch (see .github/workflows/test.yml).
"""
import sys


def color(percent):
    return "#2da44e" if percent >= 90 else "#57a33a" if percent >= 80 else "#d4a72c" if percent >= 60 else "#cf222e"


def badge(percent):
    label, value = "coverage", "%d%%" % round(percent)
    lw, vw = 62, 12 + 7 * len(value)  # widths for 11px Verdana, as other badges have it
    w = lw + vw
    return """<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="20" role="img" aria-label="{label}: {value}">
<title>{label}: {value}</title>
<clipPath id="r"><rect width="{w}" height="20" rx="3" fill="#fff"/></clipPath>
<g clip-path="url(#r)"><rect width="{lw}" height="20" fill="#555"/><rect x="{lw}" width="{vw}" height="20" fill="{color}"/></g>
<g fill="#fff" text-anchor="middle" font-family="Verdana,Geneva,DejaVu Sans,sans-serif" font-size="11">
<text x="{lx}" y="14">{label}</text><text x="{vx}" y="14">{value}</text></g>
</svg>
""".format(w=w, lw=lw, vw=vw, lx=lw / 2, vx=lw + vw / 2, label=label, value=value, color=color(percent))


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    with open(sys.argv[2], "w", encoding="utf-8") as f:
        f.write(badge(float(sys.argv[1])))
