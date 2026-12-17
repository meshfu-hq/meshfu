

def test_an_event_published_from_another_thread_reaches_the_page_through_the_loop():
    import asyncio, threading
    from meshfu.core.hub import Hub
    hub = Hub()

    async def go():
        hub.loop = asyncio.get_running_loop()
        q = asyncio.Queue(10)
        hub.clients.add(q)
        seen = []
        hub.listeners.append(lambda r, k, d: seen.append(threading.current_thread() is threading.main_thread()))
        t = threading.Thread(target=hub.publish, args=(None, "drawings", {"changed": 1}))
        t.start()
        t.join()
        msg = await asyncio.wait_for(q.get(), 2)          # woken: the loop got the event, not a queue touched from outside
        return msg, seen
    msg, seen = asyncio.run(go())
    assert '"drawings"' in msg and seen == [False]          # listeners run where the event was published, as before
