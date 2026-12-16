"""Write a brand-new story (facts + 5 channel variants) once the hand-written stories are used up."""
import datetime as dt
import glob
import json
import os
import re

from . import llm
from .common import GENERATED_DIR, MAX_WORDS, MIN_WORDS, STORIES_DIR, TOPICS_FILE, load_channels, load_json, log, save_json

SYSTEM = (
    "You are the head writer of a Hindi YouTube Shorts / Instagram Reels channel family about Indian history. "
    "You write in natural spoken Hindi (Devanagari script, everyday Hindustani words, short punchy sentences) "
    "that a TTS voice will read aloud. You are careful with facts: only use well documented facts that appear "
    "in mainstream sources such as Wikipedia; never invent numbers, dates, names or quotes; when something is "
    "tradition or legend, say so in the script (for example 'कहा जाता है'). Avoid hate or insults against any "
    "religion, caste, community or country; tell history with respect. Always answer with one JSON object only."
)


def _norm(s):
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def next_topic(used_topics, known_topics):
    used = {_norm(t) for t in used_topics + known_topics}
    if os.path.exists(TOPICS_FILE):
        for line in open(TOPICS_FILE, encoding="utf-8"):
            line = line.strip()
            if line and not line.startswith("#") and _norm(line) not in used:
                return line
    # topic bank exhausted: let the model propose something new
    prompt = (
        "Suggest ONE fascinating, lesser-known but well documented story from Indian history (any era, any region) "
        "that would make a gripping 50-second Hindi short video. It must NOT be any of these already used topics:\n- "
        + "\n- ".join((used_topics + known_topics)[-400:])
        + '\n\nAnswer as JSON: {"topic_en": "short English title with year"}'
    )
    return llm.ask_json(SYSTEM, prompt)["topic_en"].strip()


def _example_variant(channel_id):
    for path in sorted(glob.glob(os.path.join(STORIES_DIR, "*.json"))):
        story = load_json(path)
        for v in story["variants"]:
            if v["channel"] == channel_id:
                return {k: v[k] for k in ("angle", "title", "description", "hashtags", "scenes")}
    return None


def _words(text):
    return len(text.split())


def validate_variant(v, other_hooks):
    problems = []
    scenes = v.get("scenes") or []
    if not 5 <= len(scenes) <= 8:
        problems.append(f"needs 5 to 8 scenes, got {len(scenes)}")
    for s in scenes:
        for k in ("narration", "caption", "image_prompt"):
            if not str(s.get(k, "")).strip():
                problems.append(f"a scene is missing '{k}'")
                break
    wc = sum(_words(s.get("narration", "")) for s in scenes)
    if not MIN_WORDS + 15 <= wc <= MAX_WORDS - 10:
        problems.append(f"narration must be 115 to 160 Hindi words in total, got {wc}")
    title = v.get("title", "")
    if not title or len(title) > 95:
        problems.append("title must be 1 to 95 characters")
    if not re.search(r"[ऀ-ॿ]", " ".join(s.get("narration", "") for s in scenes)):
        problems.append("narration must be in Devanagari Hindi")
    if scenes and scenes[0].get("narration", "").strip() in other_hooks:
        problems.append("hook repeats another channel's hook")
    for k in ("description", "hashtags", "angle"):
        if not v.get(k):
            problems.append(f"missing '{k}'")
    return problems


