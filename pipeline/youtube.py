"""Upload a Short with the YouTube Data API v3 (videos.insert).

Credentials per channel, all GitHub Secrets:
  YT_CLIENT_ID / YT_CLIENT_SECRET            OAuth client shared by all channels (or per channel: YT_CLIENT_ID_CH1 ...)
  YT_REFRESH_TOKEN_CH1 ... YT_REFRESH_TOKEN_CH5  one refresh token per channel (see SETUP.md)
A single Google Cloud project's default quota (10,000 units a day) covers 5 uploads a day.
"""
import time

from .common import env, env_flag, log

SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]


def credentials_for(channel_id):
    cid = channel_id.upper()
    refresh = env(f"YT_REFRESH_TOKEN_{cid}")
    client_id = env(f"YT_CLIENT_ID_{cid}") or env("YT_CLIENT_ID")
    secret = env(f"YT_CLIENT_SECRET_{cid}") or env("YT_CLIENT_SECRET")
    if not (refresh and client_id and secret):
        return None
    from google.oauth2.credentials import Credentials

    return Credentials(None, refresh_token=refresh, client_id=client_id, client_secret=secret,
                       token_uri="https://oauth2.googleapis.com/token", scopes=SCOPES)


def build_description(variant, story):
    tags = " ".join(variant.get("hashtags", []))
    parts = [variant.get("description", "").strip(), "", tags]
    if story.get("sources"):
        parts += ["", "स्रोत / Sources:"] + story["sources"][:3]
    return "\n".join(parts).strip()[:4900]


def upload(path, variant, story, channel):
    creds = credentials_for(channel["id"])
    if creds is None:
        log.warning("YouTube credentials for %s missing, skipping YouTube", channel["id"])
        return None
    from googleapiclient.discovery import build
    from googleapiclient.errors import HttpError
    from googleapiclient.http import MediaFileUpload

    yt = build("youtube", "v3", credentials=creds, cache_discovery=False)
    title = variant["title"].strip()
    if "#shorts" not in title.lower() and len(title) <= 92:
        title += " #shorts"
    body = {
        "snippet": {
            "title": title[:100],
            "description": build_description(variant, story),
            "tags": [h.lstrip("#") for h in variant.get("hashtags", [])][:15],
            "categoryId": env("YT_CATEGORY_ID", "27"),  # 27 = Education
            "defaultLanguage": "hi",
            "defaultAudioLanguage": "hi",
        },
        "status": {
            "privacyStatus": env("YT_PRIVACY", "public"),
            "selfDeclaredMadeForKids": False,
            "embeddable": True,
            # pictures are AI generated; YouTube asks creators to disclose realistic synthetic media
            "containsSyntheticMedia": not env_flag("YT_NO_SYNTHETIC_LABEL"),
        },
    }
    media = MediaFileUpload(path, mimetype="video/mp4", chunksize=8 * 1024 * 1024, resumable=True)
    req = yt.videos().insert(part="snippet,status", body=body, media_body=media, notifySubscribers=True)
    response, retries = None, 0
    while response is None:
        try:
            _, response = req.next_chunk()
        except HttpError as e:
            if e.resp.status in (500, 502, 503, 504) and retries < 5:
                retries += 1
                time.sleep(2 ** retries)
                continue
            raise
    vid = response["id"]
    log.info("YouTube %s uploaded: https://youtube.com/shorts/%s", channel["id"], vid)
    return vid
