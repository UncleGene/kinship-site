"""`kinship serve`: preview a build on this machine (R-18).

Serves <out>/site, family area included and unprotected, on 127.0.0.1 by default. Any
other address needs an explicit --host and prints a warning, because then anyone who can
reach it sees the family area.
"""

from __future__ import annotations

import functools
import ipaddress
import socket
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from kinship.build import MARKER

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8000


class ServeError(Exception):
    """The output directory is not a build that can be served."""


def is_loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def exposure_warning(host: str, port: int) -> str | None:
    if is_loopback(host):
        return None
    return (
        f"warning: serving on {host}:{port}; the family area is NOT protected here, so "
        "anyone who can reach this address can read it, living relatives included"
    )


class _Handler(SimpleHTTPRequestHandler):
    """Static files of the build only: no directory listings, even when exposed."""

    def list_directory(self, path):
        self.send_error(HTTPStatus.NOT_FOUND)
        return None


def _is_ipv6(host: str) -> bool:
    try:
        return ipaddress.ip_address(host).version == 6
    except ValueError:
        return False


def url(host: str, port: int) -> str:
    return f"http://[{host}]:{port}/" if _is_ipv6(host) else f"http://{host}:{port}/"


def make_server(
    out: Path | str, host: str = DEFAULT_HOST, port: int = DEFAULT_PORT
) -> ThreadingHTTPServer:
    """A server for <out>/site; the caller runs serve_forever() and server_close()."""
    out = Path(out)
    site = out / "site"
    if not (out / MARKER).is_file() or not site.is_dir():
        raise ServeError(f"{out} is not a kinship build (run kinship build first)")
    if not 0 <= port <= 65535:
        raise ServeError(f"port {port} is out of range (0-65535)")
    server_class = ThreadingHTTPServer
    if _is_ipv6(host):
        server_class = type(
            "IPv6Server", (ThreadingHTTPServer,), {"address_family": socket.AF_INET6}
        )
    handler = functools.partial(_Handler, directory=str(site))
    return server_class((host, port), handler)
