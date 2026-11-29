"""Live status page for GPU/Blender work: http://127.0.0.1:8099
Shows RunPod pods (state, price, uptime, GPU use), balance and spend since this page started, the newest rendered frames,
and the tail of the newest log. Read-only: it never starts or stops anything. Keys are read from .env and never sent to the browser.
Run: uv run python tools/live_status/status_server.py"""

import hashlib
import json
import os
import re
import subprocess
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = 8099
RENDER_DIRS = [r"E:\project-data\blender\milky-seas", r"E:\project-data\outputs\blender-test\gpu"]
THUMBS = os.path.join(os.environ.get("TEMP", "."), "live_status_thumbs")
os.makedirs(THUMBS, exist_ok=True)


def env_key(name):
    with open(r"C:\dev\project-v\.env", encoding="utf-8") as fh:
        lines = fh.readlines()
    for line in lines:
        m = re.match(r"^%s=(.*)$" % name, line.strip())
        if m:
            return m.group(1).strip().strip('"')
    return ""


RP_KEY = env_key("RUNPOD_API_KEY")
START = {"balance": None, "time": time.time()}


def runpod():
    q = "{ myself { clientBalance currentSpendPerHr pods { id name desiredStatus costPerHr machine { gpuDisplayName } runtime { uptimeInSeconds gpus { gpuUtilPercent memoryUtilPercent } } } } }"
    req = urllib.request.Request(
        "https://api.runpod.io/graphql?api_key=" + RP_KEY,
        data=json.dumps({"query": q}).encode(),
        headers={"Content-Type": "application/json", "User-Agent": "projectv-status"},
    )
    try:
        d = json.loads(urllib.request.urlopen(req, timeout=20).read())["data"]["myself"]
    except Exception as e:  # noqa: BLE001
        return {"error": type(e).__name__}
    if START["balance"] is None:
        START["balance"] = d["clientBalance"]
    pods = []
    for p in d["pods"]:
        rt = p.get("runtime") or {}
        gpu = (rt.get("gpus") or [{}])[0]
        pods.append(
            {
                "id": p["id"],
                "name": p["name"],
                "status": p["desiredStatus"],
                "price": p["costPerHr"],
                "gpu": (p.get("machine") or {}).get("gpuDisplayName"),
                "uptime_min": round((rt.get("uptimeInSeconds") or 0) / 60, 1),
                "gpu_util": gpu.get("gpuUtilPercent"),
                "vram_util": gpu.get("memoryUtilPercent"),
            }
        )
    return {
        "balance": round(d["clientBalance"], 3),
        "spend_per_hr": d["currentSpendPerHr"],
        "spent_since_start": round(START["balance"] - d["clientBalance"], 3),
        "pods": pods,
    }


def newest(paths, exts, n):
    found = []
    for root in paths:
        for dp, _, fs in os.walk(root):
            for f in fs:
                if f.lower().endswith(exts):
                    p = os.path.join(dp, f)
                    try:
                        found.append((os.path.getmtime(p), p))
                    except OSError:
                        pass
    return sorted(found, reverse=True)[:n]


def status():
    frames = [
        {
            "name": os.path.basename(p),
            "path": p,
            "age_min": round((time.time() - t) / 60, 1),
            "size_mb": round(os.path.getsize(p) / 1e6, 2),
        }
        for t, p in newest(RENDER_DIRS, (".png", ".jpg", ".jpeg"), 8)
    ]
    logs = newest(RENDER_DIRS, (".log", ".txt"), 1)
    tail = ""
    if logs:
        try:
            with open(logs[0][1], encoding="utf-8", errors="replace") as fh:
                tail = "".join(fh.readlines()[-18:])
        except OSError:
            pass
    return {
        "time": time.strftime("%H:%M:%S"),
        "runpod": runpod(),
        "frames": frames,
        "log_file": logs[0][1] if logs else "",
        "log_tail": tail,
    }


def thumb(path):
    real = os.path.realpath(path)
    if not any(real.lower().startswith(os.path.realpath(r).lower()) for r in RENDER_DIRS) or not os.path.isfile(real):
        return None
    key = os.path.join(THUMBS, hashlib.md5((real + str(os.path.getmtime(real))).encode()).hexdigest() + ".jpg")
    if not os.path.exists(key):
        from PIL import Image

        Image.MAX_IMAGE_PIXELS = None
        im = Image.open(real).convert("RGB")
        im.thumbnail((640, 640))
        im.save(key, quality=82)
    return open(key, "rb").read()


