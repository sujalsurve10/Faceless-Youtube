"""The video's look: an editorial "hero" page in 9:16.

Light background, a small spaced kicker line, a big serif headline (the story's name) with a second line
in an accent colour (the current scene's headline), the pictures in an arched card with a soft offset
shadow, a round badge, and a white card holding the spoken captions.

Shapes are drawn with Pillow (`Composer`); all Hindi text is ASS subtitles (`ass_styles` / `ass_events`)
so libass shapes the Devanagari correctly. Colours and wording come from channels.json -> layout.hero.
"""
from PIL import Image, ImageDraw, ImageFilter

from .common import H, W

DEFAULT = {
    "background": "#FBF8EC",
    "ink": "#1F4D33",          # headline and caption colour
    "accent": "#E09A2B",       # second headline line and first caption word
    "muted": "#6B7A3A",        # kicker text
    "shadow": "#E4E8CC",       # offset shape behind the picture
    "badge": "#F2C766",
    "kicker": "भारत का इतिहास · अनसुनी कहानियाँ",
    "badge_small": "सच्ची कहानी",
    "badge_big": "भारत का गौरव",
    "quote_kicker": "कहानी सुनिए",
    "font": "Noto Serif Devanagari",
    "kicker_font": "Mukta",
    "caption_size": 100,
}

# geometry (1080 x 1920)
CARD = (90, 640, 1010, 1830)
BADGE = (900, 700, 150)          # centre x, centre y, radius
QUOTE = (280, 1450, 1030, 1800)  # white caption card overlapping the picture's lower part


def settings(channel):
    s = dict(DEFAULT)
    s.update(channel.get("layout", {}).get("hero", {}))
    return s


def card_size():
    x0, y0, x1, y1 = CARD
    return x1 - x0, y1 - y0