def generate_story(used_topics, used_ids):
    channels = [c for c in load_channels()]
    known = []
    for path in glob.glob(os.path.join(STORIES_DIR, "*.json")) + glob.glob(os.path.join(GENERATED_DIR, "*.json")):
        known.append(load_json(path).get("topic_en", ""))
    topic = next_topic(used_topics, known)
    log.info("generating a new story: %s", topic)

    facts = llm.ask_json(SYSTEM, (
        f"Topic: {topic}\n\nResearch this topic from what is well established and give the core facts. JSON keys:\n"
        '{"id": "short_snake_case_id", "topic_en": "English title with year", "label_hi": "2 to 4 word Hindi name of the hero or event, shown on screen", "era": "...", "region": "...", '
        '"verified_facts": ["5 to 7 short English facts, each one widely documented; mark legends as legends"], '
        '"sources": ["2 or 3 URLs, prefer https://en.wikipedia.org/wiki/... pages that really exist"]}'
    ))
    sid = re.sub(r"[^a-z0-9_]+", "_", str(facts.get("id") or _norm(topic)).lower()).strip("_")[:50] or "story"
    if sid in used_ids:
        sid = f"{sid}_{dt.date.today():%Y%m%d}"
    story = {"id": sid, "topic_en": facts.get("topic_en", topic), "label_hi": facts.get("label_hi", ""), "era": facts.get("era", ""), "region": facts.get("region", ""),
             "verified_facts": facts.get("verified_facts", []), "sources": facts.get("sources", []),
             "generated": True, "generated_on": dt.date.today().isoformat(), "variants": []}

    hooks, titles = [], []
    for ch in channels:
        example = _example_variant(ch["id"])
        base = (
            f"Story facts (stick to these):\n{json.dumps(story['verified_facts'], ensure_ascii=False)}\n\n"
            f"Topic: {story['topic_en']} ({story['era']}, {story['region']})\n\n"
            f"Write the version of this story for channel {ch['id']} whose persona is: {ch['persona']}.\n"
            "Rules:\n"
            "- 6 scenes. scenes[0] is a 2 to 3 second hook that stops the scroll, in this channel's style.\n"
            "- Total narration 125 to 150 Hindi words (about 50 seconds), Devanagari, simple spoken Hindi, numbers as digits.\n"
            "- Last scene ends with a short call to action that fits the persona (follow / comment / share).\n"
            "- caption: 2 to 5 word Hindi on-screen headline for that scene.\n"
            "- image_prompt: English description of one historically accurate, square-framed picture for the scene with one clear subject (people, clothing, "
            "weapons, architecture of the right era and region), no text in the image, no style words.\n"
            "- title: Hindi YouTube title under 80 characters, curiosity driven, may end with one emoji, ends with ' #shorts'.\n"
            "- description: 2 Hindi sentences summarising the facts plus a follow line.\n"
            "- hashtags: 6 to 8, starting with '#shorts', mixing Hindi and English tags.\n"
            "- angle: one English line describing this version's angle.\n"
        )
        if hooks:
            base += "\nOther channels already use these hooks and titles; yours must be clearly different in wording and angle:\n- " + "\n- ".join(hooks + titles) + "\n"
        if example:
            base += "\nHere is an example of this channel's style from an earlier story (same JSON shape, different topic):\n" + json.dumps(example, ensure_ascii=False)
        base += '\n\nAnswer as JSON: {"angle": "...", "title": "...", "scenes": [{"narration": "...", "caption": "...", "image_prompt": "..."}], "description": "...", "hashtags": ["#shorts", "..."]}'

        prompt, variant = base, None
        for attempt in range(3):
            cand = llm.ask_json(SYSTEM, prompt)
            problems = validate_variant(cand, hooks)
            if not problems:
                variant = cand
                break
            log.warning("variant %s attempt %d rejected: %s", ch["id"], attempt + 1, problems)
            prompt = base + "\n\nYour previous answer had these problems, fix them:\n- " + "\n- ".join(problems) + \
                "\nPrevious answer:\n" + json.dumps(cand, ensure_ascii=False)[:6000]
        if variant is None:
            raise RuntimeError(f"could not write a valid variant for {ch['id']}")
        variant = {"channel": ch["id"], "angle": variant["angle"], "title": variant["title"].strip(),
                   "scenes": [{k: s[k].strip() for k in ("narration", "caption", "image_prompt")} for s in variant["scenes"]],
                   "description": variant["description"].strip(), "hashtags": [h.strip() for h in variant["hashtags"]][:10]}
        story["variants"].append(variant)
        hooks.append(variant["scenes"][0]["narration"])
        titles.append(variant["title"])

    path = os.path.join(GENERATED_DIR, f"{dt.date.today():%Y%m%d}_{sid}.json")
    save_json(path, story)
    log.info("saved new story %s", path)
    return story
