"""Local web dashboard for the OSINT agent.

Serves a live alert feed on 127.0.0.1 only (never exposed to the network).
Standard library http.server -- no framework, no tokens.
"""

import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def _read_json(path, fallback):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return fallback


def _tension_label(index):
    if index >= 8:
        return "SEVERE"
    if index >= 4:
        return "HIGH"
    if index >= 1.5:
        return "ELEVATED"
    if index > -1.5:
        return "STABLE"
    if index > -4:
        return "EASING"
    return "DE-ESCALATING"


def _state_payload(state_path, alerts_path):
    state = _read_json(state_path, {})
    alerts = _read_json(alerts_path, [])
    index = float(state.get("tension_index", 0.0))
    return json.dumps(
        {
            "tension_index": index,
            "tension_label": _tension_label(index),
            "tension_history": state.get("tension_history", [])[-200:],
            "last_run": state.get("last_run", ""),
            "cycles": state.get("cycles", 0),
            "total_alerts": state.get("total_alerts", 0),
            "alerts": alerts[:200],
        }
    )


def _make_handler(data_dir):
    state_path = os.path.join(data_dir, "state.json")
    alerts_path = os.path.join(data_dir, "alerts.json")

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):  # silence per-request logging
            pass

        def _send(self, code, body, ctype):
            data = body.encode("utf-8") if isinstance(body, str) else body
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            try:
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def do_GET(self):
            if self.path in ("/", "/index.html"):
                self._send(200, _PAGE, "text/html; charset=utf-8")
            elif self.path.startswith("/api/state"):
                self._send(200, _state_payload(state_path, alerts_path),
                           "application/json")
            else:
                self._send(404, '{"error":"not found"}', "application/json")

    return Handler


def start_dashboard(port, data_dir):
    """Start the dashboard server in a daemon thread. Returns the server."""
    server = ThreadingHTTPServer(("127.0.0.1", port), _make_handler(data_dir))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>OSINT Event Alert Agent</title>
