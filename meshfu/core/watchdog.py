"""A stalled event loop says where it is stuck: a thread asks the loop to answer every second; when it has not answered
for STALL_S seconds, the loop thread's stack is logged once (and the stall's length when it ends). Costs one wake-up a
second; says nothing while the loop is well."""
import logging, sys, threading, time, traceback

log = logging.getLogger("meshfu.watchdog")
STALL_S = 5.0


class Watchdog:
    def __init__(self, loop, stall_s=STALL_S):
        self.loop, self.stall_s = loop, stall_s
        self.loop_thread = threading.get_ident()            # made on the loop's own thread
        self.answered = time.monotonic()
        self.stalls = 0
        self._stop = threading.Event()

    @staticmethod
    def _say(text):
        log.warning(text)                    # the Upkeep log in the page
        print("WARNING meshfu.watchdog: " + text, file=sys.stderr, flush=True)     # and the container's own log

    def _pong(self):
        self.answered = time.monotonic()

    def start(self):
        threading.Thread(target=self._run, name="meshfu-watchdog", daemon=True).start()
        return self

    def stop(self):
        self._stop.set()

    def _run(self):
        reported = None
        while not self._stop.wait(1.0):          # measured just after the last question: a well loop is about 1 s "late"
            if self.loop.is_closed():
                return
            try:
                self.loop.call_soon_threadsafe(self._pong)
            except RuntimeError:
                return
            late = time.monotonic() - self.answered
            if late >= self.stall_s and reported is None:
                reported = self.answered
                self.stalls += 1
                frame = sys._current_frames().get(self.loop_thread)
                stack = "".join(traceback.format_stack(frame)) if frame is not None else "(no stack)"
                self._say("the event loop has not answered for %.0f s; it is here:\n%s" % (late, stack))
            elif reported is not None and self.answered > reported:
                self._say("the event loop answers again after %.0f s" % (self.answered - reported))
                reported = None
