"""Draws the README's demo, docs/demo.gif: python3 tools/demo_gif.py [OUT.gif]

An illustration, not a screen recording: a terminal with a coding agent on the left, the Teams
channel on your phone on the right, and what the bridge does between them. Needs Pillow, and the
DejaVu and Noto Color Emoji fonts.
"""
import os
import sys

from PIL import Image, ImageDraw, ImageFont

W, H = 960, 540
FONTS = "/usr/share/fonts"
SANS = os.path.join(FONTS, "dejavu-sans-fonts", "DejaVuSans.ttf")
BOLD = os.path.join(FONTS, "dejavu-sans-fonts", "DejaVuSans-Bold.ttf")
MONO = os.path.join(FONTS, "dejavu-sans-mono-fonts", "DejaVuSansMono.ttf")
EMOJI = os.path.join(FONTS, "google-noto-emoji", "NotoColorEmoji.ttf")
EMOJIS = "🤖👀📲⏳⚙️💤🖥️▶️✅"

BG, TERM, PHONE, CARD = (246, 247, 249), (30, 32, 38), (255, 255, 255), (243, 242, 251)
INK, DIM, ACCENT, GREEN, LINK = (36, 36, 36), (110, 110, 120), (98, 100, 167), (120, 200, 120), (70, 90, 200)

_fonts, _emoji = {}, {}


def font(path, size):
    if (path, size) not in _fonts:
        _fonts[path, size] = ImageFont.truetype(path, size)
    return _fonts[path, size]


