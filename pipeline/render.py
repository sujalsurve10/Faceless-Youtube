"""Assemble one 1080x1920 Short / Reel for one channel variant with ffmpeg."""
import os
import subprocess

from PIL import Image, ImageDraw

from . import captions, hero, images, music, tts
from .common import FONTS_DIR, FPS, H, MAX_SECONDS, W, env, log, run, stable_seed

FRAMINGS = ["", ", close-up detail shot, different camera angle", ", wide establishing shot", ", low angle dramatic shot"]

# Layout: black background, story name on top, a rounded picture "card" in the middle, captions under it.
CARD_X, CARD_Y, CARD_W, CARD_H = 40, 450, 1000, 1016


def card_geometry(channel):
    lay = channel.get("layout", {})
    w = lay.get("card_w", CARD_W)
    h = lay.get("card_h", CARD_H)
    return (W - w) // 2, lay.get("card_y", CARD_Y), w, h, lay.get("radius", 56)


def _mask(w, h, radius):
    m = Image.new("L", (w * 2, h * 2), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, w * 2 - 1, h * 2 - 1), radius * 2, fill=255)
    return m.resize((w, h), Image.LANCZOS)


def _shot_frames(image_path, n, kind, strength, punch, geom, canvas, mask, composer=None):
    """Frames for one shot: the picture moves slowly inside the rounded card (sub-pixel, no jitter).
    punch > 1 starts the shot zoomed into the picture, like a jump cut onto a detail."""
    x0, y0, cw, ch, _ = geom
    m = (1.0 + strength) * punch
    src = Image.open(image_path).convert("RGB")
    src = src.resize((round(cw * m), round(ch * m)), Image.LANCZOS)
    sw, sh = src.size
    N = max(n - 1, 1)
    fy = 0.42 if punch > 1 else 0.5  # punch-ins aim a little above centre, where faces usually are
    for i in range(n):
        p = i / N
        p = 1 - (1 - p) ** 2  # ease out: quick start, gentle finish
        if kind % 2 == 0:
            z = m / (1 + strength) * (1 + strength * p)       # push in
        else:
            z = m - (m - m / (1 + strength)) * p                # pull out
        vw, vh = sw / z, sh / z
        cx = sw / 2 + (sw - vw) / 2 * (0.35 if kind == 2 else -0.35 if kind == 3 else 0) * p
        cy = sh * fy if punch > 1 else sh / 2
        cy = min(max(cy, vh / 2), sh - vh / 2)
        a = vw / cw
        card = src.transform((cw, ch), Image.AFFINE, (a, 0, cx - vw / 2, 0, a, cy - vh / 2), Image.BILINEAR)
        if composer is not None:
            yield composer.compose(card)
            continue
        frame = canvas.copy()
        frame.paste(card, (x0, y0), mask)
        yield frame.tobytes()


