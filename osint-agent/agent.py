#!/usr/bin/env python3
"""OSINT Event Alert Agent.

An autonomous local monitor that polls open sources (GDELT + RSS) on a fixed
interval and raises alerts for:

  * major global events (war, disaster, attacks, coups, ...)
  * any development that raises or lowers US-Iran tensions

Runs entirely on your machine. No API keys, no auth tokens, no accounts.

Usage:
    python3 agent.py                 # run continuously
    python3 agent.py --once          # run a single cycle and exit
    python3 agent.py --no-dashboard  # skip the local web dashboard
    python3 agent.py --reset         # clear saved state and re-baseline
"""

import argparse
import hashlib
import json
import os
import signal
import sys
import time
from datetime import datetime, timedelta, timezone

import analyzer
import dashboard
import notifier
import sources

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
CONFIG_PATH = os.path.join(BASE_DIR, "config.json")
STATE_PATH = os.path.join(DATA_DIR, "state.json")
ALERTS_PATH = os.path.join(DATA_DIR, "alerts.json")
LOG_PATH = os.path.join(DATA_DIR, "agent.log")

MAX_STORED_ALERTS = 250
MAX_HISTORY_POINTS = 2000
TENSION_DECAY = 0.995          # gentle pull back toward calm each cycle
TENSION_BOUND = 20.0


def log(message):
    line = "[%s] %s" % (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), message)
    print(line)
    sys.stdout.flush()
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except OSError:
        pass


def url_hash(url):
    return hashlib.sha1(url.encode("utf-8", errors="ignore")).hexdigest()[:16]


def _clamp(value, low, high):
    return max(low, min(high, value))


def _parse_iso(value):
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except (ValueError, AttributeError):
        return None


def load_config():
    with open(CONFIG_PATH, "r", encoding="utf-8") as fh:
        return json.load(fh)


def _read_json(path, fallback):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return fallback


def _write_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=1)
    os.replace(tmp, path)


def default_state():
    return {
        "seen": {},
        "tension_index": 0.0,
        "tension_history": [],
        "last_run": "",
        "cycles": 0,
        "baseline_done": False,
        "total_alerts": 0,
    }


def notif_title(alert):
    if alert["category"] == "US-IRAN":
        if alert["direction"] == "escalation":
            return "US-Iran: TENSIONS RISING [%s]" % alert["severity"]
        if alert["direction"] == "de-escalation":
            return "US-Iran: De-escalation [%s]" % alert["severity"]
        return "US-Iran: Developing [%s]" % alert["severity"]
    return "Major Global Event [%s]" % alert["severity"]


