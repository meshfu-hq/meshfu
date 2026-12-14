"""Routes for scheduled backups with a restore test (services/backup_schedule.py)."""
from fastapi import Body, HTTPException, Request

from ..services.backup_schedule import BackupError, fingerprint


def attach(app, sched, admin, is_dark, audit):
    def run(job):
        try:
            return job()
        except BackupError as e:
            raise HTTPException(400, str(e))

    @app.get("/api/backup-schedule")
    def backup_schedule(who=admin):
        """The schedule, where backups go, how the last one went and the backups other servers left here."""
        return sched.view()

    @app.put("/api/backup-schedule")
    def backup_schedule_save(body: dict = Body(...), who=admin):
        """Change the backup schedule: when, how many are kept, and where copies go."""
        out = run(lambda: sched.save(body))
        audit(who["name"], "backup schedule changed", "on" if out["conf"]["on"] else "off")
        return out

    @app.post("/api/backup-schedule/run")
    async def backup_schedule_run(who=admin):
        """Make a backup now, test it and put it where the schedule says."""
        try:
            return await sched.run_now(who["name"])
        except BackupError as e:
            raise HTTPException(400, str(e))

    @app.post("/api/backup-schedule/fingerprint")
    def backup_schedule_fingerprint(body: dict = Body(...), who=admin):
        """The fingerprint of the certificate another server shows, to compare with what that server says it is."""
        if is_dark():
            raise HTTPException(400, "MeshFu is dark: nothing is sent to another server.")
        url = str(body.get("url") or "")
        if not url.startswith("https://"):
            raise HTTPException(400, "Only an https address has a certificate.")
        try:
            return {"fingerprint": fingerprint(url)}
        except Exception as e:
            raise HTTPException(400, "The other server could not be reached: %s" % (str(e)[:160] or e.__class__.__name__))

    @app.post("/api/backup-schedule/receive-key")
    def backup_receive_key(who=admin):
        """A new key for other servers to leave backups here (the old one stops working). Shown once."""
        audit(who["name"], "backup receiving key made", "")
        return {"key": sched.new_key()}

    @app.post("/api/backups/receive")
    async def backups_receive(request: Request, name: str, keep: int = 7):
        """Another MeshFu server leaves a backup here, with this server's receiving key (nothing else is allowed with it)."""
        auth = request.headers.get("authorization", "")
        if not auth.lower().startswith("bearer ") or not sched.key_ok(auth[7:].strip()):
            raise HTTPException(401, "That is not this server's receiving key.")
        try:
            sender = request.query_params.get("from") or "server"
            out = await sched.receive(request.stream(), name, sender, keep, request.headers.get("x-backup-sha256", ""))
        except BackupError as e:
            raise HTTPException(400, str(e))
        audit("another server", "backup received", "%s from %s" % (name, request.query_params.get("from") or "server"))
        return out
