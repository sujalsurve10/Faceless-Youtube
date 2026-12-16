"""Free text generation for new stories, tried in order:

1. Google Gemini API free tier (GEMINI_API_KEY from https://aistudio.google.com/apikey)
2. Any OpenAI-compatible endpoint with a free tier, e.g. Groq (LLM_BASE_URL, LLM_API_KEY, LLM_MODEL)
3. Pollinations anonymous text API (no key, slow, short answers only)
"""
import json
import re
import time

import requests

from .common import env, log

_gemini_model = [None]
_last_pollinations = [0.0]


def _version_key(name):
    nums = re.findall(r"\d+(?:\.\d+)?", name)
    v = float(nums[0]) if nums else 0.0
    penalty = ("preview" in name) + ("exp" in name) + 2 * ("lite" in name)
    return (v, -penalty)


def _pick_gemini_model(key):
    if _gemini_model[0]:
        return _gemini_model[0]
    wanted = env("GEMINI_MODEL")
    if wanted:
        _gemini_model[0] = wanted
        return wanted
    r = requests.get("https://generativelanguage.googleapis.com/v1beta/models", params={"key": key, "pageSize": 200}, timeout=60)
    r.raise_for_status()
    names = []
    for m in r.json().get("models", []):
        name = m["name"].split("/", 1)[-1]
        if "generateContent" not in m.get("supportedGenerationMethods", []):
            continue
        if "flash" not in name or any(x in name for x in ("image", "tts", "audio", "live", "embedding", "thinking")):
            continue
        names.append(name)
    if not names:
        raise RuntimeError("no Gemini flash model available for this key")
    names.sort(key=_version_key, reverse=True)
    _gemini_model[0] = names[0]
    log.info("using Gemini model %s", names[0])
    return names[0]


def gemini(system, prompt):
    key = env("GEMINI_API_KEY")
    if not key:
        return None
    model = _pick_gemini_model(key)
    body = {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.9, "responseMimeType": "application/json", "maxOutputTokens": 8192},
    }
    for attempt in range(4):
        r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                          params={"key": key}, json=body, timeout=180)
        if r.status_code in (429, 500, 503):
            time.sleep(20 * (attempt + 1))
            continue
        r.raise_for_status()
        cands = r.json().get("candidates") or []
        if not cands:
            raise RuntimeError(f"gemini: empty answer {r.text[:300]}")
        return "".join(p.get("text", "") for p in cands[0].get("content", {}).get("parts", []))
    raise RuntimeError("gemini: rate limited")


def openai_compatible(system, prompt):
    base, key, model = env("LLM_BASE_URL"), env("LLM_API_KEY"), env("LLM_MODEL")
    if not (base and key and model):
        return None
    r = requests.post(base.rstrip("/") + "/chat/completions", headers={"Authorization": f"Bearer {key}"}, timeout=180,
                      json={"model": model, "temperature": 0.9, "response_format": {"type": "json_object"},
                            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}]})
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"]


def pollinations(system, prompt):
    if env("DISABLE_POLLINATIONS_TEXT"):
        return None
    for attempt in range(3):
        wait = 46 - (time.time() - _last_pollinations[0])
        if wait > 0:
            time.sleep(wait)
        _last_pollinations[0] = time.time()
        r = requests.post("https://text.pollinations.ai/openai", timeout=180, json={
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
            "response_format": {"type": "json_object"}})
        if r.status_code in (402, 429):
            time.sleep(int(r.headers.get("Retry-After", "45") or 45) + 1)
            continue
        r.raise_for_status()
        return r.json()["choices"][0]["message"]["content"]
    raise RuntimeError("pollinations text: rate limited")


def extract_json(text):
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start >= 0 and end > start:
            return json.loads(text[start:end + 1])
        raise


def ask_json(system, prompt):
    errors = []
    for fn in (gemini, openai_compatible, pollinations):
        try:
            out = fn(system, prompt)
            if out is None:
                continue
            return extract_json(out)
        except Exception as e:
            errors.append(f"{fn.__name__}: {str(e)[:300]}")
            log.warning("LLM %s failed: %s", fn.__name__, str(e)[:300])
    raise RuntimeError("all text generators failed: " + " | ".join(errors))
