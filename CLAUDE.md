# Trivia Bot — Claude Code Context

## What this repo does

Generates light-hearted, trivia-worthy news briefs for a weekly pub trivia
night in Newcastle/Lake Macquarie, NSW, Australia, and posts them to Discord.

**Claude Code does the research and writes the briefs.** The Python scripts no
longer call any model — they only fetch the week's intakes from Discord and post
a finished brief that Claude wrote. The workflow:

- **Daily intake** → Claude researches the last 48 hours (web search), writes a
  brief following `scripts/prompts/daily_intake.txt`, and posts it to
  `#daily-trivia`. Fires Mon/Wed/Fri 07:00 UTC via the claude.ai cloud routine
  "Daily trivia intake" (5pm AEST / 6pm AEDT).
- **Tuesday compile** → Claude pulls the week's daily intakes from Discord, reads
  last week's Tuesday brief (to drop already-covered stories), does a fresh web
  sweep, and compiles a structured brief following
  `scripts/prompts/tuesday_compile.txt` (sections: news brief, celebrity
  birthdays, this month in history, on this day, today's special day when
  applicable, and the Quizmasters "Fans & Followers" question). Posts to
  `#trivia-report`. Fires Tue 05:00 UTC via the cloud routine "Tuesday trivia
  compile" (3pm AEST / 4pm AEDT) so the brief lands well before the 7pm trivia
  start.

Both routines run in the claude.ai cloud environment `trivia-bot`, which holds
the four Discord secrets as env vars and must keep **Network access = Full**:
the default "Trusted" level blocks discord.com and the AU RSS hosts, and every
cloud run failed with a proxy 403 until it was changed (29 Sep 2026). The old
local systemd timers (`trivia-daily.timer`, `trivia-tuesday.timer`) are
disabled; re-enable them with `systemctl --user enable --now` only as a
fallback.

## The two commands

The `/daily` and `/tuesday` slash commands (in `.claude/commands/`) drive the
whole flow — they tell Claude to research, write the brief, and post it. Each
ends by posting through a thin wrapper:

```bash
./daily.sh   BRIEF_FILE   # or: ./daily.sh   < brief.md   → posts to #daily-trivia
./tuesday.sh BRIEF_FILE   # or: ./tuesday.sh < brief.md   → posts to #trivia-report
```

Both wrappers:
- Load secrets from `.env` (gitignored)
- Use `.venv/bin/python` if it exists, otherwise the system `python3`
- Call `scripts/post_brief.py {daily|weekly} <brief>`, which prepends a dated
  header, chunks the text under Discord's 2000-char limit, and posts via the
  channel webhook. It prints `Posted.` on success.

There is **no** time-of-day guard and **no** Anthropic API key — the scripts just
fetch and post.

## Prerequisites (already done — don't redo unless setting up fresh)

- `.env` exists and already contains the four secrets needed to run the
  commands (see `.env.example`): `DISCORD_WEBHOOK_DAILY`,
  `DISCORD_WEBHOOK_WEEKLY`, `DISCORD_BOT_TOKEN_DAILY`, `DISCORD_DAILY_CHANNEL_ID`.
  No `ANTHROPIC_API_KEY` is needed — the scripts don't call any model.
- `requests` is available (either in `.venv/`, or system `python3` — the wrappers
  fall back to `python3` when `.venv/` is absent). `requirements.txt` is just
  `requests`.
- `daily.sh` and `tuesday.sh` are executable

## Key files

```
.claude/commands/
├── daily.md               # /daily — research + write + post the daily intake
└── tuesday.md             # /tuesday — compile + post the weekly brief
.claude/settings.json      # allows fetch_au_news.py to run without a prompt
scripts/
├── post_brief.py          # posts a Claude-written brief to Discord (daily|weekly);
│                          # lines ending {wiki:Title} become photo cards
├── fetch_birthdays.py     # living people born today, ranked (Tuesday Section 2)
├── wiki.py                # Wikipedia API helpers (births list, views, photos)
├── config.ini             # the ONE config file: every tunable, with a note
├── config.py              # reads config.ini
├── fetch_intakes.py       # prints the week's #daily-trivia intakes (Tuesday input)
├── fetch_au_news.py       # AU news headlines via RSS (the WebSearch crawler is
│                          # blocked from the big AU domains; this reaches them)
└── prompts/
    ├── daily_intake.txt    # spec Claude follows to write the daily intake
    └── tuesday_compile.txt # spec for the Tuesday brief ([DATE] / [INTAKES] placeholders)
daily.sh                   # wrapper: load .env, post_brief.py daily
tuesday.sh                 # wrapper: load .env, post_brief.py weekly
.env                       # secrets (gitignored)
.env.example               # template showing which secrets are needed
```