def run_cycle(config, state, alerts, first_run):
    """Fetch, classify, deduplicate, and deliver alerts for one cycle."""
    articles = sources.collect(config, log)
    log("collected %d articles" % len(articles))

    threshold = config.get("major_event_score_threshold", 4)
    retention = timedelta(hours=config.get("state_retention_hours", 48))
    now = datetime.now(timezone.utc)

    fresh = []
    for art in articles:
        key = url_hash(art["url"])
        if key in state["seen"]:
            continue
        state["seen"][key] = now.isoformat()
        verdict = analyzer.analyze(art, threshold)
        if not verdict:
            continue
        fresh.append(
            {
                "id": key,
                "ts": now.isoformat(),
                "title": art["title"],
                "url": art["url"],
                "source": art["source"],
                "summary": art.get("summary", ""),
                "published": art.get("published", ""),
                "origin": art.get("origin", ""),
                "category": verdict["category"],
                "severity": verdict["severity"],
                "direction": verdict["direction"],
                "tension_delta": verdict["tension_delta"],
                "score": verdict["score"],
                "signals": verdict["signals"],
                "baseline": first_run,
            }
        )

    # Decay the tension index toward neutral before applying new signals.
    state["tension_index"] = round(state["tension_index"] * TENSION_DECAY, 3)

    rank = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "INFO": 3}
    fresh.sort(key=lambda a: (rank.get(a["severity"], 9), -a["score"]))

    cap = config.get("max_alerts_per_cycle", 8)
    want_desktop = config.get("desktop_notifications", True)
    delivered = 0

    for alert in fresh:
        if alert["category"] == "US-IRAN" and alert["tension_delta"]:
            state["tension_index"] = round(
                _clamp(state["tension_index"] + alert["tension_delta"],
                       -TENSION_BOUND, TENSION_BOUND),
                3,
            )
        alerts.insert(0, alert)
        state["total_alerts"] += 1
        if not first_run and delivered < cap:
            notifier.console_alert(alert)
            if want_desktop:
                notifier.desktop_notify(notif_title(alert), alert["title"])
            notifier.terminal_bell()
            delivered += 1

    state["tension_history"].append(
        {"ts": now.isoformat(), "index": state["tension_index"]}
    )
    state["tension_history"] = state["tension_history"][-MAX_HISTORY_POINTS:]

    cutoff = now - retention
    state["seen"] = {
        k: v for k, v in state["seen"].items()
        if (_parse_iso(v) or now) > cutoff
    }

    del alerts[MAX_STORED_ALERTS:]
    state["last_run"] = now.isoformat()
    state["cycles"] += 1
    return fresh


def main():
    parser = argparse.ArgumentParser(description="OSINT Event Alert Agent")
    parser.add_argument("--once", action="store_true",
                        help="run a single cycle then exit")
    parser.add_argument("--no-dashboard", action="store_true",
                        help="do not start the local web dashboard")
    parser.add_argument("--reset", action="store_true",
                        help="clear saved state and re-establish the baseline")
    args = parser.parse_args()

    os.makedirs(DATA_DIR, exist_ok=True)

    try:
        config = load_config()
    except (OSError, ValueError) as exc:
        log("could not read config.json: %s" % exc)
        return 1

    if args.reset:
        for path in (STATE_PATH, ALERTS_PATH):
            if os.path.exists(path):
                os.remove(path)
        log("state reset -- will re-establish baseline")

    state = _read_json(STATE_PATH, None) or default_state()
    alerts = _read_json(ALERTS_PATH, None) or []
    first_run = not state.get("baseline_done", False)

    if not args.no_dashboard:
        port = config.get("dashboard_port", 8787)
        try:
            dashboard.start_dashboard(port, DATA_DIR)
            log("dashboard ready at http://127.0.0.1:%d" % port)
        except OSError as exc:
            log("dashboard could not start on port %d: %s" % (port, exc))

    interval = config.get("poll_interval_seconds", 60)
    log("OSINT agent started -- polling every %ds (Ctrl+C to stop)" % interval)
    if first_run:
        log("first run: establishing baseline (no desktop alerts this cycle)")

    stop = {"flag": False}

    def _handle_signal(signum, frame):
        stop["flag"] = True

    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)

    while not stop["flag"]:
        cycle_start = time.time()
        try:
            fresh = run_cycle(config, state, alerts, first_run)
            if first_run:
                state["baseline_done"] = True
                first_run = False
                log("baseline established: %d relevant items indexed "
                    "(monitoring for new events now)" % len(fresh))
            else:
                log("cycle %d done: %d new alert(s), tension index %.2f"
                    % (state["cycles"], len(fresh), state["tension_index"]))
            _write_json(ALERTS_PATH, alerts)
            _write_json(STATE_PATH, state)
        except Exception as exc:  # never let one bad cycle kill the agent
            log("cycle error: %s" % exc)

        if args.once:
            break

        elapsed = time.time() - cycle_start
        remaining = max(1.0, interval - elapsed)
        waited = 0.0
        while waited < remaining and not stop["flag"]:
            step = min(1.0, remaining - waited)
            time.sleep(step)
            waited += step

    log("OSINT agent stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
