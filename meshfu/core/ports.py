"""The port the page is served on: MESHFU_PORT (8200), or the second port (MESHFU_PORT_SECOND, 8201) when another
program already holds the first. The port in use is written to <data folder>/listening-port, which the container's
health check reads: on the first port another program may well answer too (an older install left running)."""
import errno
import os
import socket
import sys


def free(host, port):
    """Whether this program could listen on host:port now."""
    fam = socket.AF_INET6 if ":" in (host or "") else socket.AF_INET
    s = socket.socket(fam, socket.SOCK_STREAM)
    try:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)      # as the web server does: a port just let go is free
        s.bind((host or "0.0.0.0", port))
        return True
    except OSError as e:
        if e.errno in (errno.EADDRINUSE, errno.EACCES):
            return False
        raise
    finally:
        s.close()


def choose(host, first, second, say=lambda m: print(m, file=sys.stderr, flush=True)):
    """The port to serve on, saying why when it is not the first; SystemExit with a plain message when none is free."""
    if free(host, first):
        return first
    if second and second != first:
        if free(host, second):
            say("MeshFu: port %d is in use by another program, so MeshFu uses its second port, %d. "
                "Open the page on port %d, or free port %d, or choose a port with MESHFU_PORT." % (first, second, second, first))
            return second
        raise SystemExit("MeshFu cannot start: port %d and its second port %d are both in use by other programs. "
                         "Choose a free port with MESHFU_PORT (and MESHFU_PORT_SECOND), or stop the program that holds them." % (first, second))
    raise SystemExit("MeshFu cannot start: port %d is in use by another program. "
                     "Choose a free port with MESHFU_PORT, or stop the program that holds it." % first)


def note(data_dir, port):
    """Write down the port in use, for the health check."""
    try:
        with open(os.path.join(data_dir, "listening-port"), "w") as fh:
            fh.write(str(port))
    except OSError:
        pass
