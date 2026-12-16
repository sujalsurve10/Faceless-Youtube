# Setup guide

Everything below is free. Do the steps in order; after step 3 you can already watch test videos.
Every key or token goes into **GitHub Secrets**, never into a file in the repository:
GitHub repo → **Settings → Secrets and variables → Actions → New repository secret**.

| Secret | What it is | Needed for |
|---|---|---|
| `GEMINI_API_KEY` | Google AI Studio key | writing new stories after the first 10 |
| `CF_ACCOUNT_ID`, `CF_API_TOKEN` | Cloudflare Workers AI | AI pictures (best quality) |
| `YT_CLIENT_ID`, `YT_CLIENT_SECRET` | one Google OAuth client | YouTube |
| `YT_REFRESH_TOKEN_CH1` … `_CH5` | one per YouTube channel | YouTube |
| `IG_USER_ID_CH1` … `_CH5` | one per Instagram account | Instagram |
| `IG_ACCESS_TOKEN_CH1` … `_CH5` | one per Instagram account | Instagram |
| `GH_PAT` | GitHub token that may edit secrets | renewing Instagram tokens every week |
| optional: `POLLINATIONS_API_KEY`, `PEXELS_API_KEY`, `ELEVENLABS_API_KEY` + `ELEVENLABS_VOICE_ID`, `LLM_BASE_URL` + `LLM_API_KEY` + `LLM_MODEL` | extra fallbacks | |

A channel that has no YouTube or Instagram secrets yet is simply skipped on that platform, so you can
set things up one channel at a time.

---

## 1. Turn on GitHub Actions

1. Merge the pull request.
2. Repo → **Settings → Actions → General**:
   - *Actions permissions*: **Allow all actions**.
   - *Workflow permissions*: **Read and write permissions** → Save. (The bot saves which story was used each day.)

## 2. Free keys for stories and pictures

**Gemini (story writing).**
1. Open <https://aistudio.google.com/apikey>, sign in, **Create API key**.
2. Save it as secret `GEMINI_API_KEY`.
The first 10 stories are already written, so this is only needed from day 11, but set it now.

**Cloudflare Workers AI (pictures, about 10,000 free "neurons" a day, roughly 150+ pictures).**
1. Sign up at <https://dash.cloudflare.com/sign-up> (free plan).
2. Your **Account ID** is on the dashboard home page (right side, or in the URL after `dash.cloudflare.com/`). Save it as `CF_ACCOUNT_ID`.
3. **My Profile → API Tokens → Create Token → "Workers AI" template → Continue → Create Token**. Save it as `CF_API_TOKEN`.

Without Cloudflare the pipeline falls back to Pollinations (free, no key, but small pictures with a
45-second wait each) and then to plain colour backgrounds.

## 3. Test run (no posting)

Repo → **Actions → Daily Hindi Shorts and Reels → Run workflow**, keep *channel* = `all` and
*dry run* ticked → **Run workflow**. After about 15 minutes open the finished run and download
**videos-…** under *Artifacts*. You get today's 5 videos, one per channel. Watch them before you
connect any account.

## 4. YouTube (5 channels)

### 4a. Channels
Create your 5 channels. The easiest way is one Google account with 5 *brand channels*:
<https://www.youtube.com/channel_switcher> → **Create a channel**. Note which channel is `ch1`…`ch5`
(personas and posting times are in the README).

### 4b. Google Cloud project (once)
1. <https://console.cloud.google.com/> → project picker → **New project** (any name) → Create.
2. **APIs & Services → Library** → search **YouTube Data API v3** → **Enable**.
3. **Google Auth Platform** (or *APIs & Services → OAuth consent screen*) → **Get started**:
   app name anything, your email, audience **External**, finish.
4. **Audience → Publish app → In production.** Important: in "Testing" mode the tokens stop working after 7 days.
   You do not need Google verification for your own channels; you will see an "unverified app" warning when you sign in, which is fine.
5. **Clients → Create client → Web application**. Under *Authorized redirect URIs* add
   `https://developers.google.com/oauthplayground` → Create.
6. Save the **Client ID** as `YT_CLIENT_ID` and the **Client secret** as `YT_CLIENT_SECRET`.

