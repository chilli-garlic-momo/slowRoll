"""Read-only live dashboard: `slowroll dashboard rollout.yml`.

It never writes to Flagsmith or GitHub. A background-free cache keeps the number of
upstream calls independent of how many browsers are watching.
"""
from __future__ import annotations

import json
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable

import requests

from .config import Config
from .flagsmith import SlowrollError, segment_percent
from .health import Health
from .tick import find, segment_name, title

MAX_EVENTS = 30


def snapshot(cfg: Config, fs: Any, gh: Any, fetch: Callable[[str], Health], now: datetime) -> dict[str, Any]:
    snap: dict[str, Any] = {
        "flag": cfg.flag,
        "steps": list(cfg.steps),
        "fail_after": cfg.fail_after,
        "approval_before_step": cfg.approval_before_step,
        "health_url": cfg.health_url,
        "updated_at": now.isoformat(),
        "errors": [],
    }

    def safe(name: str, fn: Callable[[], Any], default: Any = None) -> Any:
        try:
            return fn()
        except (SlowrollError, requests.RequestException) as e:
            snap["errors"].append(f"{name}: {e if isinstance(e, SlowrollError) else type(e).__name__ + ': ' + str(e)[:160]}")
            return default

    issue = safe("github", lambda: find(cfg, gh))
    if issue is not None:
        s = issue.state
        snap.update(
            status=s.status, index=s.index, strikes=s.strikes, unknown=s.unknown,
            reason=s.reason, advanced_at=s.advanced_at, issue=issue.number,
            issue_url=f"https://github.com/{gh.repo}/issues/{issue.number}" if hasattr(gh, "repo") else None,
        )
        if s.status == "waiting":
            snap["approved"] = bool(safe("approval", lambda: gh.approved(issue.number), False))
        comments = safe("events", lambda: gh.comments(issue.number), []) or []
        snap["events"] = [
            {"text": c.get("body", ""), "at": c.get("created_at")} for c in reversed(comments[1:])
        ][:MAX_EVENTS]
    elif not snap["errors"]:
        snap["status"] = "no-issue"
        snap["events"] = []

    def flagsmith() -> dict[str, Any]:
        seg = fs.find_segment(cfg.project, segment_name(cfg))
        if seg is None:
            return {"percent": None, "override": "no segment"}
        flag = fs.get_flag(cfg.environment, fs.feature_id(cfg.project, cfg.flag))
        enabled = next((o["enabled"] for o in flag["segment_overrides"] if o["segment"]["id"] == seg["id"]), None)
        return {"percent": segment_percent(seg), "override": "none" if enabled is None else "on" if enabled else "off",
                "default_on": bool(flag["environment_default"]["enabled"])}

    snap.update(safe("flagsmith", flagsmith, {}) or {})
    h = fetch(cfg.health_url)
    snap["health"] = {"healthy": h.healthy, "detail": h.detail}
    return snap


class Cache:
    """Serves the last snapshot and refreshes it at most every `interval` seconds."""

    def __init__(self, build: Callable[[], dict[str, Any]], interval: float, clock: Callable[[], float] = time.monotonic):
        self.build, self.interval, self.clock = build, interval, clock
        self.lock = threading.Lock()
        self.value: dict[str, Any] | None = None
        self.at = 0.0

    def get(self) -> dict[str, Any]:
        with self.lock:
            if self.value is None or self.clock() - self.at >= self.interval:
                try:
                    self.value = self.build()
                except Exception as e:  # keep serving something, never crash the page
                    base = self.value or {"errors": []}
                    self.value = {**base, "errors": [f"refresh failed: {type(e).__name__}: {str(e)[:160]}"]}
                self.at = self.clock()
            return self.value


def make_server(cache: Cache, host: str, port: int) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args: Any) -> None:
            pass

        def _send(self, code: int, body: bytes, ctype: str) -> None:
            try:
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass  # the browser closed the tab mid-response; nothing to do

        def do_GET(self) -> None:
            path = self.path.split("?", 1)[0]
            if path == "/":
                self._send(200, PAGE.encode(), "text/html; charset=utf-8")
            elif path == "/api/status":
                self._send(200, json.dumps(cache.get(), separators=(",", ":")).encode(), "application/json")
            else:
                self._send(404, b"not found", "text/plain")

        def _no(self) -> None:
            self._send(405, b"read-only dashboard", "text/plain")

        do_POST = do_PUT = do_PATCH = do_DELETE = _no

    return ThreadingHTTPServer((host, port), Handler)


