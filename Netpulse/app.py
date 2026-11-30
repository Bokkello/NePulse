"""NetPulse - local network diagnostics. Run: python app.py  ->  http://127.0.0.1:5000"""
import csv, io, ipaddress, platform, random, re, subprocess, threading, time
from datetime import datetime, timedelta
from flask import Flask, jsonify, request, send_from_directory, Response

app = Flask(__name__, static_folder="static")
WIN = platform.system() == "Windows"
HOST_RE = re.compile(r"^(?=.{1,253}$)([a-zA-Z0-9]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)*[a-zA-Z0-9]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?$")
FLAGS = 0x08000000 if WIN else 0  # CREATE_NO_WINDOW

def valid_target(t):
    t = (t or "").strip()
    if not t or t.startswith("-"):
        raise ValueError("Enter a hostname or IP address.")
    try:
        ipaddress.ip_address(t); return t
    except ValueError:
        pass
    if HOST_RE.match(t): return t
    raise ValueError("That is not a valid hostname or IP address.")

def run(args, timeout=60):
    # Fixed argument lists only: no shell, so user input can never become a command.
    try:
        p = subprocess.run(args, capture_output=True, text=True, timeout=timeout, creationflags=FLAGS)
        return p.stdout + p.stderr
    except FileNotFoundError:
        raise ValueError(f"'{args[0]}' is not available on this system.")
    except subprocess.TimeoutExpired:
        raise ValueError("The command timed out.")

def parse_ping(out, sent):
    times = [float(x) for x in re.findall(r"(?:time|tijd|zeit)[=<]\s*([\d.]+)\s*ms", out, re.I)]
    recv = len(times)
    d = dict(sent=sent, received=recv, lost=sent - recv, loss_pct=round((sent - recv) / sent * 100, 1),
             min=min(times) if times else None, max=max(times) if times else None,
             avg=round(sum(times) / recv, 1) if recv else None, raw=out.strip())
    return d

def do_ping(target, count=4):
    args = ["ping", "-n", str(count), "-w", "2000", target] if WIN else ["ping", "-c", str(count), "-W", "2", target]
    return parse_ping(run(args, 30 + count * 3), count)

def do_trace(target):
    args = ["tracert", "-d", "-h", "20", "-w", "1500", target] if WIN else ["traceroute", "-n", "-m", "20", "-w", "2", target]
    out = run(args, 120)
    hops = []
    for line in out.splitlines():
        m = re.match(r"\s*(\d+)\s+(.*)", line)
        if not m: continue
        rest = m.group(2)
        ip = re.findall(r"\b(?:\d{1,3}\.){3}\d{1,3}\b", rest)
        rtts = [float(x) for x in re.findall(r"<?(\d+(?:\.\d+)?)\s*ms", rest)]
        hops.append(dict(hop=int(m.group(1)), ip=ip[-1] if ip else None, rtts=rtts, timeout=not ip))
    return dict(hops=hops, raw=out.strip())

def do_dns(name):
    out = {}
    t0 = time.perf_counter()
    try:
        import socket
        ips = sorted({a[4][0] for a in socket.getaddrinfo(name, None)})
        out["system"] = dict(ok=True, ips=ips, ms=round((time.perf_counter() - t0) * 1000, 1))
    except Exception as e:
        out["system"] = dict(ok=False, error=str(e), ms=round((time.perf_counter() - t0) * 1000, 1))
    servers = {}
    for label, s in (("Google", "8.8.8.8"), ("Cloudflare", "1.1.1.1"), ("Quad9", "9.9.9.9")):
        t0 = time.perf_counter()
        try:
            text = run(["nslookup", name, s], 15)
            ips = re.findall(r"Address(?:es)?:\s*([\d.]+)", text.split("Name:")[-1]) if "Name:" in text else []
            servers[label] = dict(server=s, ok=bool(ips), ips=ips, ms=round((time.perf_counter() - t0) * 1000, 1))
        except ValueError as e:
            servers[label] = dict(server=s, ok=False, error=str(e), ms=None)
    out["servers"] = servers
    return out

# ---------- simulated dataset (always labelled as simulated) ----------
SCENARIOS = {
    "normal":      dict(lat=(14, 22), loss=0.0, label="Normal connectivity"),
    "high_latency":dict(lat=(180, 320), loss=0.5, label="High latency"),
    "packet_loss": dict(lat=(25, 60), loss=14.0, label="Packet loss"),
    "dns_failure": dict(lat=(15, 25), loss=0.0, label="DNS resolution failure"),
    "unreachable": dict(lat=None, loss=100.0, label="Unreachable destination"),
}
def simulate(scn, points=96):
    s = SCENARIOS[scn]; rnd = random.Random(hash(scn) & 0xffff)
    now = datetime.now().replace(second=0, microsecond=0); rows = []
    for i in range(points):
        ts = now - timedelta(minutes=30 * (points - 1 - i))
        lat = None if s["lat"] is None else round(rnd.uniform(*s["lat"]) + (8 if 8 <= ts.hour <= 18 else 0), 1)
        loss = min(100, max(0, round(s["loss"] * rnd.uniform(0.3, 1.7), 1)))
        rows.append(dict(t=ts.isoformat(timespec="minutes"), latency=lat, loss=loss))
    return rows

