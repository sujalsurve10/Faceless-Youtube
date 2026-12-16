"""Shared paths, config loading, state file and small helpers."""
import datetime as dt
import hashlib
import json
import logging
import os
import subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_DIR = os.path.join(ROOT, "config")
STORIES_DIR = os.path.join(ROOT, "content", "stories")
GENERATED_DIR = os.path.join(ROOT, "content", "generated")
TOPICS_FILE = os.path.join(ROOT, "content", "topics.txt")
STATE_FILE = os.path.join(ROOT, "state", "history.json")
FONTS_DIR = os.path.join(ROOT, "assets", "fonts")
MUSIC_DIR = os.path.join(ROOT, "assets", "music")
OUT_DIR = os.environ.get("OUT_DIR", os.path.join(ROOT, "out"))

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))

W, H, FPS = 1080, 1920, 30
MIN_WORDS, MAX_WORDS = 100, 170
MAX_SECONDS = 59.0  # keep every video under a minute

log = logging.getLogger("shorts")


def setup_logging():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")


def now_ist():
    override = os.environ.get("NOW_IST")  # for testing, e.g. 2026-12-16T12:45
    if override:
        return dt.datetime.fromisoformat(override).replace(tzinfo=IST)
    return dt.datetime.now(IST)


def env(name, default=None):
    v = os.environ.get(name)
    return v.strip() if v and v.strip() else default


def env_flag(name):
    return (env(name, "") or "").lower() in ("1", "true", "yes", "on")


def load_json(path, default=None):
    if default is not None and not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, path)


def load_channels():
    return load_json(os.path.join(CONFIG_DIR, "channels.json"))["channels"]


def load_state():
    return load_json(STATE_FILE, {"days": {}, "used_story_ids": [], "used_topics": [], "posts": []})


def save_state(state):
    save_json(STATE_FILE, state)


def stable_seed(*parts):
    return int(hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:8], 16)


def run(cmd, **kw):
    log.debug("run: %s", " ".join(map(str, cmd)))
    res = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if res.returncode != 0:
        raise RuntimeError(f"command failed ({res.returncode}): {' '.join(map(str, cmd))[:400]}\n{res.stderr[-3000:]}")
    return res.stdout


def media_duration(path):
    out = run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", path])
    return float(out.strip())