<style>
  :root { color-scheme: dark; }
  body { margin:0; background:#0d1117; color:#e6edf3;
         font-family:-apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif; }
  header { padding:18px 24px; border-bottom:1px solid #21262d; display:flex;
           align-items:center; justify-content:space-between; flex-wrap:wrap; gap:12px; }
  h1 { font-size:18px; margin:0; font-weight:600; }
  .sub { color:#8b949e; font-size:12px; margin-top:4px; }
  .gauge { text-align:right; }
  .gauge .label { font-size:22px; font-weight:700; }
  .gauge .idx { font-size:11px; color:#8b949e; }
  main { padding:20px 24px; max-width:1000px; margin:0 auto; }
  .stats { display:flex; gap:14px; flex-wrap:wrap; margin-bottom:18px; }
  .stat { background:#161b22; border:1px solid #21262d; border-radius:8px;
          padding:10px 14px; font-size:12px; color:#8b949e; }
  .stat b { display:block; font-size:18px; color:#e6edf3; margin-top:2px; }
  .filters { margin-bottom:14px; }
  .filters button { background:#161b22; color:#e6edf3; border:1px solid #30363d;
    border-radius:14px; padding:5px 12px; font-size:12px; cursor:pointer; margin-right:6px; }
  .filters button.active { background:#1f6feb; border-color:#1f6feb; }
  .alert { background:#161b22; border:1px solid #21262d; border-left-width:4px;
           border-radius:8px; padding:12px 14px; margin-bottom:10px; }
  .row1 { display:flex; gap:8px; align-items:center; flex-wrap:wrap; }
  .badge { font-size:10px; font-weight:700; padding:2px 7px; border-radius:10px;
           letter-spacing:.04em; }
  .sev-CRITICAL { background:#b62324; color:#fff; }
  .sev-HIGH { background:#bb3a0b; color:#fff; }
  .sev-MEDIUM { background:#9e6a03; color:#fff; }
  .sev-INFO { background:#1f6feb; color:#fff; }
  .cat { background:#30363d; color:#e6edf3; }
  .dir-up { color:#ff7b72; font-weight:700; font-size:12px; }
  .dir-down { color:#3fb950; font-weight:700; font-size:12px; }
  a.title { color:#e6edf3; text-decoration:none; font-weight:600; font-size:14px;
            display:block; margin:6px 0 4px; }
  a.title:hover { color:#58a6ff; }
  .meta { color:#8b949e; font-size:12px; }
  .signals { margin-top:6px; }
  .sig { display:inline-block; background:#21262d; color:#8b949e; font-size:10px;
         padding:1px 6px; border-radius:8px; margin:2px 4px 0 0; }
  .empty { color:#8b949e; text-align:center; padding:48px; }
  footer { color:#484f58; font-size:11px; text-align:center; padding:20px; }
</style>
</head>
<body>
<header>
  <div>
    <h1>OSINT Event Alert Agent</h1>
    <div class="sub" id="sub">connecting...</div>
  </div>
  <div class="gauge">
    <div class="label" id="tlabel">--</div>
    <div class="idx">US-Iran tension index</div>
  </div>
</header>
<main>
  <div class="stats" id="stats"></div>
  <div class="filters">
    <button data-f="all" class="active">All</button>
    <button data-f="US-IRAN">US-Iran</button>
    <button data-f="GLOBAL">Global</button>
  </div>
  <div id="list"><div class="empty">Loading...</div></div>
</main>
<footer>Local monitor &middot; GDELT + RSS &middot; no API keys &middot; auto-refresh 15s</footer>
<script>
let filter = "all";
const LABEL_COLOR = { SEVERE:"#ff7b72", HIGH:"#ff9b72", ELEVATED:"#d9a441",
  STABLE:"#8b949e", EASING:"#3fb950", "DE-ESCALATING":"#3fb950" };
const SEV_COLOR = { CRITICAL:"#b62324", HIGH:"#bb3a0b", MEDIUM:"#9e6a03", INFO:"#1f6feb" };

document.querySelectorAll(".filters button").forEach(b => {
  b.onclick = () => {
    filter = b.dataset.f;
    document.querySelectorAll(".filters button").forEach(x => x.classList.remove("active"));
    b.classList.add("active");
    render(window._state);
  };
});

function esc(s) {
  const d = document.createElement("div");
  d.textContent = s == null ? "" : String(s);
  return d.innerHTML;
}
function stat(label, val) {
  return '<div class="stat">' + label + '<b>' + val + '</b></div>';
}
function card(a) {
  const sev = SEV_COLOR[a.severity] || "#30363d";
  let dir = "";
  if (a.direction === "escalation") dir = '<span class="dir-up">&#9650; TENSIONS UP</span>';
  else if (a.direction === "de-escalation") dir = '<span class="dir-down">&#9660; TENSIONS DOWN</span>';
  else if (a.category === "US-IRAN") dir = '<span class="meta">&middot; developing</span>';
  const sig = (a.signals || []).map(s => '<span class="sig">' + esc(s) + '</span>').join("");
  const when = a.published ? new Date(a.published).toLocaleString()
                           : new Date(a.ts).toLocaleString();
  return '<div class="alert" style="border-left-color:' + sev + '">' +
    '<div class="row1">' +
      '<span class="badge sev-' + esc(a.severity) + '">' + esc(a.severity) + '</span>' +
      '<span class="badge cat">' + esc(a.category) + '</span>' + dir +
      (a.baseline ? '<span class="meta">(baseline)</span>' : '') +
    '</div>' +
    '<a class="title" href="' + esc(a.url) + '" target="_blank" rel="noopener">' +
      esc(a.title) + '</a>' +
    '<div class="meta">' + esc(a.source) + ' &middot; ' + esc(when) + '</div>' +
    (sig ? '<div class="signals">' + sig + '</div>' : '') +
  '</div>';
}
function render(st) {
  if (!st) return;
  window._state = st;
  const tl = document.getElementById("tlabel");
  tl.textContent = st.tension_label + "  (" + st.tension_index.toFixed(1) + ")";
  tl.style.color = LABEL_COLOR[st.tension_label] || "#e6edf3";
  document.getElementById("sub").textContent =
    "last check: " + (st.last_run ? new Date(st.last_run).toLocaleTimeString() : "--") +
    " · " + st.cycles + " cycles";
  const usIran = st.alerts.filter(a => a.category === "US-IRAN").length;
  const global = st.alerts.filter(a => a.category === "GLOBAL").length;
  document.getElementById("stats").innerHTML =
    stat("Total alerts", st.total_alerts) +
    stat("US-Iran (recent)", usIran) +
    stat("Global (recent)", global);
  const items = st.alerts.filter(a => filter === "all" || a.category === filter);
  const list = document.getElementById("list");
  list.innerHTML = items.length
    ? items.slice(0, 200).map(card).join("")
    : '<div class="empty">No alerts in this view yet -- monitoring...</div>';
}
async function tick() {
  try {
    const r = await fetch("/api/state", { cache: "no-store" });
    render(await r.json());
  } catch (e) {
    document.getElementById("sub").textContent = "agent offline";
  }
}
tick();
setInterval(tick, 15000);
</script>
</body>
</html>
"""
