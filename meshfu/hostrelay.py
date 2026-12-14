"""A relay to services on the computer itself, for a MeshFu in a container on a network of its own.

In such a container 127.0.0.1 is the container, so MeshFu cannot reach a service that listens only on the computer's
own 127.0.0.1 (gpsd, Dire Wolf, meshtasticd, a local MQTT broker). This program runs beside MeshFu on the computer's
own network (network_mode: host), listens on the container network's address on the computer (its gateway, such as
172.23.0.1) and passes each connection on to the same port at 127.0.0.1. Only the computer and its containers can
reach that address. Nothing is read or changed on the way.

    python -m meshfu.hostrelay 172.23.0.1 2947 [8001 ...]
    MESHFU_RELAY_LISTEN=172.23.0.1 MESHFU_RELAY_PORTS="2947 8001" python -m meshfu.hostrelay

It refuses an address that is not a private one (it must never be a way in from outside), and a port already served
at that address is left alone. MeshFu's GPS source finds the relay by itself (services/location.py: the_computer)."""
import asyncio, ipaddress, os, sys

TO = "127.0.0.1"


def settings(argv, env):
    """(listen address, [ports]) from the command line or the environment; ValueError says what is wrong."""
    listen = (argv[0] if argv else env.get("MESHFU_RELAY_LISTEN") or "").strip()
    words = argv[1:] if len(argv) > 1 else (env.get("MESHFU_RELAY_PORTS") or "").replace(",", " ").split()
    try:
        ip = ipaddress.ip_address(listen)
    except ValueError:
        raise ValueError("Give the container network's address on this computer to listen on (such as 172.23.0.1).")
    if not ip.is_private or ip.is_loopback or ip.is_unspecified:
        raise ValueError("%s is not a private network address: the relay listens only where this computer and its containers can reach it." % listen)
    ports = []
    for w in words:
        if not w.isdigit() or not 0 < int(w) < 65536:
            raise ValueError("A port is a number from 1 to 65535 (got %s)." % w)
        ports.append(int(w))
    if not ports:
        raise ValueError("Give at least one port to pass on (2947 for gpsd).")
    return listen, sorted(set(ports))


async def pipe(reader, writer):
    try:
        while data := await reader.read(65536):
            writer.write(data)
            await writer.drain()
    except OSError:
        pass
    finally:
        writer.close()


def handler(port, to=TO):
    async def client(reader, writer):
        try:
            r2, w2 = await asyncio.open_connection(to, port)
        except OSError:
            writer.close()                       # the service is not running: the caller sees the connection close
            return
        await asyncio.gather(pipe(reader, w2), pipe(r2, writer))
    return client


async def serve(listen, ports, to=TO, started=None):
    """Listen on each port; an address that is not there yet (the container network comes up later) is tried again."""
    servers = {}
    while len(servers) < len(ports):
        for port in ports:
            if port not in servers:
                try:
                    servers[port] = await asyncio.start_server(handler(port, to), listen, port)
                    print("passing %s:%d on to %s:%d" % (listen, port, to, port), flush=True)
                except OSError:
                    pass
        if started is not None and len(servers) == len(ports):
            started.set()
        if len(servers) < len(ports):
            await asyncio.sleep(5)
    await asyncio.gather(*(s.serve_forever() for s in servers.values()))


def main(argv=None):
    try:
        listen, ports = settings(sys.argv[1:] if argv is None else argv, os.environ)
    except ValueError as e:
        raise SystemExit(str(e))
    asyncio.run(serve(listen, ports))


if __name__ == "__main__":
    main()
