# OSINT Event Alert Agent

An autonomous, **locally-hosted** monitor that watches open sources and alerts
you to:

- **Major global events** — war, disasters, attacks, coups, mass-casualty
  incidents, ceasefires, states of emergency.
- **US–Iran tension shifts** — any minor or major development that *raises* or
  *lowers* tensions between the United States and Iran, with a running tension
  index.

It runs on **your own PC**. There are **no API keys, no auth tokens, and no
accounts** — it only uses the free, open GDELT API and public RSS feeds.

## Requirements

- Python **3.7+** (already installed on most Macs and Linux machines; on
  Windows, install from <https://python.org> and tick *"Add to PATH"*).
- No `pip install` needed — the agent uses only the Python standard library.
- An internet connection.

## Run it

macOS / Linux:

```sh
./osint-agent/run.sh
```

Windows (double-click `run.bat`, or from a terminal):

```bat
osint-agent\run.bat
```

Or directly:

```sh
python3 osint-agent/agent.py
```

Then open the dashboard: **<http://127.0.0.1:8787>**

Leave the terminal window open — that process *is* the agent. To keep it
running after you close the terminal, use `nohup ./run.sh &` (macOS/Linux) or
add `run.bat` to Task Scheduler / a startup shortcut (Windows).

## How it works

Every minute the agent:

1. **Collects** articles from the GDELT DOC 2.0 API and the configured RSS
   feeds (BBC, Al Jazeera, The Guardian, NPR, UN News, Times of Israel).
2. **Classifies** each new article with a keyword model:
   - *US–Iran*: detects Iran coverage involving the US or a known flashpoint,
     then scores escalation vs. de-escalation language to set a direction.
   - *Global*: scores weighted major-event vocabulary; anything at or above
     the threshold is flagged.
3. **Deduplicates** against the last 48 hours so you are never alerted twice
   for the same story.
4. **Alerts** you through:
   - a native **desktop notification** (macOS / Linux `notify-send` / Windows
     toast),
   - a colour-coded **terminal** line + bell,
   - the live **web dashboard**.

The **tension index** rises with escalation alerts, falls with de-escalation
alerts, and gently decays toward neutral over time. The dashboard shows it as
`STABLE` / `ELEVATED` / `HIGH` / `SEVERE` (or `EASING` / `DE-ESCALATING`).

### First run / baseline

On the very first run the agent indexes everything currently in the feeds as a
**baseline** *without* firing desktop notifications (so you are not flooded).
Those items still appear on the dashboard tagged `(baseline)`. From the next
cycle on, only genuinely new events alert you.

## Configuration

Edit `config.json`:

| Key | Meaning |
| --- | --- |
| `poll_interval_seconds` | How often to check (default `60`). |
| `dashboard_port` | Local dashboard port (default `8787`). |
| `desktop_notifications` | Set `false` for terminal/dashboard only. |
| `max_alerts_per_cycle` | Caps desktop pop-ups per cycle to avoid spam. |
| `major_event_score_threshold` | Higher = fewer, bigger global alerts. |
| `state_retention_hours` | Deduplication memory window. |
| `gdelt_queries` / `rss_feeds` | Sources — add or remove freely. |

Keyword lists (what counts as escalation, de-escalation, a major event) live
in `analyzer.py` and can be tuned directly.

## Command-line flags

```
python3 agent.py --once          # run one cycle and exit (good for testing)
python3 agent.py --no-dashboard  # terminal/desktop alerts only
python3 agent.py --reset         # wipe saved state and re-baseline
```

## Files

```
osint-agent/
  agent.py        main loop, dedup, state, tension index
  sources.py      GDELT + RSS collectors (stdlib only)
  analyzer.py     keyword classification + scoring
  notifier.py     desktop / terminal alert delivery
  dashboard.py    local web dashboard (127.0.0.1 only)
  config.json     sources and tuning
  data/           runtime state, alert history, log (auto-created, git-ignored)
```

## Notes & limits

- **Linux desktop notifications** need `notify-send` (`libnotify` /
  `libnotify-bin`). Without it you still get terminal + dashboard alerts.
- Classification is keyword-based and open-source-fed: expect occasional false
  positives/negatives. Treat alerts as leads, not verified intelligence.
- GDELT is free and key-less but may briefly rate-limit; the agent logs the
  hiccup and carries on with RSS — no crash.
- The dashboard binds to `127.0.0.1` only and is never exposed to your network.
