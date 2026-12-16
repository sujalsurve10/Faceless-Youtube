"""Publish a Reel with the Instagram API (Business or Creator account).

Uses resumable upload, so the video file is sent straight from the runner and does not need to be
hosted anywhere public first.

Per channel GitHub Secrets:
  IG_USER_ID_CH1 ...       the Instagram professional account id
  IG_ACCESS_TOKEN_CH1 ...  a long-lived access token (60 days; refreshed weekly by the workflow)
Defaults to "Instagram API with Instagram Login" (graph.instagram.com, no Facebook Page needed).
Set IG_API_HOST=graph.facebook.com if you use Facebook Login with a Page-linked account and a Page token.
"""
import os
import time

import requests

from .common import env, log


def _host():
    return env("IG_API_HOST", "graph.instagram.com")


def _ver():
    return env("IG_API_VERSION", "v23.0")


def caption_for(variant):
    text = variant.get("description", "").strip()
    tags = [h for h in variant.get("hashtags", []) if h.lower() != "#shorts"] + ["#reels", "#reelsindia"]
    return (text + "\n\n" + " ".join(dict.fromkeys(tags)))[:2150]


def publish(path, variant, channel):
    cid = channel["id"].upper()
    user_id, token = env(f"IG_USER_ID_{cid}"), env(f"IG_ACCESS_TOKEN_{cid}")
    if not (user_id and token):
        log.warning("Instagram credentials for %s missing, skipping Instagram", channel["id"])
        return None
    base = f"https://{_host()}/{_ver()}"

    # 1. create a resumable Reels container
    r = requests.post(f"{base}/{user_id}/media", timeout=60, data={
        "media_type": "REELS", "upload_type": "resumable", "caption": caption_for(variant),
        "share_to_feed": "true", "access_token": token})
    if not r.ok:
        raise RuntimeError(f"instagram create container: {r.status_code} {r.text[:500]}")
    container = r.json()["id"]

    # 2. upload the file bytes
    size = os.path.getsize(path)
    with open(path, "rb") as f:
        up = requests.post(f"https://rupload.facebook.com/ig-api-upload/{_ver()}/{container}", data=f, timeout=600,
                           headers={"Authorization": f"OAuth {token}", "offset": "0", "file_size": str(size)})
    if not up.ok:
        raise RuntimeError(f"instagram upload: {up.status_code} {up.text[:500]}")

    # 3. wait for Instagram to process the video
    status = None
    for _ in range(60):
        time.sleep(10)
        s = requests.get(f"{base}/{container}", params={"fields": "status_code,status", "access_token": token}, timeout=60)
        if s.ok:
            status = s.json().get("status_code")
            if status == "FINISHED":
                break
            if status in ("ERROR", "EXPIRED"):
                raise RuntimeError(f"instagram processing failed: {s.text[:500]}")
    if status != "FINISHED":
        raise RuntimeError(f"instagram processing timed out (last status {status})")

    # 4. publish
    p = requests.post(f"{base}/{user_id}/media_publish", data={"creation_id": container, "access_token": token}, timeout=120)
    if not p.ok:
        raise RuntimeError(f"instagram publish: {p.status_code} {p.text[:500]}")
    media_id = p.json()["id"]
    log.info("Instagram %s published media %s", channel["id"], media_id)
    return media_id


def refresh_token(token):
    """Swap a long-lived Instagram Login token for a fresh 60-day one."""
    r = requests.get("https://graph.instagram.com/refresh_access_token",
                     params={"grant_type": "ig_refresh_token", "access_token": token}, timeout=60)
    r.raise_for_status()
    return r.json()["access_token"]