# ---------- monitoring ----------
HOSTS, LOCK = {}, threading.Lock()
STATE = dict(paused=False)
def poll_loop():
    while True:
        time.sleep(2)
        if STATE["paused"]: continue
        with LOCK: due = [h for h in HOSTS.values() if time.time() - h["_last"] >= h["interval"]]
        for h in due:
            h["_last"] = time.time()
            try: r = do_ping(h["address"], 2)
            except Exception: continue
            ok = r["received"] > 0
            h["history"].append(dict(t=datetime.now().isoformat(timespec="seconds"), latency=r["avg"], loss=r["loss_pct"], up=ok))
            h["history"] = h["history"][-200:]
            h["last_check"] = h["history"][-1]["t"]
threading.Thread(target=poll_loop, daemon=True).start()

def host_view(h):
    hs = h["history"]; lats = [x["latency"] for x in hs if x["latency"] is not None]
    avail = round(sum(x["up"] for x in hs) / len(hs) * 100, 1) if hs else None
    alerts = []
    if hs:
        last = hs[-1]
        if not last["up"]: alerts.append("Host is not responding")
        if last["latency"] and last["latency"] > h["max_latency"]: alerts.append(f"Latency above {h['max_latency']} ms")
        if last["loss"] > h["max_loss"]: alerts.append(f"Packet loss above {h['max_loss']}%")
    return {k: v for k, v in h.items() if not k.startswith("_") and k != "history"} | dict(
        availability=avail, avg_latency=round(sum(lats) / len(lats), 1) if lats else None,
        loss=round(sum(x["loss"] for x in hs) / len(hs), 1) if hs else None, alerts=alerts, series=hs[-40:])

# ---------- routes ----------
@app.get("/")
def index(): return send_from_directory("static", "index.html")

def guarded(fn):
    try: return jsonify(fn())
    except ValueError as e: return jsonify(error=str(e)), 400

@app.post("/api/ping")
def api_ping():
    j = request.get_json(force=True)
    return guarded(lambda: do_ping(valid_target(j.get("target")), min(max(int(j.get("count", 4)), 1), 20)) | dict(live=True))
@app.post("/api/trace")
def api_trace(): return guarded(lambda: do_trace(valid_target(request.get_json(force=True).get("target"))) | dict(live=True))
@app.post("/api/dns")
def api_dns(): return guarded(lambda: do_dns(valid_target(request.get_json(force=True).get("target"))) | dict(live=True))

@app.get("/api/sim/<scn>")
def api_sim(scn):
    if scn not in SCENARIOS: return jsonify(error="Unknown scenario"), 404
    rows = simulate(scn); lats = [r["latency"] for r in rows if r["latency"] is not None]
    return jsonify(simulated=True, label=SCENARIOS[scn]["label"], series=rows, dns_ok=scn != "dns_failure", reachable=scn != "unreachable",
        stats=dict(avg=round(sum(lats)/len(lats),1) if lats else None, min=min(lats) if lats else None, max=max(lats) if lats else None,
                   loss=round(sum(r["loss"] for r in rows)/len(rows),1)))

@app.get("/api/hosts")
def hosts():
    with LOCK: return jsonify(hosts=[host_view(h) for h in HOSTS.values()], paused=STATE["paused"])
@app.post("/api/hosts")
def add_host():
    j = request.get_json(force=True)
    try:
        addr = valid_target(j.get("address")); name = (j.get("name") or addr).strip()[:40]
        interval = min(max(int(j.get("interval", 60)), 30), 3600)  # never poll faster than 30 s
        h = dict(id=str(int(time.time()*1000)), name=name, address=addr, interval=interval, max_latency=int(j.get("max_latency", 150)),
                 max_loss=float(j.get("max_loss", 5)), last_check=None, history=[], _last=0)
    except (ValueError, TypeError) as e: return jsonify(error=str(e)), 400
    with LOCK: HOSTS[h["id"]] = h
    return jsonify(ok=True)
@app.delete("/api/hosts/<hid>")
def del_host(hid):
    with LOCK: HOSTS.pop(hid, None)
    return jsonify(ok=True)
@app.post("/api/pause")
def pause():
    STATE["paused"] = bool(request.get_json(force=True).get("paused")); return jsonify(STATE)

@app.post("/api/export/csv")
def export_csv():
    rows = request.get_json(force=True).get("rows", [])
    buf = io.StringIO(); w = csv.writer(buf); w.writerow(["time", "latency_ms", "packet_loss_pct", "source"])
    for r in rows: w.writerow([r.get("t"), r.get("latency"), r.get("loss"), r.get("source", "")])
    return Response(buf.getvalue(), mimetype="text/csv", headers={"Content-Disposition": "attachment; filename=netpulse.csv"})

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False)
