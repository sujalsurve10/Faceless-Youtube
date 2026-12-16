"""Scene pictures from free sources, tried in order:

1. Cloudflare Workers AI, FLUX.1 schnell (free daily allowance; needs CF_ACCOUNT_ID + CF_API_TOKEN)
2. Pollinations (free; with POLLINATIONS_API_KEY no logo and no wait, without it one picture per 45 s)
3. Pexels stock photo search (free; needs PEXELS_API_KEY)
4. A plain colour background, so a run never fails only because pictures did not come
"""
import base64
import io
import os
import random
import time
import urllib.parse

import requests
from PIL import Image, ImageDraw, ImageFilter

from .common import H, W, env, log

_last_anon_pollinations = [0.0]
_anon_refusals = [0]  # the keyless API starts refusing (400) once an IP has used its share
NEGATIVE = "no text, no letters, no watermark, no logo, no modern objects"


def _cover(img, w=W, h=H):
    """Scale and centre-crop to fill w x h."""
    img = img.convert("RGB")
    scale = max(w / img.width, h / img.height)
    img = img.resize((max(w, round(img.width * scale)), max(h, round(img.height * scale))), Image.LANCZOS)
    left, top = (img.width - w) // 2, (img.height - h) // 2
    return img.crop((left, top, left + w, top + h))


def cloudflare(prompt, seed, short_prompt=None):
    acct, token = env("CF_ACCOUNT_ID"), env("CF_API_TOKEN")
    if not acct or not token:
        return None
    model = env("CF_IMAGE_MODEL", "@cf/black-forest-labs/flux-1-schnell")
    r = requests.post(
        f"https://api.cloudflare.com/client/v4/accounts/{acct}/ai/run/{model}",
        headers={"Authorization": f"Bearer {token}"},
        json={"prompt": prompt, "steps": int(env("CF_IMAGE_STEPS", "6")), "seed": seed % 2147483647},
        timeout=120,
    )
    r.raise_for_status()
    if r.headers.get("content-type", "").startswith("image/"):
        return Image.open(io.BytesIO(r.content))
    data = r.json()
    b64 = (data.get("result") or {}).get("image")
    if not b64:
        raise RuntimeError(f"cloudflare: no image in response {str(data)[:300]}")
    return Image.open(io.BytesIO(base64.b64decode(b64)))


def pollinations(prompt, seed, short_prompt=None):
    key = env("POLLINATIONS_API_KEY")
    q = urllib.parse.quote(prompt[:900])
    if key:
        url = f"https://gen.pollinations.ai/image/{q}"
        params = {"width": 1024, "height": 1024, "seed": seed, "model": env("POLLINATIONS_MODEL", "flux"), "nologo": "true"}
        r = requests.get(url, params=params, headers={"Authorization": f"Bearer {key}"}, timeout=180)
        r.raise_for_status()
        return Image.open(io.BytesIO(r.content))
    # anonymous classic API: at most 768x768 pixels of area, one request per 45 seconds per IP,
    # and long prompts are refused (400), so send a short one: the scene plus the first words of the style
    if _anon_refusals[0] >= 3:
        raise RuntimeError("keyless Pollinations keeps refusing, skipping it for this run")
    q = urllib.parse.quote(short_prompt or prompt[:300])
    for attempt in range(3):
        wait = 46 - (time.time() - _last_anon_pollinations[0])
        if wait > 0:
            time.sleep(wait)
        _last_anon_pollinations[0] = time.time()
        r = requests.get(f"https://image.pollinations.ai/prompt/{q}", params={"width": 768, "height": 768, "seed": seed}, timeout=180)
        if r.status_code in (402, 429):
            try:
                retry = int(r.headers.get("Retry-After", "45"))
            except ValueError:
                retry = 45
            if retry > 120:
                _anon_refusals[0] = 99
                raise RuntimeError("keyless Pollinations limit reached for today")
            time.sleep(retry + 1)
            continue
        if r.status_code == 400:
            _anon_refusals[0] += 1
            if attempt < 2 and _anon_refusals[0] < 3:  # maybe the prompt: try a shorter one
                q = urllib.parse.quote(" ".join((short_prompt or prompt).split()[:14 - 4 * attempt]))
                continue
        r.raise_for_status()
        _anon_refusals[0] = 0
        if not r.headers.get("content-type", "").startswith("image/"):
            raise RuntimeError("pollinations returned no image")
        img = Image.open(io.BytesIO(r.content)).convert("RGB")
        # trim the small corner logo
        return img.crop((0, 0, img.width, int(img.height * 0.93)))
    raise RuntimeError("pollinations: still rate limited")


