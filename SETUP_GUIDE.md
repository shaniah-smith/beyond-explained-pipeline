# Beyond Explained: Setup Guide (no laptop storage needed)

Everything runs on GitHub's servers. You only use a web browser: GitHub, Google AI Studio and Google Cloud Console.

**What happens every day at 13:00 UTC:**
1. Google News headlines are pulled in.
2. Gemini picks the topic and writes the script (free tier).
3. The pipeline draws the crayon scenes itself (free, no image API).
4. edge-tts reads the narration.
5. ffmpeg edits the video.
6. 3 Shorts every day, plus one long video every 3rd day, are uploaded to YouTube as **private**, so you can review them before publishing.
7. Everything on the GitHub server is deleted.

---

## Step 1: Create the GitHub repository

1. Go to **github.com → + (top right) → New repository**. Name it `beyond-explained-pipeline` and click **Create repository**.
   - **Public repo:** unlimited free Actions minutes. Your secrets stay hidden either way.
   - **Private repo:** about 2,000 free minutes a month. One daily run takes roughly 30–60 minutes, so a private repo will probably go over the free minutes.
2. Add the files. For each file, click **Add file → Create new file**, type the exact name below, paste the contents, and click **Commit changes**:
   - `main.py`
   - `requirements.txt`
   - `SETUP_GUIDE.md`
   - `.github/workflows/daily_pipeline.yml` (typing the slashes creates the folders)
3. **Optional, background music.** Download 3–5 tracks from **YouTube Studio → Audio Library** (filter to "No attribution required"). In GitHub, open **Add file → Upload files**, put the tracks in a folder named `assets/music/`, and commit. This works from a phone too. Without music, videos render with narration and sound effects only.
4. **Optional, your own sound effects.** Upload files named `paper_flip.mp3`, `crayon_scribble.mp3`, `cash_register.mp3` and `bass_thud.mp3` to `assets/sfx/`. If you skip this, the pipeline makes its own simple versions.

## Step 2: Get your Gemini API key (Google AI Studio)

1. Go to **aistudio.google.com** and sign in.
2. Click **Get API key** (left menu) → **Create API key** → pick or create a Google Cloud project (for example `beyond-explained`). Copy the key and keep it in a password manager.
3. **Don't set up billing** if you want to stay free. The default setup only uses Gemini's free tier for writing.
   Turning billing on ends the free tier and Gemini then needs prepaid credit.
   - Optional, paid: AI-drawn pictures instead of the built-in crayon cards. Buy Gemini API credit, then set the repo
     variable `IMAGE_MODE` to `gemini`. Each image costs about $0.067 (check **ai.google.dev/pricing**), so a full
     long video plus 3 Shorts is roughly $10 a day.

## Step 2b (optional, free): Better backgrounds with Cloudflare

Videos use built-in drawn backdrops by default. For detailed AI-painted backgrounds (still free), connect Cloudflare
Workers AI. Its free allowance is about 10,000 "neurons" a day, enough for the backgrounds of a day's videos.

1. Create a free account at **dash.cloudflare.com/sign-up**.
2. Copy your **Account ID**: in the dashboard, open **Workers AI** (or any domain overview); it's shown on the right.
3. Go to **My Profile → API Tokens → Create Token → Workers AI** template (or Custom token with permission
   *Account → Workers AI → Read*). Create it and copy the token.
4. Save both as repository secrets: `CLOUDFLARE_ACCOUNT_ID` and `CLOUDFLARE_API_TOKEN`.

If the free allowance runs out or the token is missing, the pipeline quietly falls back to the drawn backdrops.

## Step 3: Allow YouTube uploads (Google Cloud Console)

Use the **same project** you picked in Step 2.

1. **Turn on the API.** Go to **console.cloud.google.com → APIs & Services → Library**, search **YouTube Data API v3**, and click **Enable**.
2. **Set up the consent screen.** Go to **APIs & Services → OAuth consent screen** (it may be called **Google Auth Platform**).
   - Choose **External**. Fill in the app name (for example "Beyond Explained Uploader"), your email as support email, and your email as developer contact.
   - Under **Audience**, click **Publish app** so the status says **In production**. ⚠️ If you leave it on "Testing", your login expires every 7 days and the uploads stop. You don't need Google's verification for your own channel. You'll just see an "unverified app" warning once.
3. **Create the login keys.** Go to **APIs & Services → Credentials → + Create credentials → OAuth client ID**.
   - Application type: **Web application**.
   - Under **Authorized redirect URIs**, add: `https://developers.google.com/oauthplayground`
   - Click **Create** and copy the **Client ID** and **Client secret**.
4. **Get a refresh token** (a long-lasting login the robot uses):
   1. Open **developers.google.com/oauthplayground**.
   2. Click the ⚙️ gear (top right) → tick **Use your own OAuth credentials** → paste your Client ID and Client secret.
   3. In the box on the left ("Input your own scopes"), paste:
      `https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube`
   4. Click **Authorize APIs**. Sign in and **choose the BeyondExplainedTV channel** (not your personal channel, if you have both).
   5. On "Google hasn't verified this app", click **Advanced → Go to … (unsafe)**. It's your own app, so this is expected.
   6. Click **Allow**, then **Exchange authorization code for tokens**. Copy the **Refresh token**.
