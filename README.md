# Faceless Hindi history Shorts and Reels, fully automatic

Every day this repository makes a 45 to 60 second Hindi video about a story from Indian history and posts
a **different version** of it to 5 YouTube channels (as Shorts) and 5 Instagram accounts (as Reels), each at
its own time in India. It runs on GitHub Actions on a schedule; nothing needs to be running on your computer.

**First time? Follow [SETUP.md](SETUP.md).**

## What happens each day

1. **Story.** The first run of the day picks the next unused story. The 10 hand-checked stories in
   `content/stories/` go first. After that, Gemini (free tier) writes a new one from the topic list in
   `content/topics.txt`, and once that runs out it suggests fresh topics itself. Used stories are recorded in
   `state/history.json`, so nothing repeats.
2. **Five versions.** Each story has one version per channel, with its own hook, angle, wording, title,
   description and hashtags.
3. **Video** (`pipeline/render.py`), per channel:
   - Hindi narration with free Microsoft Edge TTS, the channel's own voice, speed and pitch
   - AI pictures in the channel's own art style (Cloudflare Workers AI free tier, then Pollinations, then Pexels), two per scene, with slow zoom and pan
   - burned-in Hindi word-by-word captions plus a headline per scene, in the channel's font and colours
   - background music in the channel's mood, freshly generated each day (or your own tracks), ducked under the voice
   - 1080x1920, 30 fps, under 60 seconds
4. **Posting** at the channel's slot: YouTube Data API upload, and Instagram Reels via the Instagram API.

## Channels and posting times (IST)

India's busiest viewing windows are the morning commute, lunch break and the evening (6 to 10 PM).
The channels are spread across these windows, two hours or more apart, so they never compete with each other.

| Channel | Style | Voice | Pictures | Music | Posts at |
|---|---|---|---|---|---|
| ch4 | Documentary: how and why | Swara, +8% | photoreal documentary stills | ambient pads | 09:00 |
| ch5 | Pride and inspiration | Madhur, +4%, deeper | Indian miniature painting | flute, tabla, tanpura | 11:00 |
| ch3 | Quiz / GK | Madhur, +16%, higher | bold graphic novel | upbeat quiz synth | 13:00 |
| ch1 | Cinematic epic | Madhur, +10% | cinematic digital painting | epic drums | 18:00 |
| ch2 | Emotional storyteller | Swara, +4%, softer | soft painterly illustration | slow piano and strings | 20:00 |

Change any of this in `config/channels.json` (see SETUP.md, "Changing things").

## Cost

All free: GitHub Actions (free for public repos), Edge TTS, Cloudflare Workers AI free allowance, Gemini free
tier, YouTube Data API default quota, Instagram API. ElevenLabs is only used if you add a key and Edge TTS fails.

## Good to know

- **YouTube's audit.** Uploads from a new Google Cloud project stay private until YouTube approves a free API audit (SETUP.md step 4d).
- **AI label.** Videos are uploaded with YouTube's "altered or synthetic content" flag on, because the pictures are AI generated.
- **Monetisation.** YouTube's "inauthentic content" rules target mass-produced, repetitive videos. Distinct versions per channel help,
  but reviewing the auto-written stories now and then (they are saved in `content/generated/`) keeps quality and accuracy up.
- **Accuracy.** The first 10 stories were fact-checked by hand. Auto-written ones are told to stick to well documented facts and
  label legends as legends, but they are not checked by a person.

## Run it on your own computer (optional)

```bash
sudo apt install ffmpeg          # or brew install ffmpeg
pip install -r requirements.txt
python -m pipeline.main run --channel ch1 --dry-run   # video lands in out/videos/
python -m pipeline.main status
```

## Layout

```
config/channels.json        channel personas, voices, styles, posting times
content/stories/            hand-written stories (10)
content/generated/          stories written automatically
content/topics.txt          topic queue for new stories
state/history.json          which story was used each day, and every post id
pipeline/                   the code (render, tts, images, captions, music, youtube, instagram, story_gen)
.github/workflows/          the daily schedule and the weekly Instagram token refresh
```
