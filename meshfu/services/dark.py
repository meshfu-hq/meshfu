"""Go dark: one switch that takes MeshFu off the air and off the internet, and keeps it there until someone goes live.

Going dark, in this order:
1. Sending stops at once: people's messages are refused, scheduled and automatic ones are skipped (not saved up).
2. Each connected radio is told to stop transmitting by itself, where its firmware can (a radio left alone keeps
   sending beacons). What could not be silenced is reported, so that it can be switched off by hand.
3. Every radio is disconnected and is not reconnected. Companion containers that drive radios of their own (USB
   LoRa sticks) are told to stop every transmitter.
4. Nothing is fetched from outside: weather, online maps, web hooks. The TAK gateway is closed.

The state is stored, so a restart while dark stays dark. Going live undoes it: radios that were connected are
connected again and those that were silenced are allowed to transmit again.
"""
import asyncio, time


class Dark:
    def __init__(self, store, host, radios, tak, hub, flag):
        self.store, self.host, self.radios, self.tak, self.hub, self.flag = store, host, radios, tak, hub, flag
        self.busy = False
        self.companions = None                   # callable(on) -> report lines: the plugins' companion containers (set by the app)

    async def _companions(self, on, d):
        if self.companions:
            try:
                d["report"] += await asyncio.get_running_loop().run_in_executor(None, self.companions, on)
            except Exception as e:
                d["report"].append("Companion containers could not be told: %s" % str(e)[:120])

    def view(self):
        d = self.store.pref("dark") or {}
        return {"on": bool(d.get("on")), "by": d.get("by"), "t": d.get("t"), "report": d.get("report") or [], "busy": self.busy}

    async def go(self, on, by):
        if self.busy:
            return self.view()
        self.busy = True
        try:
            await (self._dark(by) if on else self._live(by))
        finally:
            self.busy = False
            self.hub.publish(None, "dark", self.view())
        return self.view()

    async def _dark(self, by):
        if self.flag["on"]:
            return self.view()
        self.flag["on"] = True                               # from here on nothing is sent and nothing is fetched
        d = {"on": True, "by": by, "t": time.time(), "report": [], "radios": []}
        self.store.set_pref("dark", d)
        self.hub.publish(None, "dark", self.view())
        for r in self.store.radios():
            p = self.host.get(r["id"])
            was_up = bool(r["enabled"])
            row = {"id": r["id"], "label": r.get("label") or r["id"], "was_connected": was_up, "silenced": False, "note": ""}
            if p is not None and p.status.get("state") == "connected":
                if "silence" in (p.about.get("extras") or ()):
                    try:
                        await p.call("silence", timeout=20, on=True)
                        row["silenced"], row["note"] = True, "Transmitter turned off."
                    except Exception as e:
                        row["note"] = "Could not turn its transmitter off (%s). Switch the radio off manually." % (str(e)[:80] or "no answer")
                else:
                    row["note"] = "This kind of radio cannot be told to stop transmitting. Disconnected only: switch it off manually to silence it."
            elif was_up:
                row["note"] = "It was not connected, so it could not be told to stop transmitting."
            if p is not None:
                try:
                    await p.stop()
                except Exception:
                    pass
            d["radios"].append(row)
            d["report"].append("%s: %s" % (row["label"], row["note"] or "Disconnected."))
        try:
            await self.tak.close()
        except Exception:
            pass
        await self._companions(True, d)
        self.store.set_pref("dark", d)
        self.store.audit(by, "WENT DARK", "; ".join(d["report"])[:400])
        return self.view()

    async def _live(self, by):
        d = self.store.pref("dark") or {}
        if not d.get("on"):
            return self.view()
        self.flag["on"] = False
        self.store.set_pref("dark", {"on": False, "by": by, "t": time.time(), "report": []})
        for row in d.get("radios") or []:
            p = self.host.get(row["id"])
            if p is None or not row.get("was_connected") or getattr(self, "skip", lambda protocol: False)(p.protocol):
                continue                                     # a radio type switched off in the server settings stays off
            p.start()
            if row.get("silenced"):
                asyncio.get_running_loop().create_task(self._unsilence(p))
        listed = {row["id"] for row in d.get("radios") or []}
        for r in self.store.radios():                # a radio added while dark connects now, as it would have then
            p = self.host.get(r["id"])
            if r["id"] in listed or p is None or not r.get("enabled") or getattr(self, "skip", lambda protocol: False)(p.protocol):
                continue
            p.start()
        try:
            await self.tak.start()
        except Exception:
            pass
        back = {"report": []}
        await self._companions(False, back)
        self.store.audit(by, "went live", "; ".join(back["report"])[:400])
        return self.view()

    @staticmethod
    async def _unsilence(p):
        for _ in range(60):                                  # once the radio is connected again, its transmitter is turned back on
            if p.status.get("state") == "connected":
                try:
                    await p.call("silence", timeout=20, on=False)
                except Exception:
                    pass
                return
            await asyncio.sleep(2)