# ------------------------------------------------------------------ "What's wrong" (29 Nov 2026)
LOG_DIRS = [r"E:\project-data\logs", r"C:\dev\project-v"]
LOG_FILES = (
    "studio.log",
    "studio-worker.log",
    "media-worker.log",
    "backend.err.log",
    "studio-worker.err.log",
    "media-worker.err.log",
    "media-worker.out.log",
)
BAD = re.compile(r"\b(ERROR|CRITICAL|Traceback|Exception|FAILED|failed|refused|WARNING)\b")
_cache = {"t": 0, "v": None}
STAMP = re.compile(r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})")


def _sql_json(q):
    try:
        r = subprocess.run(
            [
                "docker",
                "exec",
                "projectv-postgres-1",
                "psql",
                "-U",
                "projectv",
                "-d",
                "projectv",
                "-tA",
                "-c",
                f"select coalesce(json_agg(t), '[]') from ({q}) t",
            ],
            capture_output=True,
            text=True,
            timeout=20,
            creationflags=0x08000000,
        )
        return json.loads(r.stdout.strip() or "[]")
    except Exception as e:  # noqa: BLE001
        return [{"error": type(e).__name__}]


def _processes():
    want = {
        "control plane (API)": r"-m studio(\s|$|\")",
        "control-plane worker": r"studio\.worker",
        "media worker": r"workers\.main",
    }
    try:
        out = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                "Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | ForEach-Object { $_.CommandLine }",
            ],
            capture_output=True,
            text=True,
            timeout=20,
            creationflags=0x08000000,
        ).stdout
    except Exception:  # noqa: BLE001
        out = ""
    return {k: bool(re.search(v, out)) for k, v in want.items()}


def _log_lines(limit=60):
    rows = []
    cutoff = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(time.time() - 2 * 86400))
    for d in LOG_DIRS:
        for f in LOG_FILES:
            path = os.path.join(d, f)
            if not os.path.isfile(path):
                continue
            try:
                with open(path, encoding="utf-8", errors="replace") as fh:
                    tail = fh.readlines()[-600:]
            except OSError:
                continue
            mt = os.path.getmtime(path)
            for i, line in enumerate(tail):
                m = STAMP.match(line)
                if (
                    not m or m.group(1) < cutoff
                ):  # only timestamped lines from the last 2 days: old untimed lines caused a false alarm
                    continue
                if BAD.search(line) and "GET /api" not in line and "POST /api" not in line:
                    rows.append({"file": f, "line": line.rstrip()[:300], "order": (m.group(1), mt, i)})
    rows.sort(key=lambda r: r["order"], reverse=True)
    for r in rows:
        r.pop("order")
    return rows[:limit]


def _power():
    """{"on_battery": bool|None, "percent": int|None}: the laptop may sleep on battery and end a GPU batch (observation A)."""
    try:
        import ctypes

        class _Status(ctypes.Structure):
            _fields_ = [("ac", ctypes.c_byte), ("flag", ctypes.c_byte), ("percent", ctypes.c_byte), ("saver", ctypes.c_byte),
                        ("life", ctypes.c_ulong), ("full", ctypes.c_ulong)]

        st = _Status()
        if not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(st)):
            return {"on_battery": None, "percent": None}
        pct = st.percent & 0xFF
        return {"on_battery": {0: True, 1: False}.get(st.ac & 0xFF), "percent": None if pct == 255 else pct}
    except Exception:  # noqa: BLE001 - not Windows, or the call failed: unknown
        return {"on_battery": None, "percent": None}


def problems():
    if time.time() - _cache["t"] < 8 and _cache["v"]:
        return _cache["v"]
    try:
        api = urllib.request.urlopen("http://127.0.0.1:8080/api/videos", timeout=5).status == 200
    except Exception:  # noqa: BLE001
        api = False
    v = {
        "time": time.strftime("%H:%M:%S"),
        "api_up": api,
        "processes": _processes(),
        "power": _power(),
        "attention": _sql_json(
            "select v.title, v.id::text as video, r.stage, r.status, left(coalesce(r.held_reason, r.summary, ''), 220) as why, "
            "to_char(coalesce(r.finished_at, r.started_at) at time zone 'Asia/Kolkata', 'DD Mon HH24:MI') as at "
            "from stage_run r join video v on v.id = r.video_id where v.archived_at is null "
            "and r.status in ('FAILED','INSPECTION_FAILED','WAITING_APPROVAL','REJECTED') "
            "and r.id = (select max(r2.id) from stage_run r2 where r2.video_id = r.video_id and r2.stage = r.stage) "
            "order by coalesce(r.finished_at, r.started_at) desc nulls last limit 25"
        ),
        "gpu_events": _sql_json(
            "select provider, pod_id, name, kind, left(coalesce(reason, ''), 160) as reason, "
            "to_char(created_at at time zone 'Asia/Kolkata', 'DD Mon HH24:MI') as at from gpu_pod_event order by created_at desc limit 8"
        ),
        "open_leases": _sql_json(
            "select pod_id, name, purpose, round(extract(epoch from now() - heartbeat_at) / 60) as min_since_heartbeat "
            "from gpu_pod_lease where released_at is null order by created_at desc limit 10"
        ),
        "spend_today": _sql_json(
            "select provider_id, round(sum(amount_inr)::numeric, 2) as inr, count(*) as calls from cost_entry "
            "where ts >= date_trunc('day', now() at time zone 'Asia/Kolkata') at time zone 'Asia/Kolkata' and provider_id not like 'zz_test%' group by 1 order by 2 desc"
        ),
        "log_lines": _log_lines(),
    }
    _cache.update(t=time.time(), v=v)
    return v


