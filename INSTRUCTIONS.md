# Sikiboo social media automation — playbook for each scheduled run

Every run fills the Buffer queues for the next 3 days (3 posts per day per channel). Follow this file exactly.

## Accounts (Buffer, organization "My organization")
- organizationId: `6b18cdd135b9ee126ff0ee98` (free plan: max **10 queued posts per channel**)
- **Sikiboo** Facebook Page — channelId `6b18cea95ead0a865d66215d` — `schedulingType: "automatic"` (auto-publishes)
- **Bangladeshi student's support for Malaysia Student Visa** Facebook Group — channelId `6b18cfc95ead0a865d66293a` — `schedulingType: "notification"` (Facebook does not allow auto-posting to groups; Buffer reminds the owner to tap publish)
- All Facebook posts need `metadata.facebook.type`: `"post"` (text/image/video in group) or `"reel"` (vertical video on the Sikiboo page).

## Posting times (owner chose Bangladesh time, UTC+6; Buffer dueAt is written in Malaysia time, +08:00)
| Slot | Bangladesh | dueAt (Malaysia) |
|---|---|---|
| A | 1:00 PM | `T15:00:00+08:00` |
| B | 4:00 PM | `T18:00:00+08:00` |
| C | 7:00 PM (main slot) | `T21:00:00+08:00` |

**3 posts per day per channel, every day.** A 3-day batch = **9 posts per channel** (fits the 10-post queue limit).
Put the strongest post in the 7:00 PM slot (Sikiboo page: the daily Reel; Group: a graphic).

## How many to schedule (never exceed 10 queued per channel)
1. `list_posts` with `status: ["scheduled"]` for each channel. Count = queued.
2. Start date = the Malaysia date after the latest scheduled post on that channel; if none are queued, start today, skipping any slot less than 1 hour from now.
3. Fill all 3 slots day by day until the channel has 10 queued or 3 days are covered. Free slots = 10 − queued. Never leave a day with fewer than 3 posts unless the 10-post limit stops you.

## Content rules
- Language: **Bangla + English mix** (Bangla sentences, English IELTS/academic terms), like week1/posts.md. Friendly, helpful, emoji bullets, 3–5 hashtags.
- **Sikiboo page** = IELTS only: Writing (Task 1 & 2), Speaking (Parts 1–3, cue cards), Reading (question types), Listening (traps/question types), vocabulary, grammar, time management, practice questions, myths. End some posts with an engagement question.
- **Group** = study in Malaysia + IELTS: visa/EMGS process, documents, intakes, choosing universities, scholarships (general), accommodation & living tips, part-time work rules (only if verified this run), scam warnings, Q&A prompts, IELTS tips, sharing Sikiboo tips. Brand: Uniapply Online × Sikiboo.
- **Sikiboo page: exactly 1 Reel every day** (owner's rule, 16 Dec 2026), normally in the 7:00 PM slot. If the 10-post limit leaves a day only partly filled, put that day's Reel in one of the slots you can fill; if a day already has a Reel queued or sent, don't add a second.
- Per channel per batch of 9: Sikiboo ≈ 3 Reels (1 per day) + 2–3 graphics + 3–4 text. Group ≈ 2 graphics + 7 text (Reel optional — may reuse the page Reel as a normal video post).
- **Facts:** Never invent numbers, fees, deadlines or rules. For any Malaysia-specific fact, WebSearch it this run and keep it general ("প্রায়", "সাধারণত", "check the university's official website"). No specific fees unless verified from an official source this run.
- **No repeats:** read `topics_log.md` first; pick topics not used in the last 60 entries. Append every new post's topic to it.

## Media pipeline (run from /home/claude/sikiboo-media)
Setup once per run:
```bash
mkdir -p ~/.fonts && cp tools/fonts/*.ttf ~/.fonts/ && fc-cache -f
python3 -c "import playwright" || pip install --break-system-packages playwright
```
1. Write `batches/YYYY-MM-DD/spec.json` (format documented at the top of `tools/render.py`; graphics `brand` = "sikiboo" for page, "uniapply" for group; 3–4 items per graphic; keep text short so it fits).
2. `python3 tools/render.py batches/D/spec.json batches/D` → PNGs. Look at every PNG (Read tool) and fix overflow/cut-off text before continuing.
3. Each Reel (5 slides → 20.5 s with original music + whooshes; videos MUST have sound):
   ```bash
   cd batches/D && python3 ../../tools/make_music.py NAME_music.wav 20.5 4.25,8.25,12.25,16.25 $RANDOM \
     && ../../tools/make_reel.sh NAME NAME.mp4 && rm NAME_[0-4].png NAME_music.wav
   ```
4. Commit and push: `git add -A && git commit -m "Batch D" && git -c push.negotiate=true push origin main`.
5. Public URL: `https://raw.githubusercontent.com/jubayer27/sikiboo-media/main/batches/D/FILE`. Wait ~30 s after push, then `upload_asset` (organizationId above, url, name). Poll `list_assets` until `ready`.
6. `create_post` with `mode: "customScheduled"`, `dueAt`, correct `schedulingType`, `metadata.facebook.type`, and `assets` (`{image:{id, metadata:{altText}}}` or `{video:{id}}`).

## Finish
- Save captions to `batches/D/posts.md`, update `topics_log.md`, commit and push.
- Verify with `list_posts` that each channel has ≤10 scheduled and no `error` posts.
- Final message: a short table (date, time BD, channel, topic, media type) and any problems.
- If GitHub push or Buffer fails, schedule text-only posts for the free slots instead, and say so clearly.
