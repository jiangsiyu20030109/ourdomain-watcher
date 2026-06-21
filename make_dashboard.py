#!/usr/bin/env python3
"""
Build a simple status web page (site/index.html) from the watcher's state file.
Run after ourdomain_watcher.py; the GitHub Pages job publishes the result.
"""

import html
import json
import os
from datetime import datetime, timezone
from pathlib import Path

URL = (
    "https://southeast-thisisourdomain.securerc.co.uk/"
    "onlineleasing/ourdomain-amsterdam-south-east/floorplans.aspx"
)
STATE_FILE = Path(os.environ.get("WATCHER_STATE", "watcher_state.json"))

try:
    from zoneinfo import ZoneInfo
    TZ = ZoneInfo("Europe/Amsterdam")
except Exception:
    TZ = timezone.utc


def fmt(iso: str | None) -> str:
    if not iso:
        return "—"
    try:
        return datetime.fromisoformat(iso).astimezone(TZ).strftime("%a %d %b %Y, %H:%M")
    except Exception:
        return iso


def main() -> None:
    entry = {}
    try:
        data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        entry = data.get(URL, {})
    except Exception:
        pass

    available = entry.get("available") or []
    checked = fmt(entry.get("checked"))
    last_when = fmt(entry.get("last_available_at"))
    last_units = entry.get("last_available_units") or []

    if available:
        banner_class, banner_icon = "ok", "✅"
        banner_text = "AVAILABLE NOW"
        units_html = "".join(f"<li>{html.escape(u)}</li>" for u in available)
        units_block = f"<ul class='units'>{units_html}</ul>"
    else:
        banner_class, banner_icon = "none", "—"
        banner_text = "Nothing available right now"
        units_block = ""

    if entry.get("last_available_at"):
        hist_value = last_when + (
            f" — {html.escape(', '.join(last_units))}" if last_units else "")
    else:
        hist_value = "None yet since monitoring began"

    page = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Cache-Control" content="no-cache, no-store, must-revalidate">
<meta http-equiv="Pragma" content="no-cache">
<title>OurDomain South East — availability</title>
<style>
  :root {{ color-scheme: light dark; }}
  * {{ box-sizing: border-box; }}
  body {{ margin:0; font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;
         background:#0f172a; color:#e2e8f0; display:flex; min-height:100vh;
         align-items:center; justify-content:center; padding:24px; }}
  .card {{ width:100%; max-width:520px; background:#1e293b; border-radius:20px;
          padding:32px; box-shadow:0 20px 50px rgba(0,0,0,.35); }}
  h1 {{ font-size:18px; font-weight:600; margin:0 0 20px; color:#94a3b8; letter-spacing:.3px; }}
  .banner {{ border-radius:14px; padding:24px; text-align:center; margin-bottom:22px; }}
  .banner .icon {{ font-size:44px; line-height:1; }}
  .banner .text {{ font-size:22px; font-weight:700; margin-top:8px; }}
  .banner.ok {{ background:linear-gradient(135deg,#16a34a,#15803d); color:#fff; }}
  .banner.none {{ background:#334155; color:#cbd5e1; }}
  .units {{ list-style:none; margin:0 0 22px; padding:0; }}
  .units li {{ background:#0b3d2e; border:1px solid #16a34a; color:#bbf7d0; font-weight:600;
              padding:12px 16px; border-radius:10px; margin-bottom:8px; font-size:17px; }}
  .row {{ display:flex; justify-content:space-between; gap:12px; padding:12px 0;
         border-top:1px solid #334155; font-size:14px; }}
  .row span:first-child {{ color:#94a3b8; }}
  .btn {{ display:block; text-align:center; margin-top:24px; background:#2563eb; color:#fff;
         text-decoration:none; font-weight:600; padding:14px; border-radius:12px; }}
  .foot {{ text-align:center; color:#64748b; font-size:12px; margin-top:18px; }}
</style>
</head>
<body>
  <div class="card">
    <h1>OurDomain Amsterdam South East — 1 &amp; 2 bedroom watch</h1>
    <div class="banner {banner_class}">
      <div class="icon">{banner_icon}</div>
      <div class="text">{banner_text}</div>
    </div>
    {units_block}
    <div class="row"><span>Last available</span><span style="text-align:right">{hist_value}</span></div>
    <div class="row"><span>Last checked</span><span>{checked}</span></div>
    <a class="btn" href="{URL}" target="_blank" rel="noopener">Open the booking page →</a>
    <div class="foot">Watches plain 1 &amp; 2 bedroom only (no Superior). Re-checks every ~5 min; this page syncs every ~15 min. Times are Amsterdam time.</div>
  </div>
  <script>setTimeout(function(){{ location.replace(location.pathname + '?t=' + Date.now()); }}, 60000);</script>
</body>
</html>"""

    out = Path("site")
    out.mkdir(exist_ok=True)
    (out / "index.html").write_text(page, encoding="utf-8")
    print(f"[ok] dashboard written (available now: {available or 'none'})")


if __name__ == "__main__":
    main()
