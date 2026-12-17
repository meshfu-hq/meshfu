import asyncio, logging, time


def test_a_stalled_loop_is_reported_with_where_it_is(caplog):
    from meshfu.core.watchdog import Watchdog

    def stuck_here():
        time.sleep(4)

    async def go():
        w = Watchdog(asyncio.get_running_loop(), stall_s=2.0).start()
        await asyncio.sleep(1.2)
        stuck_here()                       # blocks the loop
        await asyncio.sleep(2.5)
        w.stop()
        return w
    with caplog.at_level(logging.WARNING, logger="meshfu.watchdog"):
        w = asyncio.run(go())
    text = caplog.text
    assert w.stalls == 1 and "stuck_here" in text and "answers again" in text
