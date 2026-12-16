"""Daily Hindi history Shorts / Reels pipeline.

  python -m pipeline.main run                 post every channel whose time slot has come today (used by the cron)
  python -m pipeline.main run --channel ch3   render and post one channel now
  python -m pipeline.main run --channel all --dry-run   render all 5 videos without posting (for review)
  python -m pipeline.main prepare             make sure today's and tomorrow's stories exist
  python -m pipeline.main refresh-ig-tokens   renew Instagram tokens (writes them back to GitHub Secrets)
  python -m pipeline.main status              show what was posted
"""
import argparse
import base64
import datetime as dt
import glob
import os
import shutil
import sys
import time
import traceback

import requests

from . import instagram, story_gen, youtube
from .common import (GENERATED_DIR, OUT_DIR, STORIES_DIR, env, env_flag, load_channels, load_json, load_state, log, now_ist,
                     save_state, setup_logging, stable_seed)

CATCH_UP_UNTIL = dt.time(23, 30)
EARLY_MINUTES = 45


def all_stories():
    files = sorted(glob.glob(os.path.join(STORIES_DIR, "*.json"))) + sorted(glob.glob(os.path.join(GENERATED_DIR, "*.json")))
    return [load_json(f) for f in files]


def find_story(story_id):
    for s in all_stories():
        if s["id"] == story_id:
            return s
    raise RuntimeError(f"story {story_id} not found")


def unused_stories(state):
    used = set(state["used_story_ids"])
    return [s for s in all_stories() if s["id"] not in used]


def story_for_day(state, day):
    key = day.isoformat()
    if key in state["days"]:
        return find_story(state["days"][key])
    pool = unused_stories(state)
    story = pool[0] if pool else story_gen.generate_story(state["used_topics"], state["used_story_ids"])
    state["days"][key] = story["id"]
    state["used_story_ids"].append(story["id"])
    state["used_topics"].append(story.get("topic_en", story["id"]))
    save_state(state)
    log.info("story for %s: %s", key, story.get("topic_en"))
    return story


def ensure_spare(state):
    """Write tomorrow's story in advance, so a failure in story writing is noticed a day early."""
    if unused_stories(state):
        return
    try:
        story_gen.generate_story(state["used_topics"], state["used_story_ids"])
    except Exception as e:
        log.error("could not write tomorrow's story yet: %s", e)


def slot_dt(day, slot):
    hh, mm = map(int, slot.split(":"))
    return dt.datetime.combine(day, dt.time(hh, mm), tzinfo=now_ist().tzinfo)


def post_record(state, day, channel_id):
    for p in state["posts"]:
        if p["date"] == day.isoformat() and p["channel"] == channel_id:
            return p
    return None


def is_done(rec):
    if not rec:
        return False
    yt_ok = rec.get("youtube_id") or rec.get("youtube_skipped")
    ig_ok = rec.get("instagram_id") or rec.get("instagram_skipped")
    return bool(yt_ok and ig_ok) or rec.get("attempts", 0) >= 3


def due_channels(state, now):
    due = []
    for ch in load_channels():
        if not ch.get("enabled", True):
            continue
        slot = slot_dt(now.date(), ch["slot_ist"])
        if slot - dt.timedelta(minutes=EARLY_MINUTES) <= now and now.time() <= CATCH_UP_UNTIL:
            if not is_done(post_record(state, now.date(), ch["id"])):
                due.append(ch)
    return sorted(due, key=lambda c: c["slot_ist"])


def process_channel(state, day, story, channel, dry_run):
    from .render import render_variant

    variant = next((v for v in story["variants"] if v["channel"] == channel["id"]), None)
    if variant is None:
        raise RuntimeError(f"story {story['id']} has no variant for {channel['id']}")
    variant.setdefault("variant_id", f"{story['id']}__{channel['id']}")
    workdir = os.path.join(OUT_DIR, day.isoformat(), channel["id"])
    video = render_variant(story, variant, channel, workdir, stable_seed(day.isoformat()))
    if dry_run:
        dest = os.path.join(OUT_DIR, "videos")
        os.makedirs(dest, exist_ok=True)
        shutil.copy(video, os.path.join(dest, f"{day.isoformat()}_{os.path.basename(video)}"))
        log.info("dry run: not posting %s", channel["id"])
        return True

    # wait for the exact posting time if the render finished early
    slot = slot_dt(day, channel["slot_ist"])
    wait = (slot - now_ist()).total_seconds()
    if 0 < wait <= EARLY_MINUTES * 60 and not env_flag("NO_WAIT"):
        log.info("waiting %.0f min for the %s IST slot", wait / 60, channel["slot_ist"])
        time.sleep(wait)

    rec = post_record(state, day, channel["id"])
    if rec is None:
        rec = {"date": day.isoformat(), "channel": channel["id"], "story_id": story["id"], "title": variant["title"], "attempts": 0}
        state["posts"].append(rec)
    rec["attempts"] = rec.get("attempts", 0) + 1
    ok = True
    if not rec.get("youtube_id"):
        try:
            vid = youtube.upload(video, variant, story, channel)
            if vid:
                rec["youtube_id"] = vid
            else:
                rec["youtube_skipped"] = "no credentials"
        except Exception as e:
            ok = False
            rec["youtube_error"] = str(e)[:500]
            log.error("YouTube %s failed: %s", channel["id"], e)
        save_state(state)
    if not rec.get("instagram_id"):
        try:
            mid = instagram.publish(video, variant, channel)
            if mid:
                rec["instagram_id"] = mid
            else:
                rec["instagram_skipped"] = "no credentials"
        except Exception as e:
            ok = False
            rec["instagram_error"] = str(e)[:500]
            log.error("Instagram %s failed: %s", channel["id"], e)
        save_state(state)
    if ok and not env_flag("KEEP_WORKDIR"):
        shutil.rmtree(workdir, ignore_errors=True)
    return ok