def emoji(ch, size):
    """A color emoji, size px high (the font has one size, 109 px: drawn there, then scaled)."""
    if (ch, size) not in _emoji:
        im = Image.new("RGBA", (136, 128), (0, 0, 0, 0))
        ImageDraw.Draw(im).text((0, 0), ch, font=font(EMOJI, 109), embedded_color=True)
        im = im.crop(im.getbbox())
        _emoji[ch, size] = im.resize((max(1, im.width * size // im.height), size), Image.LANCZOS)
    return _emoji[ch, size]


def runs(text):
    """text in runs of plain text and single emojis (with a variation selector, if any)."""
    out, i = [], 0
    while i < len(text):
        ch = text[i]
        if ch in EMOJIS and ch != "️":
            j = i + 1 + (text[i + 1:i + 2] == "️")
            out.append((True, text[i:j]))
            i = j
        else:
            j = i
            while j < len(text) and text[j] not in EMOJIS:
                j += 1
            out.append((False, text[i:j]))
            i = j
    return out


def text(im, xy, s, f, fill, size=None):
    """Draw s with emojis at xy; returns the x after it."""
    d, (x, y) = ImageDraw.Draw(im), xy
    size = size or f.size
    for is_emoji, part in runs(s):
        if is_emoji:
            e = emoji(part.rstrip("️"), size)
            im.paste(e, (int(x), int(y + 1)), e)
            x += e.width + 3
        else:
            d.text((x, y), part, font=f, fill=fill)
            x += d.textlength(part, font=f)
    return x


# ---------------------------------------------------------------- the story

TERMINAL = [  # (from step, line, color)
    (0, "~/proj $ claude", DIM),
    (0, "> fix the flaky test in test_io.py", (230, 230, 230)),
    (0, "● Fixed the race in test_io.py; all 212 tests pass.", (220, 220, 220)),
    (0, "> /away", (230, 230, 230)),
    (0, "  away: this session's posts go to Teams", GREEN),
    (3, "Stop hook feedback: also run the benchmarks", (240, 200, 120)),
    (3, "● Running benchmarks ...", (220, 220, 220)),
    (4, "● Benchmarks: read +3%, write unchanged.", (220, 220, 220)),
]

POSTS = [  # (from step, author, heading, lines, reaction-from step)
    (1, "Workflows", "[claude host · proj · cc-1a2b3c4d]", ["🤖 Claude finished its turn", "Fixed the race in test_io.py;", "all 212 tests pass."], None),
    (2, "You", None, ["also run the benchmarks"], 3),
    (4, "Workflows", "[claude host · proj · cc-1a2b3c4d]", ["🤖 Claude finished its turn", "Benchmarks: read +3%,", "write unchanged."], None),
]

SESSIONS = ["🖥️ host", "⏳ Waiting for you", ("proj", " · cc-1a2b3c4d (away)"), "⚙️ Working",
            ("api", " · cc-77e0c2aa (away)"), "💤 Ended", ("docs", " · cc-04b1f9e3")]  # (link, the rest)

CAPTIONS = [
    "Claude works in your terminal. You type /away and leave.",
    "When its turn ends, the answer comes to your phone, in the session's own thread.",
    "You reply in the thread ...",
    "... 👀 shows it arrived: Claude gets it, as if typed at its terminal.",
    "Its answer comes back to the same thread.",
    "/sessions in the channel: every machine lists its sessions, each a link to its thread.",
]


def frame(step):
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    # the terminal
    d.rounded_rectangle((24, 24, 560, 470), 10, fill=TERM)
    for i, c in enumerate([(255, 95, 86), (255, 189, 46), (39, 201, 63)]):
        d.ellipse((40 + i * 18, 38, 52 + i * 18, 50), fill=c)
    y = 70
    for since, line, color in TERMINAL:
        if step >= since:
            d.text((44, y), line, font=font(MONO, 14), fill=color)
            y += 26
    # the phone
    d.rounded_rectangle((600, 14, 936, 480), 28, fill=(20, 20, 24))
    d.rounded_rectangle((610, 26, 926, 468), 20, fill=PHONE)
    d.rectangle((610, 46, 926, 84), fill=ACCENT)
    text(im, (626, 55), "# bridge", font(BOLD, 15), (255, 255, 255))
    y = 96
    if step < 5:
        for since, who, head, lines, seen in POSTS:
            if step < since:
                continue
            h = 26 + 20 * len(lines) + (18 if head else 0)
            d.rounded_rectangle((620, y, 916, y + h), 8, fill=CARD if who != "You" else (232, 235, 250))
            text(im, (632, y + 6), who, font(BOLD, 12), DIM)
            yy = y + 24
            if head:
                text(im, (632, yy), head, font(SANS, 10), DIM)
                yy += 18
            for k, line in enumerate(lines):
                text(im, (632, yy), line, font(BOLD if k == 0 and head else SANS, 13), INK, 15)
                yy += 20
            if seen is not None and step >= seen:
                d.rounded_rectangle((860, y + h - 12, 906, y + h + 12), 12, fill=(255, 255, 255), outline=(210, 210, 220))
                e = emoji("👀", 16)
                im.paste(e, (874, y + h - 8), e)
            y += h + 14
    else:
        d.rounded_rectangle((620, y, 916, y + 50), 8, fill=(232, 235, 250))
        text(im, (632, y + 6), "You", font(BOLD, 12), DIM)
        text(im, (632, y + 24), "/sessions", font(SANS, 13), INK)
        y += 64
        d.rounded_rectangle((620, y, 916, y + 26 + 22 * len(SESSIONS)), 8, fill=CARD)
        yy = y + 12
        for line in SESSIONS:
            if isinstance(line, tuple):
                x = text(im, (644, yy), "• ", font(SANS, 13), INK)
                end = text(im, (x, yy), line[0], font(SANS, 13), LINK)
                d.line((x, yy + 17, end, yy + 17), fill=LINK)
                text(im, (end, yy), line[1], font(SANS, 13), DIM)
            else:
                text(im, (632, yy), line, font(BOLD, 13), INK, 15)
            yy += 22
    # the caption
    d.rounded_rectangle((24, 490, 936, 526), 8, fill=(255, 255, 255))
    text(im, (40, 499), CAPTIONS[step], font(SANS, 15), INK, 17)
    return im


def main(out):
    frames = [frame(s) for s in range(len(CAPTIONS))]
    frames = [f.convert("P", palette=Image.ADAPTIVE, colors=128) for f in frames]
    frames[0].save(out, save_all=True, append_images=frames[1:], duration=[3200, 3200, 2200, 3200, 3200, 4200],
                   loop=0, optimize=True, disposal=1)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs", "demo.gif"))
