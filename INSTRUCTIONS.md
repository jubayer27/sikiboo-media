# Sikiboo social media automation — playbook for each scheduled run

Every run fills the Buffer queues for the next 3 days (3 posts per day per channel). Follow this file exactly. If the run's own prompt disagrees with this file, the prompt wins — then update this file to match it (never copy any API key into this file or the repo).

## Accounts (Buffer, organization "My organization")
- organizationId: `6b18cdd135b9ee126ff0ee98` (free plan: max **10 queued posts per channel**)
- **Sikiboo** Facebook Page — channelId `6b18cea95ead0a865d66215d` — `schedulingType: "automatic"` (auto-publishes)
- **Bangladeshi student's support for Malaysia Student Visa** Facebook Group — channelId `6b18cfc95ead0a865d66293a` — `schedulingType: "notification"` (Facebook does not allow auto-posting to groups; Buffer reminds the owner to tap publish)
- All Facebook posts need `metadata.facebook.type`: `"reel"` for page Reels, `"post"` for everything else (text, images, and videos in the Group).
- ⚠️ Known issue (since Dec 2026): Group reminder posts end in status `error` — "trouble sending notifications to your mobile device" — because no phone with the Buffer app is linked. Report the count of `error` posts every run until the owner links a device (1 Jan 2027: 32 error posts, due 10–22 Dec 2026).

## Posting times (Bangladesh time, UTC+6; Buffer dueAt is written in Malaysia time, +08:00)
| Slot | Bangladesh | dueAt (Malaysia) |
|---|---|---|
| A | 1:00 PM | `T15:00:00+08:00` |
| B | 4:00 PM | `T18:00:00+08:00` |
| C | 7:00 PM | `T21:00:00+08:00` |

**3 posts per day per channel, every day.** A 3-day batch = **9 posts per channel**.

## How many to schedule (never exceed 10 queued per channel)
1. `list_posts` with `status: ["scheduled"]` for each channel. Count = queued. Also list `status: ["error"]` and report them.
2. Start date = the Malaysia date after the latest scheduled post on that channel; if none are queued, start today, skipping any slot less than 1 hour from now.
3. Fill slots day by day until the channel has 10 queued or 3 days are covered. Because runs come every 3 days and the previous batch's last 2 days are usually still queued (6 posts), a normal run has only **4 free slots per channel** (1 full day + 1 slot of the next day). On the page that partial day gets the 4:00 PM Reel; in the Group it gets the 1:00 PM post.
4. Batch folder `batches/D/` is named after the first Malaysia date the batch fills (e.g. `batches/2027-01-03/`).

## Posting mix
- **Sikiboo Page, every day:** 2 Reels (4:00 PM and 7:00 PM) + 1 graphic or text post (1:00 PM). Never more than 2 Reels on one day. If the 10-post limit leaves a day partly filled, fill the Reel slots first.
- **Group, every day:** 3 posts (graphics and text; study in Malaysia + IELTS). One of them may reuse that day's page Reel as a normal video post (`type "post"`) — usually 1 PM text, 4 PM graphic, 7 PM reused Reel video.

## Content rules
- Language: **Bangla + English mix** (Bangla sentences, English IELTS/academic terms). Friendly, helpful, emoji bullets in captions, 3–5 hashtags.
- **Sikiboo page** = IELTS only (Writing, Speaking, Reading, Listening, vocabulary, grammar, myths, practice questions).
- **Group** = study in Malaysia + IELTS (EMGS/visa, documents, intakes, universities, scholarships, living, part-time rules only if verified this run, scam warnings, Q&A prompts, IELTS tips). Brand: Uniapply Online × Sikiboo.
- **Facts:** research every Malaysia-specific fact with WebSearch **this run**; never invent numbers, fees, deadlines or rules. Name the source in the caption ("EMGS অনুযায়ী") and keep it general where unsure.
- **No repeats:** pick topics not in the last 60 entries of `topics_log.md`; append every new post's topic.

