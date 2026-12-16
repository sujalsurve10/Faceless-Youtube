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


def build_ass(scenes, style, path, speed=1.0):
    """scenes: list of {'start': sec, 'duration': sec, 'caption': str, 'words': [{'text','start','end'}]} (times in the
    original narration clock; `speed` > 1 means the audio was sped up by that factor)."""
    font = style.get("font", "Noto Sans Devanagari")
    bold = -1 if style.get("bold", True) else 0
    primary = ass_color(style.get("color", "#FFFFFF"))
    stroke = ass_color(style.get("stroke", "#000000"))
    highlight = ass_color(style.get("highlight", "#FFD400"))
    if style.get("position") == "lower_third":
        align, margin_v = 2, 430
    else:
        align, margin_v = 2, 760
    head_back = ass_color(style.get("stroke", "#000000"), 0x30)

    lines = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {W}", f"PlayResY: {H}", "WrapStyle: 0",
        "ScaledBorderAndShadow: yes", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
        "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Words,{font},118,{primary},{primary},{stroke},&H80000000,{bold},0,0,0,100,100,0,0,1,8,3,{align},70,70,{margin_v},1",
        f"Style: Head,{font},78,{primary},{primary},{head_back},{head_back},{bold},0,0,0,100,100,0,0,3,18,0,8,80,80,190,1",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    for sc in scenes:
        s0 = sc["start"] / speed
        s1 = (sc["start"] + sc["duration"]) / speed
        if sc.get("caption"):
            lines.append(f"Dialogue: 1,{ts(s0 + 0.05)},{ts(s1 - 0.05)},Head,,0,0,0,,{{\\fad(150,150)}}{clean(sc['caption'])}")
        chunks = chunk_words(sc["words"])
        for ci, chunk in enumerate(chunks):
            c_end = chunks[ci + 1][0]["start"] if ci + 1 < len(chunks) else sc["duration"] - 0.05
            for wi, w in enumerate(chunk):
                w_start = w["start"]
                w_end = chunk[wi + 1]["start"] if wi + 1 < len(chunk) else c_end
                parts = []
                for k, x in enumerate(chunk):
                    t = clean(x["text"])
                    if k == wi:
                        parts.append(f"{{\\c{highlight}\\fscx112\\fscy112}}{t}{{\\c{primary}\\fscx100\\fscy100}}")
                    else:
                        parts.append(t)
                a = (sc["start"] + w_start) / speed
                b = (sc["start"] + max(w_end, w_start + 0.08)) / speed
                lines.append(f"Dialogue: 2,{ts(a)},{ts(min(b, s1))},Words,,0,0,0,,{' '.join(parts)}")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return path