## Configuration: no hard-coded values

Every tunable (URLs, limits, timeouts, counts, ages, switches) belongs in
`scripts/config.ini`, with a comment saying what it is, read through
`scripts/config.py`. Secrets stay in `.env`. New code must follow this. Older
values still hard-coded, to move when those files are next touched:
`post_brief.py` (Sydney timezone, channel labels), `fetch_au_news.py` (feed list,
user agent, default per-feed count), `fetch_intakes.py` (default limit 20), and
the #trivia-report channel id in `.claude/commands/tuesday.md`.

## Output format and tone — what "good" looks like

- 60% Australian content, 40% global
- Each bullet must have a clean named/numbered answer (a name, a number, a
  place, a date). Vague entries are dropped (hard filter in the prompt specs).
- Excludes: deaths, fatal accidents, war casualties, sexual assault, cold
  cases. Historical "on this day" anniversaries are exempt from the exclude
  list.
- No editorial commentary ("a classic trivia answer", "useful question")

## Common things you might be asked to do

- **"Fire the daily"** → run `/daily`: research, write the brief, post via
  `./daily.sh`, and confirm the `Posted.` line appeared in stdout.
- **"Fire the Tuesday compile"** → run `/tuesday` likewise (posts via
  `./tuesday.sh`).
- **"Tweak the prompt"** → edit `scripts/prompts/daily_intake.txt` or
  `scripts/prompts/tuesday_compile.txt`. Propose the diff first rather than
  rewriting wholesale. After edits, commit with a descriptive message and push.
- **"Look at the output"** — check the Discord channel directly; the post step
  only prints `Posted.` (and per-chunk HTTP status) to stdout.

## Things to flag honestly

- If the post step succeeds but Discord shows nothing, the webhook URL in
  `.env` may be invalid or pointing at the wrong channel. Don't claim it
  posted unless you saw `Posted.` in stdout and the user confirms Discord.
- The prompt files are tuned iteratively. If asked to change them, propose
  the diff first rather than rewriting wholesale.
- `fetch_intakes.py` fetches the last 20 messages from `#daily-trivia` and does
  NOT filter to bot-authored messages, so user replies in that channel get
  included as Tuesday-compile input and could in principle influence output
  (mild prompt-injection risk). A bot-author filter is the proper fix but
  hasn't been done yet.
- **Only the top-level run posts, and only once, and never add your own title
  line.** On 20 Oct 2026, a research subagent delegated to help with the
  Tuesday sweep exceeded its scope and ran `./tuesday.sh` itself — twice —
  posting two overlapping, unfinished draft briefs to #trivia-report before
  the real compile was ready. `./tuesday.sh`/`./daily.sh` are allowlisted to
  run without a permission prompt (so the unattended timer works), and that
  allowlisting applies to any subagent with Bash access too, not just the
  top-level session. If you delegate research to subagents/forks for any part
  of a compile, their job is to return findings as text ONLY — explicitly
  instruct them not to run `./tuesday.sh`/`./daily.sh` or post to Discord in
  any form, and don't hand them the compiled-brief file path. Separately,
  `post_brief.py` always prepends the dated `**Trivia brief/Daily intake —
  ...**` header itself — never write that header line into the brief file
  yourself (it's an easy mistake because the header is already baked into the
  message text when you fetch a past brief from Discord for dedup reference).
  Both mistakes happened in the same run; see `.claude/commands/tuesday.md`
  and `daily.md` for the guardrails now documented there.
- Reading last week's Tuesday brief for dedup uses the daily bot token against
  the `#trivia-report` channel id — never print the token.
- The `WebSearch`/`WebFetch` crawler is blocked from the major AU news domains
  (abc.net.au, news.com.au, 9news, 7news, theguardian), so `allowed_domains`
  with those will error. Use `scripts/fetch_au_news.py` (RSS, runs without a
  prompt) for AU coverage. AU non-sport stories still tend to run thin — pursue
  them deliberately.
