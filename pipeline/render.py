"""Assemble one 1080x1920 Short / Reel for one channel variant with ffmpeg."""
import os
import subprocess

from PIL import Image

from . import captions, images, music, tts
from .common import FONTS_DIR, FPS, H, MAX_SECONDS, W, env, log, run, stable_seed

FRAMINGS = ["", ", close-up detail shot, different camera angle", ", wide establishing shot", ", low angle dramatic shot"]


def _frames(image_path, n, kind, strength):
    """Yield n RGB frames of a smooth Ken Burns move over one picture (sub-pixel, so no jitter)."""
    m = 1.0 + strength
    src = Image.open(image_path).convert("RGB").resize((round(W * m), round(H * m)), Image.LANCZOS)
    sw, sh = src.size
    N = max(n - 1, 1)
    for i in range(n):
        p = i / N
        p = p * p * (3 - 2 * p) if kind in (2, 3) else p  # ease the pans
        if kind == 0:    # zoom in
            z = 1 + strength * p
        elif kind == 1:  # zoom out
            z = m - strength * p
        else:            # pan down / up at a fixed zoom
            z = m
        vw, vh = sw / z, sh / z
        cx = sw / 2
        if kind == 2:
            cy = vh / 2 + (sh - vh) * p
        elif kind == 3:
            cy = sh - vh / 2 - (sh - vh) * p
        else:
            cy = sh / 2
        a = vw / W
        yield src.transform((W, H), Image.AFFINE, (a, 0, cx - vw / 2, 0, a, cy - vh / 2), Image.BILINEAR).tobytes()


def render_variant(story, variant, channel, workdir, day_seed):
    os.makedirs(workdir, exist_ok=True)
    scenes = variant["scenes"]
    accent = channel["caption_style"].get("color", "#FFD400")
    per_scene = int(env("IMAGES_PER_SCENE", "2"))
    strength = 0.22 if channel.get("motion") == "fast" else 0.12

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

    # 2. pictures (segment lengths follow the narration exactly)
    real_images = []
    segments, frames_done, kind = [], 0, stable_seed(day_seed, channel["id"]) % 4
    for i, (sc, v) in enumerate(zip(scenes, voiced), 1):
        scene_end = round((v["start"] + v["duration"]) / speed * FPS)
        for j in range(per_scene):
            prompt = sc["image_prompt"] + FRAMINGS[j % len(FRAMINGS)] + ", " + channel["visual_style_suffix"]
            seed = stable_seed(story["id"], channel["id"], i, j, day_seed)
            style_short = ", ".join(channel["visual_style_suffix"].split(", ")[:2])
            short = sc["image_prompt"][:200].rsplit(" ", 1)[0] if len(sc["image_prompt"]) > 200 else sc["image_prompt"]
            img, real = images.scene_image(prompt, seed, os.path.join(workdir, f"img_{i:02d}_{j}.jpg"), accent,
                                           short_prompt=f"{short}{FRAMINGS[j % len(FRAMINGS)]}, {style_short}")
            if real:
                real_images.append(img)
            elif real_images:  # reuse an earlier picture, re-framed, rather than a blank background
                img = images.variation(real_images[len(segments) % len(real_images)],
                                       os.path.join(workdir, f"img_{i:02d}_{j}_alt.jpg"), len(segments))
            target = round(((v["start"] + v["duration"] * (j + 1) / per_scene) / speed) * FPS) if j < per_scene - 1 else scene_end
            n = target - frames_done
            if n < 2:
                continue
            segments.append((img, n, kind % 4))
            frames_done += n
            kind += 1

    # 3. captions
    ass = captions.build_ass(voiced, channel["caption_style"], os.path.join(workdir, "captions.ass"), speed)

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
    try:
        for img, n, k in segments:
            for frame in _frames(img, n, k, strength):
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