PAGE = """<!doctype html><meta charset=utf-8><title>Studio status</title>
<meta name=viewport content="width=device-width,initial-scale=1">
<style>
:root{--bg:#0b0f17;--card:#141b27;--ink:#e6edf6;--mut:#8a97aa;--ok:#4ade80;--warn:#fbbf24;--bad:#f87171;--acc:#7dd3fc}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.45 system-ui,Segoe UI,sans-serif;padding:16px 16px 40px}
h1{font-size:20px;margin:0 0 4px}.sub{color:var(--mut);font-size:13px;margin-bottom:14px}
.row{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px;margin-bottom:14px}
.card{background:var(--card);border-radius:12px;padding:14px}.k{color:var(--mut);font-size:12px;text-transform:uppercase;letter-spacing:.06em}
.v{font-size:26px;font-weight:600}.pod{display:flex;justify-content:space-between;gap:10px;padding:8px 0;border-top:1px solid #243044}
.dot{display:inline-block;width:9px;height:9px;border-radius:50%;margin-right:7px}
.frames{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:10px}.frames img{width:100%;border-radius:8px;display:block}
.frames div{font-size:12px;color:var(--mut)}pre{background:#0a0e15;border-radius:8px;padding:10px;overflow:auto;font-size:12px;max-height:260px;white-space:pre-wrap}
</style>
<h1>Live GPU and render status</h1><div class=sub id=t>loading...</div>
<div class=row id=top></div>
<div class=card><div class=k>Pods on your RunPod account</div><div id=pods></div></div><br>
<div class=card><div class=k>Newest rendered frames</div><div class=frames id=frames></div></div><br>
<h1 style="margin-top:22px">What's wrong</h1><div class=sub id=pt>checking...</div>
<div class=row id=procs></div>
<div class=card><div class=k>Videos needing attention (failed, rejected or waiting for you)</div><div id=att></div></div><br>
<div class=card><div class=k>Errors and warnings in the studio logs (newest first)</div><pre id=errs style="max-height:360px"></pre></div><br>
<div class=row><div class=card><div class=k>GPU watchdog events</div><div id=gev></div></div>
<div class=card><div class=k>Open pod leases</div><div id=lea></div></div>
<div class=card><div class=k>Spend today (studio ledger)</div><div id=spd></div></div></div>
<div class=card><div class=k>Newest render log: <span id=lf></span></div><pre id=log></pre></div>
<script>
function esc(x){return String(x??'').replace(/[&<>]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]))}
async function probs(){try{const p=await (await fetch('/api/problems')).json();
document.getElementById('pt').textContent='Checked '+p.time+' - refreshes every 10 s';
let pr='<div class=card><div class=k>Studio API (port 8080)</div><div class=v style="color:'+(p.api_up?'var(--ok)':'var(--bad)')+'">'+(p.api_up?'up':'DOWN')+'</div></div>';
for(const [k,ok] of Object.entries(p.processes)){pr+='<div class=card><div class=k>'+esc(k)+'</div><div class=v style="color:'+(ok?'var(--ok)':'var(--bad)')+'">'+(ok?'running':'NOT running')+'</div></div>'}
const pw=p.power||{};if(pw.on_battery){pr+='<div class=card style="outline:2px solid var(--bad)"><div class=k>Laptop power</div><div class=v style="color:var(--bad)">On battery'+(pw.percent!=null?' ('+pw.percent+'%)':'')+'</div><div style="color:var(--mut);font-size:13px">The laptop may sleep and end a GPU batch. Plug it in.</div></div>'}
document.getElementById('procs').innerHTML=pr;
const col={FAILED:'var(--bad)',INSPECTION_FAILED:'var(--bad)',REJECTED:'var(--warn)',WAITING_APPROVAL:'var(--acc)'};
document.getElementById('att').innerHTML=p.attention.length?p.attention.map(a=>'<div class=pod><span><span class=dot style="background:'+(col[a.status]||'var(--mut)')+'"></span><b>'+esc(a.title||a.video)+'</b> - '+esc(a.stage)+' - '+esc(a.status)+'<br><span style="color:var(--mut);font-size:13px">'+esc(a.why)+'</span></span><span style="color:var(--mut);white-space:nowrap">'+esc(a.at)+'</span></div>').join(''):'<div style="color:var(--ok);padding-top:8px">Nothing failed or waiting.</div>';
document.getElementById('errs').textContent=p.log_lines.length?p.log_lines.map(l=>'['+l.file+'] '+l.line).join('\\n'):'No errors or warnings in the logs.';
document.getElementById('gev').innerHTML=p.gpu_events.length?p.gpu_events.map(e=>'<div style="font-size:13px;padding:4px 0;border-top:1px solid #243044">'+esc(e.at)+' '+esc(e.kind)+' '+esc(e.name)+'<br><span style="color:var(--mut)">'+esc(e.reason)+'</span></div>').join(''):'<div style="color:var(--mut)">none</div>';
document.getElementById('lea').innerHTML=p.open_leases.length?p.open_leases.map(l=>'<div style="font-size:13px;padding:4px 0;border-top:1px solid #243044">'+esc(l.name)+' ('+esc(l.pod_id)+')<br><span style="color:var(--mut)">'+esc(l.purpose)+' - last heartbeat '+esc(l.min_since_heartbeat)+' min ago</span></div>').join(''):'<div style="color:var(--ok)">none open</div>';
document.getElementById('spd').innerHTML=p.spend_today.length?p.spend_today.map(x=>'<div class=pod><span>'+esc(x.provider_id)+' ('+esc(x.calls)+' calls)</span><span>Rs '+esc(x.inr)+'</span></div>').join(''):'<div style="color:var(--ok)">Rs 0 today</div>';
}catch(e){document.getElementById('pt').textContent='Problems check failed: '+e}}
probs();setInterval(probs,10000);
async function tick(){try{const d=await (await fetch('/api/status')).json();const r=d.runpod;
document.getElementById('t').textContent='Updated '+d.time+' - refreshes every 5 s - read only';
let top='';
if(r.error){top='<div class=card><div class=k>RunPod</div><div class=v style="color:var(--bad)">unreachable ('+r.error+')</div></div>'}
else{top='<div class=card><div class=k>Balance</div><div class=v>$'+r.balance+'</div></div>'
+'<div class=card><div class=k>Spent since this page opened</div><div class=v>$'+r.spent_since_start+'</div></div>'
+'<div class=card><div class=k>Spending right now</div><div class=v style="color:'+(r.spend_per_hr>0?'var(--warn)':'var(--ok)')+'">$'+r.spend_per_hr+'/h</div></div>'
+'<div class=card><div class=k>Pods running</div><div class=v style="color:'+(r.pods.length?'var(--warn)':'var(--ok)')+'">'+r.pods.length+'</div></div>'}
document.getElementById('top').innerHTML=top;
document.getElementById('pods').innerHTML=r.error?'':(r.pods.length?r.pods.map(p=>'<div class=pod><span><span class=dot style="background:var(--warn)"></span>'+p.name+' <span style="color:var(--mut)">('+p.id+')</span></span><span>'+(p.gpu||'?')+' - $'+p.price+'/h - up '+p.uptime_min+' min - GPU '+(p.gpu_util??'?')+'% - VRAM '+(p.vram_util??'?')+'%</span></div>').join(''):'<div style="color:var(--ok);padding-top:8px">No pods running. Nothing is costing money.</div>');
document.getElementById('frames').innerHTML=d.frames.length?d.frames.map(f=>'<div><img src="/thumb?p='+encodeURIComponent(f.path)+'" loading=lazy>'+f.name+'<br>'+f.age_min+' min ago - '+f.size_mb+' MB</div>').join(''):'<div>No frames yet.</div>';
document.getElementById('lf').textContent=d.log_file;document.getElementById('log').textContent=d.log_tail||'(no log yet)';
}catch(e){document.getElementById('t').textContent='Status server not answering: '+e}}
tick();setInterval(tick,5000);
</script>"""


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body, ctype):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.startswith("/api/problems"):
            self.send(200, json.dumps(problems(), default=str).encode(), "application/json")
        elif self.path.startswith("/api/status"):
            self.send(200, json.dumps(status()).encode(), "application/json")
        elif self.path.startswith("/thumb"):
            from urllib.parse import parse_qs, urlparse

            t = thumb(parse_qs(urlparse(self.path).query).get("p", [""])[0])
            self.send(200, t, "image/jpeg") if t else self.send(404, b"no", "text/plain")
        else:
            self.send(200, PAGE.encode(), "text/html; charset=utf-8")


if __name__ == "__main__":
    print(f"Live status on http://127.0.0.1:{PORT}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