def cmd_run(args):
    dry_run = args.dry_run or env_flag("DRY_RUN")
    state = load_state()
    now = now_ist()
    day = now.date()
    channels = {c["id"]: c for c in load_channels()}
    if args.channel in (None, "", "auto"):
        todo = due_channels(state, now)
        if not todo:
            log.info("nothing due at %s IST", now.strftime("%H:%M"))
            return 0
    elif args.channel == "all":
        todo = [c for c in channels.values() if c.get("enabled", True)]
    else:
        todo = [channels[c.strip()] for c in args.channel.split(",")]
    story = story_for_day(state, day)
    log.info("today (%s): %s -> %s", day, story.get("topic_en"), ", ".join(c["id"] for c in todo))
    failures = 0
    for ch in todo:
        try:
            if not process_channel(state, day, story, ch, dry_run):
                failures += 1
        except Exception:
            failures += 1
            log.error("channel %s failed:\n%s", ch["id"], traceback.format_exc())
            rec = post_record(state, day, ch["id"])
            if not dry_run:
                if rec is None:
                    rec = {"date": day.isoformat(), "channel": ch["id"], "story_id": story["id"], "attempts": 0}
                    state["posts"].append(rec)
                rec["attempts"] = rec.get("attempts", 0) + 1
                rec["error"] = traceback.format_exc()[-500:]
                save_state(state)
    if not dry_run:
        ensure_spare(state)
    return 1 if failures else 0


def cmd_prepare(args):
    state = load_state()
    story_for_day(state, now_ist().date())
    ensure_spare(state)
    return 0


def _put_github_secret(name, value):
    from nacl import encoding, public

    repo, pat = env("GITHUB_REPOSITORY"), env("GH_PAT")
    if not (repo and pat):
        return False
    h = {"Authorization": f"Bearer {pat}", "Accept": "application/vnd.github+json"}
    key = requests.get(f"https://api.github.com/repos/{repo}/actions/secrets/public-key", headers=h, timeout=30)
    key.raise_for_status()
    k = key.json()
    sealed = public.SealedBox(public.PublicKey(k["key"].encode(), encoding.Base64Encoder())).encrypt(value.encode())
    r = requests.put(f"https://api.github.com/repos/{repo}/actions/secrets/{name}", headers=h, timeout=30,
                     json={"encrypted_value": base64.b64encode(sealed).decode(), "key_id": k["key_id"]})
    r.raise_for_status()
    return True


def cmd_refresh_ig(args):
    failures = 0
    for ch in load_channels():
        name = f"IG_ACCESS_TOKEN_{ch['id'].upper()}"
        token = env(name)
        if not token:
            continue
        try:
            new = instagram.refresh_token(token)
            if _put_github_secret(name, new):
                log.info("%s refreshed and saved", name)
            else:
                log.warning("%s refreshed, but GH_PAT is not set so it could not be saved; the old token still works until it expires", name)
        except Exception as e:
            failures += 1
            log.error("%s refresh failed: %s", name, e)
    return 1 if failures else 0


def cmd_status(args):
    state = load_state()
    print(f"stories used: {len(state['used_story_ids'])}, unused ready: {len(unused_stories(state))}")
    for p in state["posts"][-15:]:
        print(p["date"], p["channel"], p.get("story_id"), "YT", p.get("youtube_id") or p.get("youtube_skipped") or p.get("youtube_error", "-")[:60],
              "IG", p.get("instagram_id") or p.get("instagram_skipped") or p.get("instagram_error", "-")[:60])
    return 0


def main(argv=None):
    setup_logging()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--channel", default="auto", help="auto (by time slot), all, or ids like ch1,ch3")
    r.add_argument("--dry-run", action="store_true", help="render only, do not post")
    sub.add_parser("prepare")
    sub.add_parser("refresh-ig-tokens")
    sub.add_parser("status")
    args = ap.parse_args(argv)
    fn = {"run": cmd_run, "prepare": cmd_prepare, "refresh-ig-tokens": cmd_refresh_ig, "status": cmd_status}[args.cmd]
    return fn(args)


if __name__ == "__main__":
    sys.exit(main())
