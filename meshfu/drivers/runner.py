"""The child process that holds one radio:  python -m meshfu.drivers.runner <protocol>

Speaks JSON, one object per line. In (stdin): {"id", "op": start|stop|call, ...}. Out (stdout): events
{"ev", "data"} and answers {"re": id, "ok", "result" | "error", "user"}. Anything a library prints goes to stderr,
so it cannot corrupt the stream."""
import json, os, sys, threading


def main():
    protocol = sys.argv[1]
    out = os.fdopen(os.dup(1), "w", buffering=1)
    os.dup2(2, 1)                       # stray prints from libraries land on stderr
    sys.stdout = sys.stderr
    lock = threading.Lock()

    def send(obj):
        with lock:
            out.write(json.dumps(obj, separators=(",", ":")) + "\n")

    from .base import RadioError, load

    def driver_class():
        """The driver: from the plugin that provides this radio kind (MESHFU_DRIVER, set by the driver host), else
        one still built into MeshFu."""
        spec = os.environ.get("MESHFU_DRIVER")
        if not spec:
            return load(protocol)
        spec = json.loads(spec)
        for p in reversed(spec.get("paths", [])):
            if p not in sys.path:
                sys.path.insert(0, p)
        import importlib
        try:
            return getattr(importlib.import_module(spec["module"]), spec["class"])
        except ImportError as e:
            raise RadioError("The %s plugin is missing part of what it needs (%s)." % (spec.get("plugin", protocol), e))
    driver = None
    for line in sys.stdin:
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        mid, op = msg.get("id"), msg.get("op")
        try:
            if op == "start":
                driver = driver_class()(msg["conn"], lambda ev, data=None: send({"ev": ev, "data": data}), msg.get("options"))
                driver.start()
                result = driver.describe()
            elif op == "stop":
                if driver:
                    driver.stop()
                send({"re": mid, "ok": True, "result": None})
                break
            elif op == "call":
                if driver is None or msg["method"] not in tuple(driver.CALLABLE) + tuple(driver.extras):
                    raise RadioError("The driver does not support %s." % msg.get("method"))
                result = getattr(driver, msg["method"])(**(msg.get("args") or {}))
            elif op == "ping":
                result = "pong"
            else:
                raise RadioError("Unknown request.")
            send({"re": mid, "ok": True, "result": result})
        except RadioError as e:
            send({"re": mid, "ok": False, "error": str(e), "user": True})
        except Exception as e:           # a driver bug must not end the process silently
            send({"re": mid, "ok": False, "error": "%s: %s" % (type(e).__name__, e), "user": False})
    os._exit(0)


if __name__ == "__main__":
    main()