## Reels: talking, emotional, animated (the main job)
Each Reel is a 25–40 s vertical video (1080x1920, 30 fps) that feels like a friendly Bangladeshi IELTS teacher talking to the viewer.
- **Script first**, in spoken Bangla with natural English IELTS terms, short sentences: Hook (0–3 s: surprising question / common mistake / bold claim, text on screen from frame 1) → 2–4 quick points with concrete examples → Engagement (last ~5 s: one specific comment question + "Sikiboo follow করুন"; repeat the question in the caption). Mark each line's emotion (curious, surprised, warm, excited, encouraging).
- **Voice (free only — never Higgsfield or any paid service; never espeak/pyttsx3/gTTS):** Google Gemini TTS, free tier, REST `generateContent` with `responseModalities ["AUDIO"]`, models tried in order `gemini-3.1-flash-tts-preview`, `gemini-2.5-flash-preview-tts`, language Bengali (bn-BD). **Voice: `Puck`** (prebuilt; chosen 31 Dec 2026, owner may change it). Style per line: "Young, friendly Bangladeshi IELTS teacher talking to one student like a friend; natural Dhaka Bangla accent; [emotion]; natural pauses; not a newsreader." The key is given in the run prompt: pass it only via the `GEMINI_API_KEY` env var for the command / the `x-goog-api-key` header — never print, log, commit or write it to a file.
- One TTS request per Reel (whole script, one line per sentence) → split with ffmpeg `silencedetect` → measure clips with ffprobe → those durations drive caption/animation timing. Check non-silent, not clipped, plausible length; regenerate once. Keep every Reel 25–40 s: the tool prints `duration`; if it is over 40 s, shorten the spoken lines and re-render.
- If the key is missing, the host is blocked (as on 31 Dec 2026 and 1 Jan 2027: proxy 403 — the owner can allow `generativelanguage.googleapis.com` in Claude Settings > Capabilities) or quota is used up (429): still make the Reels (captions, motion, music, SFX) without voice and put "NO VOICE: <reason>" at the top of the summary.
- **Tool:** `tools/make_voice_reel.py` (spec format documented at its top; specs live in `batches/D/reels/*.json`). It animates HTML/CSS scenes in Playwright by stepping a deterministic page clock frame by frame (hook, point with ❌/✅ cards, checklist that fills, counter, end question), word-by-word highlighted captions, progress bar, SVG icons (no emoji, no stock photos, no real people, no copyrighted characters), captions kept out of the top 200 px and bottom 300 px. Sound: `tools/make_music.py` bed ducked under the voice with sidechain compression, coded SFX (riser into hook, whoosh, pop, ding on ✅, buzz on ❌), final mix loudnorm −14 LUFS; H.264 `-preset veryfast` + AAC.
  ```bash
  cd /home/claude/sikiboo-media
  GEMINI_API_KEY=... python3 tools/make_voice_reel.py batches/D/reels/NAME.json batches/D      # add --no-voice if the host is blocked
  ```
  ~1.5 min per Reel alone; run at most 3 in parallel (2 CPUs). It writes `NAME.mp4`, `NAME_voice.txt` (voice status) and QC stills (path printed in its JSON output).
- **QC before upload:** extract stills (ffmpeg `-ss` before `-i`; the tool also writes them) and look at the stills (hook, each point, ending), check captions fit and are readable, timing matches the voice, audio exists (ffprobe) and loudness ≈ −14 LUFS. Fix and re-render anything wrong.

## Graphics
1. Write `batches/D/spec.json` (format at the top of `tools/render.py`; `brand` "sikiboo" for page, "uniapply" for group; 3–4 items; keep titles to 2 lines so the footer isn't cut off).
2. `python3 tools/render.py batches/D/spec.json batches/D` → PNGs. Look at every PNG and fix overflow before continuing.

## Setup once per run
```bash
mkdir -p ~/.fonts && cp tools/fonts/*.ttf ~/.fonts/ && fc-cache -f
python3 -c "import playwright" || pip install --break-system-packages playwright
```

## Upload and schedule
1. Commit and push media: `git add -A && git commit -m "Batch D media" && git -c push.negotiate=true push origin main`.
2. `upload_asset` with `url: https://raw.githubusercontent.com/jubayer27/sikiboo-media/main/batches/D/FILE`; poll `list_assets` until `ready`.
3. `create_post` with `mode: "customScheduled"`, `dueAt` (+08:00), correct `schedulingType`, `metadata.facebook.type`, and `assets` (`{image:{id, metadata:{altText}}}` or `{video:{id}}`).

## Finish
- Save every Reel script and every caption in `batches/D/posts.md`, append topics to `topics_log.md`, update this file if rules changed, commit and push.
- Verify with `list_posts` that each channel has ≤10 scheduled; report `error` posts.
- Final message: "NO VOICE" or other problems first, the voice used, then a short table (date, time BD, channel, topic, media type: Reel with voice / Reel without voice / graphic / text).
- If GitHub push fails, schedule text-only posts for the free slots instead and say so. If Buffer is not connected or fails, schedule nothing and explain.
