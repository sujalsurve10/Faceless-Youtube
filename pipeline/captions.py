"""Burned-in Hindi captions as an ASS subtitle file (rendered by ffmpeg/libass, which shapes Devanagari correctly).

Two layers:
- the scene's short headline (scene.caption) in a box near the top
- word-by-word subtitles in chunks of a few words, with the word being spoken highlighted
"""
from .common import H, W


def ass_color(hex_color, alpha=0):
    h = hex_color.lstrip("#")
    r, g, b = h[0:2], h[2:4], h[4:6]
    return f"&H{alpha:02X}{b}{g}{r}".upper()


def ts(sec):
    sec = max(0.0, sec)
    h = int(sec // 3600)
    m = int(sec % 3600 // 60)
    s = sec % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def clean(text):
    return text.replace("{", "(").replace("}", ")").replace("\\", " ").replace("\n", " ").strip()


def chunk_words(words, max_words=3, max_chars=15):
    chunks, cur = [], []
    for w in words:
        if cur and (len(cur) >= max_words or sum(len(x["text"]) for x in cur) + len(w["text"]) > max_chars):
            chunks.append(cur)
            cur = []
        cur.append(w)
    if cur:
        chunks.append(cur)
    return chunks


def build_ass_hero(scenes, channel, path, speed=1.0, label=""):
    """Captions for the hero layout: story name as the headline, each scene's headline as the accent line,
    and the spoken words as short phrases inside the white card (first word in the accent colour)."""
    from . import hero

    hs = hero.settings(channel)
    ink, accent = ass_color(hs["ink"]), ass_color(hs["accent"])
    lines = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {W}", f"PlayResY: {H}", "WrapStyle: 0",
        "ScaledBorderAndShadow: yes", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
        "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        *hero.ass_styles(channel),
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    total = (scenes[-1]["start"] + scenes[-1]["duration"]) / speed if scenes else 0
    lines += hero.ass_static_events(channel, label, total, ts, clean)
    cx, cy = hero.caption_pos()
    for sc in scenes:
        s0 = sc["start"] / speed
        s1 = (sc["start"] + sc["duration"]) / speed
        if sc.get("caption"):
            cap = clean(sc["caption"])
            fs = hero.fit_size(cap, hs["font"], 950, 170)
            lines.append(f"Dialogue: 3,{ts(s0)},{ts(s1)},HAccent,,0,0,{hero.accent_top(label)},,{{\\fs{fs}\\fad(150,0)}}{cap}")
        chunks = chunk_words(sc["words"], max_words=5, max_chars=23)
        for ci, chunk in enumerate(chunks):
            c_end = chunks[ci + 1][0]["start"] if ci + 1 < len(chunks) else sc["duration"] - 0.05
            words = [clean(w["text"]) for w in chunk]
            text = f"{{\\c{accent}}}{words[0]}{{\\c{ink}}}"
            if len(words) > 1:
                text += "\\h" + " ".join(words[1:])
            a = (sc["start"] + chunk[0]["start"]) / speed
            b = min((sc["start"] + max(c_end, chunk[-1]["end"])) / speed, s1)
            lines.append(f"Dialogue: 5,{ts(a)},{ts(b)},HCap,,0,0,0,,{{\\an4\\pos({cx},{cy})\\fad(100,0)}}{text}")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return path


def build_ass(scenes, style, path, speed=1.0, label="", geom=None):
    """scenes: list of {'start': sec, 'duration': sec, 'words': [{'text','start','end'}]} (times in the original
    narration clock; `speed` > 1 means the audio was sped up by that factor).

    Layout (matches the card style): the story's name in bold capitals-style text above the picture card, and
    short phrases under the card, the first word of each phrase bigger and in the channel's accent colour."""
    font = style.get("font", "Noto Serif Devanagari")
    title_font = style.get("title_font", "Mukta")
    bold = -1 if style.get("bold", True) else 0
    primary = ass_color(style.get("color", "#FFFFFF"))
    accent = ass_color(style.get("highlight", "#E50914"))
    stroke = ass_color(style.get("stroke", "#000000"))
    size = int(style.get("size", 92))
    x0, y0, cw, ch, _ = geom or (40, 450, 1000, 1016, 56)
    title_v = max(y0 - 190, 40)
    caption_v = y0 + ch + 20

    lines = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {W}", f"PlayResY: {H}", "WrapStyle: 0",
        "ScaledBorderAndShadow: yes", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
        "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Title,{title_font},124,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,-1,0,0,0,100,100,2,0,1,0,0,8,60,60,{title_v},1",
        f"Style: Cap,{font},{size},{primary},{primary},{stroke},&H00000000,{bold},0,0,0,100,100,0,0,1,2,0,8,60,60,{caption_v},1",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    total = (scenes[-1]["start"] + scenes[-1]["duration"]) / speed if scenes else 0
    if label:
        lines.append(f"Dialogue: 1,{ts(0)},{ts(total)},Title,,0,0,0,,{clean(label)}")
    big = round(size * 1.18)
    for sc in scenes:
        s1 = (sc["start"] + sc["duration"]) / speed
        chunks = chunk_words(sc["words"], max_words=4, max_chars=17)
        for ci, chunk in enumerate(chunks):
            c_end = chunks[ci + 1][0]["start"] if ci + 1 < len(chunks) else sc["duration"] - 0.05
            words = [clean(w["text"]) for w in chunk]
            text = f"{{\\fs{big}\\c{accent}}}{words[0]}{{\\fs{size}\\c{primary}}}"
            if len(words) > 1:
                text += "\\h" + " ".join(words[1:])
            a = (sc["start"] + chunk[0]["start"]) / speed
            b = min((sc["start"] + max(c_end, chunk[-1]["end"])) / speed, s1)
            lines.append(f"Dialogue: 2,{ts(a)},{ts(b)},Cap,,0,0,0,,{{\\fad(120,0)}}{text}")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return path
