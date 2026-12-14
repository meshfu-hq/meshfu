"""The routes of the lock on contacts and message history (core/lock.py, docs/LOCK.md).

Everyone signed in sees whether it is on and locked, so the page can say why something is hidden. Only an
administrator enables or disables it, unlocks it, locks it, changes the passphrase or makes a new recovery key."""
import asyncio, time

from fastapi import Body, HTTPException
from fastapi.responses import Response

from ..core.lock import WrongSecret


def attach(app, store, lock, viewer, admin):
    async def slow(fn, *args, who=None, **kw):
        """Passphrases take a moment to check (on purpose), and writing everything again longer: off the main loop."""
        try:
            return await asyncio.get_running_loop().run_in_executor(None, lambda: fn(*args, **kw))
        except WrongSecret as e:                     # each wrong try is in the activity log (docs/LOCK.md); other refusals are not
            if who:
                store.audit(who["name"], "lock: wrong passphrase or recovery key")
            raise HTTPException(400, str(e))
        except ValueError as e:
            raise HTTPException(400, str(e))

    @app.get("/api/lock")
    def lock_state(who=viewer):
        """Whether the lock is on and locked, the idle time, how many messages wait sealed, and the methods used."""
        return lock.state()

    @app.post("/api/lock/setup")
    async def lock_setup(body: dict = Body(...), who=admin):
        """Enable the lock: {"passphrase", "idle_min", "understood": true}. Everything kept is locked at once.
        Returns the recovery key, shown once: with neither it nor the passphrase, what is locked is gone."""
        if body.get("understood") is not True:
            raise HTTPException(400, "Confirm that a lost passphrase and a lost recovery key mean the locked contacts and history are gone.")
        key = await slow(lock.setup, body.get("passphrase") or "", body.get("idle_min", 60))
        store.audit(who["name"], "lock: enabled")
        return dict(lock.state(), recovery_key=key)

    @app.post("/api/lock/unlock")
    async def lock_unlock(body: dict = Body(...), who=admin):
        """{"passphrase"} or {"recovery_key"}. Messages that arrived sealed are opened and kept with the data key."""
        out = await slow(lock.unlock, body.get("passphrase"), body.get("recovery_key"), who=who)
        store.audit(who["name"], "lock: unlocked" + (" with the recovery key" if body.get("recovery_key") else ""))
        return out

    @app.post("/api/lock/lock")
    def lock_now(who=admin):
        """Lock now: what is kept can be read again only after an unlock."""
        if not lock.on:
            raise HTTPException(400, "The lock is off.")
        store.audit(who["name"], "lock: locked")
        return lock.lock()

    @app.put("/api/lock")
    def lock_settings(body: dict = Body(...), who=admin):
        """{"idle_min"}: minutes without anyone using MeshFu's page before it locks again; 0 locks only by hand."""
        if not lock.on:
            raise HTTPException(400, "The lock is off.")
        return lock.set_idle(body.get("idle_min"))

    @app.post("/api/lock/passphrase")
    async def lock_passphrase(body: dict = Body(...), who=admin):
        """{"new", and "passphrase" (the current one) or "recovery_key"}."""
        out = await slow(lock.change_passphrase, body.get("new") or "", body.get("passphrase"), body.get("recovery_key"), who=who)
        store.audit(who["name"], "lock: passphrase changed")
        return out

    @app.post("/api/lock/recovery")
    async def lock_recovery(body: dict = Body(...), who=admin):
        """{"passphrase"}: a new recovery key; the old one stops working. Shown once."""
        key = await slow(lock.new_recovery, body.get("passphrase"), who=who)
        store.audit(who["name"], "lock: new recovery key made")
        return dict(lock.state(), recovery_key=key)

    @app.post("/api/lock/recovery-file")
    def lock_recovery_file(body: dict = Body(...), who=admin):
        """A page to print or keep with the recovery key just shown ({"recovery_key"}); nothing is stored."""
        key = str(body.get("recovery_key") or "")[:120]
        if not key:
            raise HTTPException(400, "No recovery key.")
        text = ("MeshFu recovery key\n"
                "===================\n\n"
                "This key opens the lock on contacts and message history of one MeshFu server, if the passphrase\n"
                "is lost. Keep it somewhere safe and apart from the server. Anyone with it can unlock them.\n\n"
                "    %s\n\n"
                "Made: %s\n"
                "To use it: Settings, History, Lock, Unlock, Use the recovery key.\n" % (key, time.strftime("%Y-%m-%d %H:%M", time.localtime())))
        return Response(text, media_type="text/plain; charset=utf-8", headers={"Content-Disposition": 'attachment; filename="MeshFu recovery key.txt"'})

    @app.post("/api/lock/off")
    async def lock_off(body: dict = Body(...), who=admin):
        """{"passphrase"} or {"recovery_key"}: disable the lock; everything is written back as plain text."""
        out = await slow(lock.off, body.get("passphrase"), body.get("recovery_key"), who=who)
        store.audit(who["name"], "lock: disabled")
        return out