def pexels(prompt, seed, short_prompt=None):
    key = env("PEXELS_API_KEY")
    if not key:
        return None
    query = " ".join(prompt.split(",")[0].split()[:6])
    r = requests.get("https://api.pexels.com/v1/search", headers={"Authorization": key},
                     params={"query": query, "orientation": "square", "per_page": 15}, timeout=60)
    r.raise_for_status()
    photos = r.json().get("photos") or []
    if not photos:
        return None
    photo = random.Random(seed).choice(photos)
    img = requests.get(photo["src"]["large2x"], timeout=120)
    img.raise_for_status()
    return Image.open(io.BytesIO(img.content))


def placeholder(seed, color="#FFD400"):
    rnd = random.Random(seed)
    base = tuple(int(color.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))
    dark = tuple(int(c * 0.18) for c in base)
    img = Image.new("RGB", (W // 4, H // 4), dark)
    d = ImageDraw.Draw(img)
    for _ in range(14):
        x, y, r = rnd.randint(0, W // 4), rnd.randint(0, H // 4), rnd.randint(30, 140)
        c = tuple(min(255, int(dc + (bc - dc) * rnd.uniform(0.15, 0.45))) for dc, bc in zip(dark, base))
        d.ellipse((x - r, y - r, x + r, y + r), fill=c)
    return img.filter(ImageFilter.GaussianBlur(28)).resize((W, H), Image.BICUBIC)


PROVIDERS = {"cloudflare": cloudflare, "pollinations": pollinations, "pexels": pexels}


def scene_image(prompt, seed, path, accent="#FFD400", short_prompt=None, size=(W, H)):
    """Make one 1080x1920 JPEG for a scene and return its path."""
    if os.path.exists(path):
        return path, True
    full = f"{prompt}, {NEGATIVE}"
    order = [p.strip() for p in env("IMAGE_PROVIDERS", "cloudflare,pollinations,pexels").split(",") if p.strip()]
    img = None
    for name in order:
        fn = PROVIDERS.get(name)
        if not fn:
            continue
        for attempt in range(2):
            try:
                img = fn(full, seed + attempt, short_prompt)
                if img is not None:
                    log.info("image from %s: %s", name, os.path.basename(path))
                break
            except Exception as e:
                log.warning("%s image failed (try %d): %s", name, attempt + 1, str(e)[:300])
                if "skipping" in str(e) or "limit reached" in str(e):
                    break
                time.sleep(3)
        if img is not None:
            break
    real = img is not None
    if not real:
        log.warning("all image sources failed for %s", os.path.basename(path))
        img = placeholder(seed, accent)
    _cover(img, *size).save(path, "JPEG", quality=92)
    return path, real


def variation(src_path, dst_path, k, size=None):
    """A different-looking crop of an earlier picture, used when no new picture could be made."""
    img = Image.open(src_path).convert("RGB")
    w0, h0 = size or img.size
    if k % 2 == 0:
        img = img.transpose(Image.FLIP_LEFT_RIGHT)
    z = 1.25 + 0.1 * (k % 3)
    w, h = round(img.width / z), round(img.height / z)
    left = [0, (img.width - w) // 2, img.width - w][k % 3]
    top = [(img.height - h) // 2, 0, img.height - h][(k // 3) % 3]
    img.crop((left, top, left + w, top + h)).resize((w0, h0), Image.LANCZOS).save(dst_path, "JPEG", quality=92)
    return dst_path