def serve(cfg: Config, fs: Any, gh: Any, fetch: Callable[[str], Health], host: str = "127.0.0.1", port: int = 8090, refresh: float = 10.0) -> int:
    cache = Cache(lambda: snapshot(cfg, fs, gh, fetch, datetime.now(timezone.utc)), refresh)
    server = make_server(cache, host, port)
    print(f"slowroll dashboard for {title(cfg)!r} on http://{host}:{server.server_address[1]} (read-only, refresh {refresh:g}s)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Slowroll</title>
<style>
:root{--bg:#f7f7f5;--card:#fff;--fg:#1c1c1a;--mute:#6b6b66;--line:#e3e3de;--ok:#1a7f4b;--bad:#c0392b;--warn:#b7791f;--acc:#2f5fd0}
@media (prefers-color-scheme:dark){:root{--bg:#141413;--card:#1e1e1c;--fg:#ececf0;--mute:#9a9a93;--line:#34342f;--ok:#4cc38a;--bad:#ef6a5b;--warn:#e0a84a;--acc:#7da2ff}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.5 system-ui,sans-serif}
main{max-width:860px;margin:0 auto;padding:24px 16px}
h1{font-size:20px;margin:0 0 4px}.sub{color:var(--mute);font-size:13px;margin-bottom:20px}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:16px;margin-bottom:16px}
.row{display:flex;flex-wrap:wrap;gap:12px 28px}.k{color:var(--mute);font-size:12px;text-transform:uppercase;letter-spacing:.04em}
.v{font-size:22px;font-weight:600}.pill{display:inline-block;padding:2px 10px;border-radius:99px;font-size:13px;font-weight:600;border:1px solid currentColor}
.ramping,.done,.healthy{color:var(--ok)}.halted,.unhealthy{color:var(--bad)}.waiting,.unknown,.idle{color:var(--warn)}
.steps{display:flex;gap:6px;margin-top:14px}.step{flex:1;text-align:center;padding:8px 0;border-radius:8px;border:1px solid var(--line);color:var(--mute);font-weight:600}
.step.past{background:var(--acc);border-color:var(--acc);color:#fff;opacity:.55}.step.now{background:var(--acc);border-color:var(--acc);color:#fff}
.step.gate{border-style:dashed}
ul{list-style:none;margin:0;padding:0}li{padding:8px 0;border-top:1px solid var(--line);font-size:14px;overflow-wrap:anywhere}li:first-child{border-top:0}
.t{color:var(--mute);font-size:12px}.err{color:var(--bad);font-size:13px}a{color:var(--acc)}
</style></head><body><main>
<h1 id="title">Slowroll</h1><div class="sub" id="sub">loading…</div>
<div class="card"><div class="row" id="stats"></div><div class="steps" id="steps"></div></div>
<div class="card"><div class="k" style="margin-bottom:6px">Audit trail (newest first)</div><ul id="events"></ul></div>
<div id="errs" class="err"></div>
</main>
<script>
const $=id=>document.getElementById(id);
function stat(k,v,cls){const d=document.createElement('div');const a=document.createElement('div');a.className='k';a.textContent=k;
const b=document.createElement('div');b.className='v';if(cls){const p=document.createElement('span');p.className='pill '+cls;p.textContent=v;b.appendChild(p)}else b.textContent=v;d.append(a,b);return d}
function clean(t){return (t||'').replace(/<!--.*?-->/gs,'').trim()}
async function load(){
 try{
  const s=await (await fetch('/api/status',{cache:'no-store'})).json();
  $('title').textContent='Slowroll: '+s.flag;
  $('sub').textContent='read-only view; updated '+new Date(s.updated_at||Date.now()).toLocaleTimeString()+(s.issue_url?'':'');
  if(s.issue_url){const a=document.createElement('a');a.href=s.issue_url;a.textContent=' · issue #'+s.issue;a.target='_blank';$('sub').appendChild(a)}
  const st=$('stats');st.replaceChildren();
  st.append(stat('Status',s.status||'unknown',s.status||'unknown'));
  st.append(stat('Rollout',s.percent==null?'n/a':s.percent+'%'));
  st.append(stat('Override',s.override||'n/a'));
  const h=s.health||{};const hl=h.healthy===true?'healthy':h.healthy===false?'unhealthy':'unknown';
  st.append(stat('Health',hl,hl));
  st.append(stat('Strikes',(s.strikes??0)+' / '+s.fail_after));
  if(s.status==='waiting')st.append(stat('Approval',s.approved?'approved':'needs label slowroll/approve','waiting'));
  const sb=$('steps');sb.replaceChildren();
  (s.steps||[]).forEach((p,i)=>{const d=document.createElement('div');d.className='step'+(i<s.index?' past':i===s.index?' now':'')+(p===s.approval_before_step?' gate':'');
   d.textContent=p+'%'+(p===s.approval_before_step?' ✋':'');sb.appendChild(d)});
  const ev=$('events');ev.replaceChildren();
  (s.events||[]).forEach(e=>{const li=document.createElement('li');const t=document.createElement('div');t.className='t';t.textContent=e.at?new Date(e.at).toLocaleString():'';
   const x=document.createElement('div');x.textContent=clean(e.text);li.append(t,x);ev.appendChild(li)});
  if(!(s.events||[]).length){const li=document.createElement('li');li.className='t';li.textContent='no events yet';ev.appendChild(li)}
  $('errs').textContent=(s.errors||[]).join(' | ');
 }catch(e){$('errs').textContent='dashboard cannot reach its server'}
}
load();setInterval(load,4000);
</script></body></html>
"""