5. **Turn on custom thumbnails.** Go to **youtube.com/verify** and verify your channel by phone. Without this, YouTube rejects custom thumbnails. The video still uploads.

## Step 4: Add your secrets to GitHub

In your repo, go to **Settings → Secrets and variables → Actions → New repository secret**. Add these 4 (the names must match exactly):

| Secret name | Value |
|---|---|
| `GEMINI_API_KEY` | Key from Step 2 |
| `YT_CLIENT_ID` | Client ID from Step 3 |
| `YT_CLIENT_SECRET` | Client secret from Step 3 |
| `YT_REFRESH_TOKEN` | Refresh token from Step 3 |

Optional settings go in the **Variables** tab on the same page:

| Variable | Default | What it does |
|---|---|---|
| `UPLOAD_PRIVACY` | `private` | `private`, `unlisted` or `public` for scheduled runs |
| `MAX_SCENES` | `120` | Max images in the long video (lower = cheaper) |
| `NUM_SHORTS` | `3` | Shorts per day |
| `GEMINI_TEXT_MODEL` | `gemini-3.8-flash` | Change when Google releases newer models |
| `IMAGE_MODE` | `story` | `story` = free animated cartoon cast over backgrounds, `gemini` = AI images (paid), `drawn` = crayon cards |
| `LONG_FORM_EVERY_DAYS` | `3` | Scheduled runs make a long video every N days (Shorts every day) |
| `GEMINI_IMAGE_MODEL` | `gemini-3.1-flash-image` | Image model when `IMAGE_MODE` is `gemini` |
| `TTS_VOICE` | `en-GB-RyanNeural` | Any edge-tts voice |
| `TTS_RATE` | `+6%` | Narration speed |
| `ANIMATE` | `true` | `false` = still cards with slow zoom (faster render) |
| `HOST` | `false` | `true` = show Bex, the cartoon host (off by default) |

## Step 5: Test, then go live

1. Open the **Actions** tab. If asked, click **I understand my workflows, go ahead and enable them**.
2. **Free test.** Click **Daily Beyond Explained Pipeline → Run workflow**. Tick **mock** and untick **upload**, then click **Run workflow**. After about 5 minutes, open the finished run, scroll to **Artifacts** and download `videos-LONG_FORM`. This tests the editor (motion, captions, sound) with placeholder pictures. It makes no Gemini or YouTube calls and costs nothing.
3. **Real test.** Click **Run workflow** again, leave **mock** unticked and **upload** ticked, privacy `private`. When it finishes (about 30–60 minutes), check **YouTube Studio → Content**. You should see 1 long video and 3 Shorts, all private.
4. **Review, then publish.** Watch each video, check the facts (especially numbers from the news), and click **Visibility → Public** in YouTube Studio.
5. That's it. The schedule runs every day by itself. To change the time, edit the `cron` line in `.github/workflows/daily_pipeline.yml`. It's written in UTC.

---

## Important things to know

- **Uploads start out locked to private.** YouTube locks every video uploaded through a new, unaudited Google Cloud project to private, whatever privacy you choose. To lift this, submit the **YouTube API Services audit form** (search "YouTube API Services Audit and Quota Extension Form"). Until then, publish each video yourself in YouTube Studio. That fits the review step anyway.
- **Review before publishing. It protects your monetization.** YouTube's policy on mass-produced, repetitive content targets channels that publish fully automated uploads with no human input. Spending a couple of minutes per video reviewing, fixing a title, or trimming a weak Short helps keep the channel eligible for the Partner Program.
- **AI disclosure is automatic.** Every upload is marked as containing AI-generated (synthetic) content.
- **Facts.** Gemini is told to use only facts from the headlines and its research step, and to say "reportedly" for fresh numbers. It can still be wrong. The script JSON from every run is saved for 7 days under the run's **Artifacts** (`script`), so you can read exactly what it wrote.
- **Quota.** YouTube gives each project a daily API quota. Uploads are the most expensive call, and 4 videos a day fits within the standard quota. If you raise `NUM_SHORTS`, check the quota page in Cloud Console.
- **edge-tts** is free but uses an unofficial Microsoft endpoint. If narration starts failing every day, the endpoint has probably changed. Update `edge-tts` in `requirements.txt` to the newest version.
- **Model names change.** If you get an error like "model not found", update `GEMINI_TEXT_MODEL` or `GEMINI_IMAGE_MODEL` in the repo variables. No code changes needed.

## Troubleshooting

| Problem | Fix |
|---|---|
| `invalid_grant` when uploading | Your refresh token expired or was revoked. Check the consent screen says **In production**, then redo Step 3.4 and update `YT_REFRESH_TOKEN`. |
| `quotaExceeded` | You hit the daily YouTube quota. Lower `NUM_SHORTS` or wait for the reset (midnight Pacific). |
| Thumbnail warning in the log | Verify the channel at youtube.com/verify. |
| 402 "prepayment credits are depleted" | Billing is on for that project but it has no Gemini credit. Use a key from a project without billing (free tier) or buy credit. |
| Run takes over 5 hours | Lower `MAX_SCENES` or set the variable `X264_PRESET` to `veryfast`. |
