"""Hindi narration: Microsoft Edge TTS (free), with ElevenLabs as an optional paid fallback.

Every scene is spoken separately so each scene's pictures last exactly as long as its audio,
and word timings are kept for the word-by-word captions.
"""
import asyncio
import base64
import os
import time

import requests

from .common import env, log, media_duration, run


def _even_timings(text, duration):
    """Spread words over the clip by length when the engine gives no timings."""
    words = text.split()
    total = sum(len(w) for w in words) or 1
    t, out = 0.05, []
    span = max(duration - 0.1, 0.1)
    for w in words:
        d = span * len(w) / total
        out.append({"text": w, "start": t, "end": t + d})
        t += d
    return out


async def _edge(text, voice, rate, pitch, path):
    import edge_tts

    comm = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch, boundary="WordBoundary")
    words = []
    with open(path, "wb") as f:
        async for chunk in comm.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                start = chunk["offset"] / 1e7
                words.append({"text": chunk["text"], "start": start, "end": start + chunk["duration"] / 1e7})
    return words


def edge_tts_scene(text, tts, path):
    last = None
    for attempt in range(4):
        try:
            words = asyncio.run(_edge(text, tts["voice"], tts.get("rate", "+0%"), tts.get("pitch", "+0Hz"), path))
            if os.path.getsize(path) < 2000:
                raise RuntimeError("edge-tts returned almost no audio")
            return words
        except Exception as e:  # network hiccups are common, retry
            last = e
            log.warning("edge-tts attempt %d failed: %s", attempt + 1, e)
            time.sleep(5 * (attempt + 1))
    raise RuntimeError(f"edge-tts failed: {last}")


def elevenlabs_scene(text, channel_id, path):
    key = env("ELEVENLABS_API_KEY")
    voice = env(f"ELEVENLABS_VOICE_ID_{channel_id.upper()}") or env("ELEVENLABS_VOICE_ID")
    if not key or not voice:
        raise RuntimeError("ElevenLabs fallback not configured (ELEVENLABS_API_KEY + ELEVENLABS_VOICE_ID)")
    r = requests.post(
        f"https://api.elevenlabs.io/v1/text-to-speech/{voice}/with-timestamps",
        headers={"xi-api-key": key},
        json={"text": text, "model_id": env("ELEVENLABS_MODEL", "eleven_multilingual_v2")},
        timeout=180,
    )
    r.raise_for_status()
    data = r.json()
    with open(path, "wb") as f:
        f.write(base64.b64decode(data["audio_base64"]))
    al = data.get("alignment") or {}
    chars, starts, ends = al.get("characters", []), al.get("character_start_times_seconds", []), al.get("character_end_times_seconds", [])
    words, cur, cur_s, cur_e = [], "", None, None
    for c, s, e in zip(chars, starts, ends):
        if c.isspace():
            if cur:
                words.append({"text": cur, "start": cur_s, "end": cur_e})
            cur, cur_s = "", None
            continue
        cur += c
        cur_s = s if cur_s is None else cur_s
        cur_e = e
    if cur:
        words.append({"text": cur, "start": cur_s, "end": cur_e})
    return words


def synthesize_scene(text, channel, workdir, index):
    """Returns {'audio': wav path, 'duration': seconds, 'words': [...]}."""
    raw = os.path.join(workdir, f"voice_{index:02d}.mp3")
    wav = os.path.join(workdir, f"voice_{index:02d}.wav")
    engine = env("TTS_ENGINE", channel["tts"].get("engine", "edge-tts"))
    words = None
    if engine != "elevenlabs":
        try:
            words = edge_tts_scene(text, channel["tts"], raw)
        except Exception as e:
            if not env("ELEVENLABS_API_KEY"):
                raise
            log.warning("falling back to ElevenLabs: %s", e)
    if words is None:
        words = elevenlabs_scene(text, channel["id"], raw)
    # normalise to 48 kHz mono wav with a short tail of silence so scenes do not feel rushed
    run(["ffmpeg", "-y", "-v", "error", "-i", raw, "-af", "apad=pad_dur=0.25", "-ar", "48000", "-ac", "1", wav])
    duration = media_duration(wav)
    if not words:
        words = _even_timings(text, duration - 0.25)
    return {"audio": wav, "duration": duration, "words": words}
