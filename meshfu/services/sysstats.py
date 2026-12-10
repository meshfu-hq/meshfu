"""What this machine and the processes MeshFu runs cost: the figures behind the Resources plugin (ctx.stats and
ctx.server_stats, scope stats:read). Raw figures only (processor ticks, memory, disk); the plugin works out shares
and keeps the history.

Processor figures of containers are shares of ONE core, as the container tool gives them: 100 % is one core fully
busy, and a machine with eight cores has 800 % to give.
"""
import os, shutil

TICKS = os.sysconf("SC_CLK_TCK") if hasattr(os, "sysconf") else 100


def _cpu_ticks(pid):
    try:
        with open("/proc/%d/stat" % pid) as fh:
            f = fh.read().rsplit(")", 1)[1].split()
        return int(f[11]) + int(f[12])              # user and system time of the process
    except (OSError, IndexError, ValueError):
        return None


def _rss_mb(pid):
    try:
        for line in open("/proc/%d/status" % pid):
            if line.startswith("VmRSS:"):
                return round(int(line.split()[1]) / 1024, 1)
    except OSError:
        pass
    return None


def _machine_ticks():
    try:
        f = [int(x) for x in open("/proc/stat").readline().split()[1:8]]
        return sum(f), f[3] + f[4]                  # all, idle (with waiting for disk)
    except (OSError, ValueError, IndexError):
        return None, None


def _memory():
    try:
        rows = dict(line.split(":", 1) for line in open("/proc/meminfo"))
        mb = lambda k: int(rows[k].split()[0]) / 1024
        return round(mb("MemTotal")), round(mb("MemTotal") - mb("MemAvailable"))
    except (OSError, KeyError, ValueError):
        return None, None


def parse_size(text):
    """'305.8MiB' or '2.9GiB' (as the container tool writes memory) -> megabytes."""
    text = (text or "").strip()
    for unit, k in (("GiB", 1024), ("MiB", 1), ("KiB", 1 / 1024), ("GB", 953.67), ("MB", 0.9537), ("kB", 0.00095), ("B", 1 / 1048576)):
        if text.endswith(unit):
            try:
                return round(float(text[:-len(unit)]) * k, 1)
            except ValueError:
                return None
    return None


def snapshot(store, host, data_dir, names=None):
    """{"tick_hz", "machine": {...}, "processes": [{id, name, kind, running, memory_mb, ticks}]} at this moment."""
    procs = [{"id": "server", "name": "MeshFu server", "kind": "server", "kind_name": "Server", "running": True, "memory_mb": _rss_mb(os.getpid()), "ticks": _cpu_ticks(os.getpid()), "pid_key": os.getpid()}]
    for r in store.radios():
        p = host.get(r["id"])
        pid = p.proc.pid if p is not None and getattr(p, "proc", None) is not None and p.proc.returncode is None else None
        procs.append({"id": r["id"], "name": r.get("label") or r["id"], "kind": r["protocol"], "kind_name": (names or {}).get(r["protocol"], r["protocol"]), "running": pid is not None,
                      "memory_mb": _rss_mb(pid) if pid else None, "ticks": _cpu_ticks(pid) if pid else None, "pid_key": pid})
    total, idle = _machine_ticks()
    mem_total, mem_used = _memory()
    try:
        disk = shutil.disk_usage(data_dir)
        disk_free, disk_total = round(disk.free / 1024 ** 3, 1), round(disk.total / 1024 ** 3, 1)
    except OSError:
        disk_free = disk_total = None
    try:
        load = round(os.getloadavg()[0], 2)
    except OSError:
        load = None
    return {"tick_hz": TICKS, "processes": procs,
            "machine": {"cores": os.cpu_count() or 1, "ticks": total, "idle_ticks": idle, "load": load, "memory_total_mb": mem_total,
                        "memory_used_mb": mem_used, "disk_free_gb": disk_free, "disk_total_gb": disk_total}}


def servers(takadmin):
    """Every server MeshFu manages (TAK, voice, video), with its containers' figures: (servers, note). One call to
    the container tool for all of them, which takes a second or two."""
    conf = takadmin.conf()
    names = [n for s in conf["servers"] for n in s["containers"]]
    if not names:
        return [], ""
    from .takadmin import TakAdminError, KINDS
    try:
        out = takadmin._d("stats", "--no-stream", "--format", "{{.Name}}|{{.CPUPerc}}|{{.MemUsage}}", timeout=30, check=False)
    except TakAdminError as e:
        return [], str(e)
    seen = {}
    for line in out.splitlines():
        f = line.split("|")
        if len(f) == 3:
            try:
                cpu = float(f[1].strip().rstrip("%"))
            except ValueError:
                cpu = None
            seen[f[0]] = (cpu, parse_size(f[2].split("/")[0]))
    out = []
    for s in conf["servers"]:
        boxes = [{"name": n, "running": n in seen, "cpu": seen[n][0] if n in seen else None, "memory_mb": seen[n][1] if n in seen else None} for n in s["containers"]]
        out.append({"id": s["id"], "name": s["name"], "kind": s["kind"], "kind_name": KINDS[s["kind"]]["name"], "containers": boxes,
                    "running": sum(1 for b in boxes if b["running"]), "memory_mb": round(sum(b["memory_mb"] or 0 for b in boxes), 1), "cpu": round(sum(b["cpu"] or 0 for b in boxes), 1)})
    return out, ""
