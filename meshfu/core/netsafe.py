"""Where MeshFu's own fetches may go (map layers and styles, tile servers, web hooks).

Two rules, for addresses MeshFu fetches on its own:
  - only http and https (urllib would also open file://, ftp:// and data:, which would read this machine's files);
  - an address MeshFu did not get from an administrator directly (a redirect, or a source written inside a fetched
    map style) may not lead to this machine's own addresses (loopback, link-local, unspecified) unless the address
    the administrator gave was itself one of those. A map server on the local network keeps working; a remote server
    cannot send MeshFu back into its own container.
"""
import ipaddress, socket, urllib.error, urllib.parse, urllib.request


class Refused(ValueError):
    pass


SCHEMES = ("http", "https")


def _addresses(host):
    try:
        return [ipaddress.ip_address(host.strip("[]").split("%")[0])]
    except ValueError:
        pass
    try:
        return [ipaddress.ip_address(i[4][0].split("%")[0]) for i in socket.getaddrinfo(host, None)]
    except (OSError, UnicodeError, ValueError):
        return []


def _inward(ip):
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_loopback or ip.is_link_local or ip.is_unspecified


def inward(host):
    """True when the host name or address is this machine itself (or link-local)."""
    if not host:
        return False
    if host.rstrip(".").lower() in ("localhost", "localhost.localdomain") or host.rstrip(".").lower().endswith(".localhost"):
        return True
    return any(_inward(ip) for ip in _addresses(host))


def check(url, origin=None):
    """Refuse url unless it is http(s) and, when it came from somewhere else (origin: the address an administrator
    gave), it does not lead to this machine unless the origin did too. Returns the url."""
    try:
        parts = urllib.parse.urlsplit(str(url))
        host = parts.hostname
    except ValueError:
        raise Refused("That address is not a valid web address.")
    if parts.scheme.lower() not in SCHEMES:
        raise Refused("Only http and https addresses can be fetched.")
    if not host:
        raise Refused("That address has no host.")
    if origin is not None:
        try:
            home = urllib.parse.urlsplit(str(origin)).hostname
        except ValueError:
            home = None
        if inward(host) and not inward(home):
            raise Refused("An address from %s may not lead to this server itself." % (home or "another server"))
    return url


class Redirects(urllib.request.HTTPRedirectHandler):
    """Follows a redirect only where check() allows, measured from the first address."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        first = getattr(req, "meshfu_origin", None) or req.full_url
        try:
            check(newurl, first)
        except Refused as e:
            raise urllib.error.HTTPError(newurl, code, "redirect refused: %s" % e, headers, fp)
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None:
            new.meshfu_origin = first
        return new


def opener(*handlers):
    """An opener that keeps to the rules (http/https only; redirects checked)."""
    return urllib.request.build_opener(Redirects, *handlers)


def urlopen(req, timeout=20, origin=None):
    """urllib.request.urlopen with the rules: the address checked (against origin when it came from somewhere else)."""
    url = req.full_url if isinstance(req, urllib.request.Request) else str(req)
    check(url, origin)
    return opener().open(req, timeout=timeout)
