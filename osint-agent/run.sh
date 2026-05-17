#!/usr/bin/env sh
# Launch the OSINT Event Alert Agent (macOS / Linux).
cd "$(dirname "$0")" || exit 1
exec python3 agent.py "$@"
