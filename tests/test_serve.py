"""`kinship serve` (R-18): local preview, loopback by default, loud when exposed."""

from __future__ import annotations

import threading
import urllib.error
import urllib.request

import pytest

from kinship import cli
from kinship.serve import DEFAULT_HOST, ServeError, exposure_warning, make_server, url
from pages import built


@pytest.fixture
def server(tmp_path):
    out = built(tmp_path).parent
    srv = make_server(out, DEFAULT_HOST, 0)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    yield f"http://{DEFAULT_HOST}:{srv.server_address[1]}"
    srv.shutdown()
    srv.server_close()


def fetch(url: str) -> str:
    with urllib.request.urlopen(url, timeout=5) as response:
        return response.read().decode("utf-8")


def test_serves_public_pages_family_area_and_media(server):
    assert "/person/I1/" in fetch(server + "/")
    assert "Мария" in fetch(server + "/family/person/I4/")  # unprotected locally (R-18)
    assert fetch(server + "/search/index.json").startswith("[")


class Stub:
    """Stands in for the server; records what was on stderr when serving began."""

    def __init__(self, capsys, host="127.0.0.1"):
        self.server_address = (host, 8000)
        self.capsys = capsys
        self.err_when_serving = None

    def serve_forever(self):
        self.err_when_serving = self.capsys.readouterr().err
        raise KeyboardInterrupt

    def server_close(self):
        pass


def test_cli_serves_on_loopback_by_default_without_warning(tmp_path, monkeypatch, capsys):
    out = built(tmp_path).parent
    stub, seen = Stub(capsys), {}

    def fake_make_server(path, host, port):
        seen.update(host=host, port=port)
        return stub

    monkeypatch.setattr(cli, "make_server", fake_make_server)
    assert cli.main(["serve", str(out)]) == 0
    assert seen == {"host": "127.0.0.1", "port": 8000}
    assert stub.err_when_serving == ""  # reached serving, and nothing was warned


def test_warning_is_printed_before_serving_an_exposed_address(tmp_path, monkeypatch, capsys):
    out = built(tmp_path).parent
    stub = Stub(capsys, "0.0.0.0")
    monkeypatch.setattr(cli, "make_server", lambda path, host, port: stub)
    assert cli.main(["serve", str(out), "--host", "0.0.0.0"]) == 0
    assert "family area is NOT protected" in stub.err_when_serving


@pytest.mark.parametrize("port", ["70000", "-1"])
def test_out_of_range_port_is_an_error_not_a_traceback(tmp_path, capsys, port):
    out = built(tmp_path).parent
    assert cli.main(["serve", str(out), "--port", port]) == 1
    assert "out of range" in capsys.readouterr().err


def test_only_the_site_is_served_without_listings(server):
    for path in (
        "/../protected-paths.json",
        "/%2e%2e/protected-paths.json",
        "/..%2fprotected-paths.json",
        "/../.kinship-build",
        "/media/",  # a directory without index.html: no listing
    ):
        with pytest.raises(urllib.error.HTTPError) as caught:
            fetch(server + path)
        assert caught.value.code == 404, path


def test_serves_on_ipv6_loopback(tmp_path):
    out = built(tmp_path).parent
    try:
        srv = make_server(out, "::1", 0)
    except OSError:
        pytest.skip("no IPv6 loopback on this machine")
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    try:
        assert "/person/I1/" in fetch(f"http://[::1]:{srv.server_address[1]}/")
    finally:
        srv.shutdown()
        srv.server_close()
    assert url("::1", 8000) == "http://[::1]:8000/"


@pytest.mark.parametrize("host", ["0.0.0.0", "192.168.1.10", "::"])
def test_any_other_address_prints_a_warning(host):
    assert "family area is NOT protected" in exposure_warning(host, 8000)


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost", "::1", "127.0.0.2"])
def test_loopback_addresses_print_no_warning(host):
    assert exposure_warning(host, 8000) is None


def test_refuses_a_directory_that_is_not_a_build(tmp_path, capsys):
    with pytest.raises(ServeError):
        make_server(tmp_path)
    assert cli.main(["serve", str(tmp_path)]) == 1
    assert "not a kinship build" in capsys.readouterr().err