def render_variant(story, variant, channel, workdir, day_seed):
    os.makedirs(workdir, exist_ok=True)
    scenes = variant["scenes"]
    accent = channel["caption_style"].get("color", "#FFD400")
    strength = 0.10 if channel.get("motion") == "fast" else 0.06

    # 1. narration per scene
    voiced, t = [], 0.0
    for i, sc in enumerate(scenes, 1):
        v = tts.synthesize_scene(sc["narration"], channel, workdir, i)
        voiced.append({"start": t, "duration": v["duration"], "caption": sc.get("caption", ""), "words": v["words"], "audio": v["audio"]})
        t += v["duration"]
    total = t
    speed = 1.0
    if total > MAX_SECONDS:
        speed = min(total / MAX_SECONDS, 1.3)
        log.info("narration is %.1fs, speeding up x%.3f", total, speed)
    out_len = total / speed
    log.info("%s: %d scenes, %.1fs", variant.get("variant_id", channel["id"]), len(scenes), out_len)

    # 2. shots: a cut every ~2 seconds; every second shot is a punch-in on the previous picture
    use_hero = channel.get("layout", {}).get("style", "hero") == "hero"
    geom = (*hero.CARD[:2], *hero.card_size(), 0) if use_hero else card_geometry(channel)
    shot_len = float(channel.get("shot_seconds", 2.0))
    real_images, segments, frames_done = [], [], 0
    kind = stable_seed(day_seed, channel["id"]) % 4
    style_short = ", ".join(channel["visual_style_suffix"].split(", ")[:2])
    style = channel["visual_style_suffix"]
    for i, (sc, v) in enumerate(zip(scenes, voiced), 1):
        n_shots = max(1, round(v["duration"] / speed / shot_len))
        pics = []
        for j in range((n_shots + 1) // 2):
            prompt = sc["image_prompt"] + FRAMINGS[j % len(FRAMINGS)] + ", " + style
            seed = stable_seed(story["id"], channel["id"], i, j, day_seed)
            short = sc["image_prompt"][:200].rsplit(" ", 1)[0] if len(sc["image_prompt"]) > 200 else sc["image_prompt"]
            path = os.path.join(workdir, f"img_{i:02d}_{j}.jpg")
            img, real = images.scene_image(prompt, seed, path, accent, short_prompt=f"{short}{FRAMINGS[j % len(FRAMINGS)]}, {style_short}",
                                           size=(geom[2], geom[3]))
            if real:
                real_images.append(img)
            elif real_images:  # reuse an earlier picture, re-framed, rather than a blank one
                img = images.variation(real_images[len(segments) % len(real_images)],
                                       os.path.join(workdir, f"img_{i:02d}_{j}_alt.jpg"), len(segments))
            pics.append(img)
        scene_start = v["start"] / speed
        for k in range(n_shots):
            end_t = scene_start + v["duration"] / speed * (k + 1) / n_shots
            n = round(end_t * FPS) - frames_done
            if n < 2:
                continue
            punch = 1.0 if k % 2 == 0 else 1.45
            segments.append((pics[min(k // 2, len(pics) - 1)], n, kind % 4, punch))
            frames_done += n
            kind += 1

    # 3. captions
    label = story.get("label_hi") or scenes[0].get("caption", "")
    if use_hero:
        ass = captions.build_ass_hero(voiced, channel, os.path.join(workdir, "captions.ass"), speed, label=label)
    else:
        ass = captions.build_ass(voiced, channel["caption_style"], os.path.join(workdir, "captions.ass"), speed,
                                 label=label, geom=geom)

    # 4. narration track and music
    narr_list = os.path.join(workdir, "voice.txt")
    with open(narr_list, "w") as f:
        f.writelines(f"file '{os.path.abspath(v['audio'])}'\n" for v in voiced)
    narration = os.path.join(workdir, "narration.wav")
    run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", narr_list,
         "-af", f"atempo={speed:.4f}", "-ar", "48000", "-ac", "1", narration])
    bed = music.music_for(channel, out_len + 2, stable_seed(day_seed, channel["id"], "music"), os.path.join(workdir, "music.wav"))

    # 5. final mix: captions burned in, music ducked under the voice
    final = os.path.join(workdir, f"{variant.get('variant_id', channel['id'])}.mp4")
    music_db = env("MUSIC_VOLUME_DB", "-17")
    ass_path = ass.replace("\\", "/").replace(":", "\\:")
    fonts = FONTS_DIR.replace("\\", "/").replace(":", "\\:")
    fc = (
        f"[0:v]subtitles='{ass_path}':fontsdir='{fonts}',format=yuv420p[v];"
        f"[1:a]loudnorm=I=-15:TP=-1.5:LRA=9,aformat=sample_rates=48000:channel_layouts=stereo,asplit=2[voice][key];"
        f"[2:a]aformat=sample_rates=48000:channel_layouts=stereo,volume={music_db}dB,"
        f"afade=t=out:st={max(out_len - 1.5, 0):.2f}:d=1.5[bed];"
        f"[bed][key]sidechaincompress=threshold=0.04:ratio=6:attack=20:release=400[ducked];"
        f"[voice][ducked]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[a]"
    )
    cmd = ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
           "-i", "-", "-i", narration, "-stream_loop", "-1", "-i", bed, "-filter_complex", fc, "-map", "[v]", "-map", "[a]",
           "-c:v", "libx264", "-preset", env("X264_PRESET", "medium"), "-crf", "20", "-profile:v", "high",
           "-pix_fmt", "yuv420p", "-r", str(FPS), "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
           "-t", f"{out_len:.3f}", "-movflags", "+faststart", final]
    errlog = open(os.path.join(workdir, "ffmpeg.log"), "w+")
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=errlog)
    canvas = Image.new("RGB", (W, H), tuple(int(channel.get("layout", {}).get("background", "#000000").lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)))
    mask = _mask(geom[2], geom[3], max(geom[4], 1))
    composer = hero.Composer(channel) if use_hero else None
    try:
        for img, n, k, punch in segments:
            for frame in _shot_frames(img, n, k, strength, punch, geom, canvas, mask, composer):
                proc.stdin.write(frame)
        proc.stdin.close()
    except BrokenPipeError:
        pass
    code = proc.wait()
    errlog.seek(0)
    err = errlog.read()
    errlog.close()
    if code != 0:
        raise RuntimeError(f"ffmpeg final render failed: {err[-3000:]}")
    log.info("rendered %s (%.1f MB)", final, os.path.getsize(final) / 1e6)
    return final