def _rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _arch_mask(w, h, scale=2):
    """Tall card with an arched top and rounded bottom corners (drawn at 2x for smooth edges)."""
    W2, H2 = w * scale, h * scale
    m = Image.new("L", (W2, H2), 0)
    d = ImageDraw.Draw(m)
    arch_h = int(W2 * 0.82)
    d.ellipse((0, 0, W2 - 1, arch_h), fill=255)
    d.rectangle((0, arch_h // 2, W2 - 1, H2 - 1), fill=255)
    rounded = Image.new("L", (W2, H2), 0)
    ImageDraw.Draw(rounded).rounded_rectangle((0, 0, W2 - 1, H2 - 1), 110 * scale, fill=255)
    m = Image.composite(m, Image.new("L", (W2, H2), 0), rounded)
    return m.resize((w, h), Image.LANCZOS)


class Composer:
    """Puts a picture (already cropped to the card size) into the page; static layers are built once."""

    def __init__(self, channel):
        s = settings(channel)
        x0, y0, x1, y1 = CARD
        self.pos = (x0, y0)
        self.mask = _arch_mask(x1 - x0, y1 - y0)
        canvas = Image.new("RGB", (W, H), _rgb(s["background"]))
        canvas.paste(Image.new("RGB", self.mask.size, _rgb(s["shadow"])), (x0 + 26, y0 + 30), self.mask)
        self.canvas = canvas
        over = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        qx0, qy0, qx1, qy1 = QUOTE
        ImageDraw.Draw(sh).rounded_rectangle((qx0 + 6, qy0 + 14, qx1 + 6, qy1 + 14), 40, fill=(30, 40, 20, 70))
        over.alpha_composite(sh.filter(ImageFilter.GaussianBlur(18)))
        d = ImageDraw.Draw(over)
        d.rounded_rectangle(QUOTE, 40, fill=(255, 255, 255, 255))
        cx, cy, r = BADGE
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=_rgb(s["badge"]) + (255,))
        # only the region the overlay touches needs compositing each frame
        self.over_box = over.getbbox()
        self.over = over.crop(self.over_box)

    def compose(self, picture):
        frame = self.canvas.copy()
        frame.paste(picture, self.pos, self.mask)
        region = frame.crop(self.over_box).convert("RGBA")
        region.alpha_composite(self.over)
        frame.paste(region.convert("RGB"), self.over_box[:2])
        return frame.tobytes()


def ass_styles(channel):
    from .captions import ass_color

    s = settings(channel)
    ink, accent, muted = ass_color(s["ink"]), ass_color(s["accent"]), ass_color(s["muted"])
    f, kf = s["font"], s["kicker_font"]
    row = "0,0,0,100,100,{sp},0,1,0,0,{an},{ml},{mr},{mv},1"
    return [
        f"Style: HKicker,{kf},56,{muted},{muted},&H00000000,&H00000000,-1," + row.format(sp=1, an=7, ml=70, mr=70, mv=100),
        f"Style: HHead,{f},196,{ink},{ink},&H00000000,&H00000000,-1," + row.format(sp=0, an=7, ml=62, mr=60, mv=140),
        f"Style: HAccent,{f},120,{accent},{accent},&H00000000,&H00000000,-1," + row.format(sp=0, an=7, ml=66, mr=60, mv=405),
        f"Style: HBadgeS,{kf},50,{ink},{ink},&H00000000,&H00000000,-1," + row.format(sp=0, an=5, ml=0, mr=0, mv=0),
        f"Style: HBadgeB,{f},74,{ink},{ink},&H00000000,&H00000000,-1," + row.format(sp=0, an=5, ml=0, mr=0, mv=0),
        f"Style: HQuoteK,{kf},44,{muted},{muted},&H00000000,&H00000000,-1," + row.format(sp=0, an=7, ml=0, mr=0, mv=0),
        f"Style: HCap,{f},{s['caption_size']},{ink},{ink},&H00000000,&H00000000,-1," + row.format(sp=0, an=7, ml=QUOTE[0] + 46, mr=W - QUOTE[2] + 40, mv=0),
    ]


def ass_static_events(channel, headline, end, ts, clean):
    s = settings(channel)
    _current_font[0] = s["font"]
    t0, t1 = ts(0), ts(end)
    cx, cy, _ = BADGE
    qx0, qy0, _, _ = QUOTE
    lines = [
        f"Dialogue: 3,{t0},{t1},HKicker,,0,0,0,,{clean(s['kicker'])}",
        f"Dialogue: 3,{t0},{t1},HHead,,0,0,0,,{{\\fs{headline_size(headline)}}}{clean(headline)}",
        f"Dialogue: 4,{t0},{t1},HBadgeS,,0,0,0,,{{\\pos({cx},{cy - 44})}}{clean(s['badge_small'])}",
        f"Dialogue: 4,{t0},{t1},HBadgeB,,0,0,0,,{{\\pos({cx},{cy + 26})}}{clean(s['badge_big'])}",
        f"Dialogue: 4,{t0},{t1},HQuoteK,,0,0,0,,{{\\pos({qx0 + 46},{qy0 + 36})}}{clean(s['quote_kicker'])}",
    ]
    return lines


FONT_FILES = {
    "Noto Sans Devanagari": "NotoSansDevanagari-Variable.ttf",
    "Noto Serif Devanagari": "NotoSerifDevanagari-Variable.ttf",
    "Baloo 2": "Baloo2-Variable.ttf",
    "Mukta": "Mukta-Bold.ttf",
    "Rozha One": "RozhaOne-Regular.ttf",
}


def fit_size(text, family, max_width=950, max_size=300):
    """Largest font size (<= max_size) at which `text` fits on one line of max_width pixels."""
    import os

    from PIL import ImageFont

    from .common import FONTS_DIR

    path = os.path.join(FONTS_DIR, FONT_FILES.get(family, "NotoSansDevanagari-Variable.ttf"))
    try:
        width = ImageFont.truetype(path, 100).getlength(text)
    except Exception:
        width = 23 * len(text)
    # Pillow measures unshaped glyphs, which comes out about 25% wider than the shaped text libass draws
    return int(max(60, min(max_size, 100 * max_width / max(width, 1) * 1.22)))


_current_font = ["Noto Serif Devanagari"]


def headline_size(text):
    return fit_size(text, _current_font[0], 950, 300)


def accent_top(headline):
    return 140 + int(headline_size(headline) * 1.15)


def caption_pos():
    qx0, qy0, _, _ = QUOTE
    return qx0 + 46, qy0 + 205