### 4c. One refresh token per channel
Repeat for each channel:
1. Open <https://developers.google.com/oauthplayground>.
2. Gear icon (top right) → tick **Use your own OAuth credentials** → paste the Client ID and secret. Leave *Access type: Offline*.
3. In *Step 1*, type `https://www.googleapis.com/auth/youtube.upload` in the box at the bottom → **Authorize APIs**.
4. Sign in; on "Choose an account or brand account" **pick the channel** (ch1, ch2…). If warned the app is unverified: **Advanced → Go to … (unsafe)** → Continue.
5. *Step 2* → **Exchange authorization code for tokens** → copy the **Refresh token**.
6. Save it as `YT_REFRESH_TOKEN_CH1` (then `_CH2` … for the other channels).

(Prefer a script? `tools/get_youtube_token.py` does the same on your computer with a *Desktop app* client.)

### 4d. Ask YouTube to allow public uploads (free audit)
YouTube keeps videos uploaded through a **new, unaudited** API project **private** until the project passes a
free compliance check. Submit the form once: <https://support.google.com/youtube/contact/yt_api_form>
(choose the audit / quota extension option, describe the project as "a private tool that uploads my own
original Hindi history Shorts to my own 5 channels"). Approval usually takes a few days to a few weeks.
Until then uploads still work but stay private; you can make them public by hand in YouTube Studio.

**Quota.** Each project gets 10,000 units a day and one upload costs about 1,600, so 5 uploads a day fit in
one project. If you ever see `quotaExceeded`, make a second project and give that channel its own client:
`YT_CLIENT_ID_CH3`, `YT_CLIENT_SECRET_CH3` (per-channel secrets win over the shared ones).

## 5. Instagram (5 accounts)

### 5a. Accounts
In the Instagram app, for each account: **Settings → Account type and tools → Switch to professional account**
(Creator or Business). No Facebook Page is needed.

### 5b. Meta app (once)
1. <https://developers.facebook.com/apps> → **Create app** → use case **"Manage messaging & content on Instagram"** → create (Business portfolio is optional).
2. In the app: **Instagram → API setup with Instagram login**.
3. **App roles → Roles → Add people → Instagram Tester**, add each of your 5 usernames.
   On each account accept the invite: Instagram website → Settings → **Apps and websites → Tester invites → Accept**.

### 5c. Token per account
Back in **API setup with Instagram login → Generate access tokens → Add account**, log in with each account and allow
the permissions. Then click **Generate token** next to the account:
- the long number shown for the account is its **user id** → save as `IG_USER_ID_CH1`
- the token → save as `IG_ACCESS_TOKEN_CH1`

Repeat for the other accounts (`_CH2` …). The app can stay in Development mode because it only posts to your own tester accounts.
Instagram allows up to 50 API posts a day per account; we use 1.

### 5d. Keep tokens alive
Instagram tokens last 60 days. The weekly **Refresh Instagram tokens** workflow renews them, and needs permission to save them:
1. GitHub → your avatar → **Settings → Developer settings → Personal access tokens → Fine-grained tokens → Generate new token**.
2. Repository access: **Only select repositories** → this repo. Permissions → Repository → **Secrets: Read and write**. Expiration: up to 1 year.
3. Save it as repo secret `GH_PAT`.

## 6. Go live

That's it: the schedule runs by itself every day. To post right away once, run the workflow by hand with *dry run* unticked
and *channel* = `ch1` (for example).

To pause everything: **Settings → Secrets and variables → Actions → Variables → New variable** `DRY_RUN` = `true`
(videos are then only rendered, never posted). Delete it to resume. Or disable the workflow in the Actions tab.

## Changing things

- **Posting times:** `slot_ist` in `config/channels.json`, and move the matching `cron` line in
  `.github/workflows/daily-shorts.yml` to 35 minutes before (cron is in UTC: IST minus 5:30).
- **Voices, speed, pitch, picture style, caption font/colours, music mood:** `config/channels.json`.
- **Next topics:** edit `content/topics.txt` (top to bottom). After it runs out, Gemini proposes new topics itself.
- **Hand-written stories:** drop a JSON file in `content/stories/` (same format as the others); unused ones go first.
- **Your own music:** put royalty-free `.mp3` files in `assets/music/ch1/` (etc.). Otherwise music is generated fresh each day, so there is nothing for Content ID to claim.
- **Better voice if Edge TTS ever fails:** add `ELEVENLABS_API_KEY` and `ELEVENLABS_VOICE_ID` (ElevenLabs is only used when Edge TTS fails).

## When something fails

GitHub emails you when a run fails. Open **Actions**, click the red run and read the log. Each channel is retried
at the next run of the day (up to 3 tries), and a last retry run happens at 22:00 IST. `state/history.json` shows
the story used each day and the YouTube / Instagram ids of every post.
