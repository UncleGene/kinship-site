"""Command-line interface: `kinship validate`, `build`, `gate`, `serve` and `deploy`."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from kinship.build import PROTECTED, BuildError, build
from kinship.fmt import CatalogueError
from kinship.leaks import LeakError
from kinship.media import MediaError
from kinship.public import PrivacyError
from kinship.serve import (
    DEFAULT_HOST,
    DEFAULT_PORT,
    ServeError,
    exposure_warning,
    make_server,
    url,
)
from kinship.validate import BundleError, load_bundle, load_site


def _report_bundle_error(exc: BundleError) -> int:
    for issue in exc.issues:
        print(f"error: {issue}", file=sys.stderr)
    print(f"{len(exc.issues)} error(s); bundle rejected", file=sys.stderr)
    return 1


def _validate(bundle_path: Path, site_path: Path | None) -> int:
    if not bundle_path.is_dir():
        print(f"error: {bundle_path} is not a directory", file=sys.stderr)
        return 1
    try:
        bundle = load_bundle(bundle_path)
        site = load_site(site_path, bundle) if site_path is not None else None
    except BundleError as exc:
        return _report_bundle_error(exc)
    for warning in bundle.warnings:
        print(f"warning: {warning}", file=sys.stderr)
    print(
        f"ok: bundle valid (schema {bundle.schema_version}; {len(bundle.persons)} persons, "
        f"{len(bundle.families)} families, {len(bundle.media)} media, "
        f"{len(bundle.documents)} documents, {len(bundle.claims)} claims, "
        f"{len(bundle.narratives)} narratives)"
    )
    if site is not None:
        for key in site.retired:
            print(f"note: site configuration: {key} are retired (ADR-032) and ignored; remove them")
        print("ok: site configuration valid")
    return 0


def _import_gedcom(config: Path, out: Path, site_out: Path | None) -> int:
    from kinship.importer import ConfigError, ImportFailure, import_gedcom

    try:
        summary = import_gedcom(config, out, site_out)
    except ConfigError as exc:
        for issue in exc.issues:
            print(f"error: {issue}", file=sys.stderr)
        print(f"{len(exc.issues)} error(s) in the config; nothing imported", file=sys.stderr)
        return 1
    except (ImportFailure, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        print("import stopped; nothing written", file=sys.stderr)
        return 1
    print(json.dumps(summary, ensure_ascii=False))
    return 0


def _build(bundle_path: Path, out: Path, site_path: Path, base_url: str | None) -> int:
    if not bundle_path.is_dir():
        print(f"error: {bundle_path} is not a directory", file=sys.stderr)
        return 1
    try:
        built = build(bundle_path, out, site_path, base_url=base_url)
    except BundleError as exc:
        return _report_bundle_error(exc)
    except (BuildError, PrivacyError, CatalogueError, MediaError, LeakError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        print("build stopped; nothing written", file=sys.stderr)
        return 1
    for non_public, public in built.exempt:
        print(f"note: {non_public} shares a name with {public}; the shared name is not scanned")
    print(
        f"ok: {len(built.public)} public and {len(built.family)} family pages and "
        f"{len(built.media)} media files written to "
        f"{out / 'site'}; protected paths listed in {out / 'protected-paths.json'}"
    )
    return 0


def _gate(out: Path, bundle_path: Path, site_path: Path, details: bool, strict: bool) -> int:
    from kinship.gate import run  # imports Pillow and the checks only when gating

    try:
        results = run(out, bundle_path, site_path)
    except BundleError as exc:
        return _report_bundle_error(exc)
    except (OSError, KeyError, ValueError, subprocess.CalledProcessError) as exc:
        # only the error type: its message could carry a record ID or a name
        kind = type(exc).__name__
        print(
            f"error: gate could not run ({kind}); is {out} a build of this bundle?", file=sys.stderr
        )
        return 1
    for r in results:
        print(f"{r.status:4}  {r.name}: {r.summary}")
        if details:
            for line in r.details:
                print(f"        {line}")
    failed = sum(r.status == "FAIL" for r in results)
    skipped = sum(r.status == "SKIP" for r in results)
    bad = failed or (strict and skipped)
    print(f"{'FAIL' if bad else 'PASS'}: {len(results)} checks, {failed} failed, {skipped} skipped")
    if strict and skipped:
        print("error: --strict: a skipped check fails the gate", file=sys.stderr)
    return 1 if bad else 0


def _serve(out: Path, host: str, port: int) -> int:
    try:
        server = make_server(out, host, port)
    except ServeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"error: cannot serve on {host}:{port}: {exc.strerror or exc}", file=sys.stderr)
        return 1
    warning = exposure_warning(host, port)
    if warning:  # before serving, so it is on screen before anyone can connect
        print(warning, file=sys.stderr, flush=True)
    bound_port = server.server_address[1]
    print(f"serving {out / 'site'} at {url(host, bound_port)} (Ctrl+C to stop)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


PROBE_WAITS = (0, 10, 20, 30, 60, 120)  # seconds before each live probe: DNS, certificate
# `kinship deploy` exit codes, the contract a calling script reads (ADR-039): 0 deployed and
# verified, or the dry run passed; 3 deployed but not verified yet (repeat with --check-live);
# 2 family files found open and the detach failed; any other code (1: refused, stopped, an
# API error, or family files found open and the domain detached) means stop.


def _progress(line: str) -> None:
    """One timestamped line per deploy stage, on stderr so a pipe does not hold it back."""
    print(f"[{time.strftime('%H:%M:%S')}] {line}", file=sys.stderr, flush=True)


def _check_live(cloudflare, out: Path, settings, get, send) -> int:
    """Probe the family area without a login; detach the domain if it is open."""
    paths = cloudflare.probe_paths(out)
    for number, wait in enumerate(PROBE_WAITS, 1):
        step = f"live check {number}/{len(PROBE_WAITS)}"
        if wait:
            _progress(f"{step}: waiting {wait} s for DNS and the certificate")
        time.sleep(wait)
        _progress(f"{step}: asking for {len(paths)} family path(s) without a login")
        result = cloudflare.probe(settings.hostname, paths, cloudflare.http_fetch)
        if result.unprotected:
            for line in result.unprotected:
                print(f"UNPROTECTED: {line}", file=sys.stderr)
            try:
                cloudflare.detach(get, send, settings)
            except cloudflare.DeployError as exc:
                print(f"error: {exc}", file=sys.stderr)
                print(
                    f"DOMAIN STILL ATTACHED: the family area on {settings.hostname} is open; "
                    "remove the Worker's custom domain in the Cloudflare dashboard now",
                    file=sys.stderr,
                )
                return 2
            print(f"domain {settings.hostname} detached; nothing is served", file=sys.stderr)
            return 1
        if not result.pending:
            print(f"ok: {', '.join(paths)} need a login; the home page answered {result.home}")
            return 0
        _progress(f"{step}: not ready yet ({'; '.join(result.pending)})")
    print(
        f"not verified yet ({'; '.join(result.pending)}); the domain stays attached; "
        "run again with --check-live"
    )
    return 3  # neither passed nor failed: the caller repeats --check-live


def _deploy(out: Path, mode: str) -> int:
    from kinship.adapters import cloudflare

    try:
        settings = cloudflare.settings_from(os.environ)
        get = cloudflare.http_transport(settings.token)
        send = cloudflare.http_sender(settings.token)
        if mode == "check-live":
            return _check_live(cloudflare, out, settings, get, send)
        if mode == "dry-run":
            report = cloudflare.check(out, settings, get)
        else:
            report = cloudflare.deploy(out, settings, get, send, _progress)
    except cloudflare.DeployError as exc:
        print(f"error: {exc}", file=sys.stderr)
        if mode == "deploy":
            print("deploy stopped; the domain is attached only as the last step", file=sys.stderr)
        return 1
    for note in report.notes:
        print(f"note: {note}")
    for problem in report.problems:
        print(f"refused: {problem}", file=sys.stderr)
    if report.problems:
        count = len(report.problems)
        print(f"deploy refused: {count} problem(s); nothing uploaded", file=sys.stderr)
        return 1
    if mode == "dry-run":
        print(f"ok: {settings.hostname} would be deployed with {PROTECTED} protected (dry run)")
        return 0
    try:
        return _check_live(cloudflare, out, settings, get, send)
    except cloudflare.DeployError as exc:
        print(f"error: live check failed: {exc}", file=sys.stderr)
        return 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="kinship")
    commands = parser.add_subparsers(dest="command", required=True)
    validate = commands.add_parser("validate", help="validate a data bundle against the contract")
    validate.add_argument("--bundle", required=True, type=Path, help="bundle directory")
    validate.add_argument("--site", type=Path, help="site configuration to check as well")
    build_cmd = commands.add_parser("build", help="build the site from a data bundle")
    build_cmd.add_argument("--bundle", required=True, type=Path, help="bundle directory")
    build_cmd.add_argument("--out", required=True, type=Path, help="output directory")
    build_cmd.add_argument(
        "--site", required=True, type=Path, help="site configuration (title, introduction)"
    )
    build_cmd.add_argument("--base-url", help="public site URL; enables sitemap.xml")
    gate_cmd = commands.add_parser("gate", help="run the automated release checks on a build")
    gate_cmd.add_argument("out", type=Path, help="output directory of kinship build")
    gate_cmd.add_argument("--bundle", required=True, type=Path, help="bundle it was built from")
    gate_cmd.add_argument("--site", required=True, type=Path, help="its site configuration")
    gate_cmd.add_argument(
        "--details", action="store_true", help="list failing paths (may show record IDs)"
    )
    gate_cmd.add_argument(
        "--strict", action="store_true", help="fail when a check is skipped (no Node packages)"
    )
    import_cmd = commands.add_parser("import", help="write a data bundle from other formats")
    sources = import_cmd.add_subparsers(dest="source", required=True)
    gedcom_cmd = sources.add_parser("gedcom", help="a bundle from GEDCOM files and a JSON config")
    gedcom_cmd.add_argument("--config", required=True, type=Path, help="import config (JSON)")
    gedcom_cmd.add_argument("--out", required=True, type=Path, help="bundle directory to write")
    gedcom_cmd.add_argument(
        "--site-out", type=Path, help="also write the site configuration from the config's site"
    )
    serve_cmd = commands.add_parser("serve", help="preview a build on this machine")
    serve_cmd.add_argument("out", type=Path, help="output directory of kinship build")
    serve_cmd.add_argument(
        "--host",
        default=DEFAULT_HOST,
        help=f"address to bind (default {DEFAULT_HOST}; any other exposes the family area)",
    )
    serve_cmd.add_argument(
        "--port", type=int, default=DEFAULT_PORT, help=f"port (default {DEFAULT_PORT})"
    )
    deploy_cmd = commands.add_parser(
        "deploy", help="deploy a build to Cloudflare (settings from the environment)"
    )
    deploy_cmd.add_argument("out", type=Path, help="output directory of kinship build")
    mode = deploy_cmd.add_mutually_exclusive_group()
    mode.add_argument(
        "--dry-run", action="store_true", help="only check that the family area is protected"
    )
    mode.add_argument(
        "--check-live",
        action="store_true",
        help="only ask the live site for family paths without a login",
    )
    args = parser.parse_args(argv)
    if args.command == "validate":
        return _validate(args.bundle, args.site)
    if args.command == "build":
        return _build(args.bundle, args.out, args.site, args.base_url)
    if args.command == "gate":
        return _gate(args.out, args.bundle, args.site, args.details, args.strict)
    if args.command == "import":
        return _import_gedcom(args.config, args.out, args.site_out)
    if args.command == "serve":
        return _serve(args.out, args.host, args.port)
    if args.command == "deploy":
        mode = "dry-run" if args.dry_run else "check-live" if args.check_live else "deploy"
        return _deploy(args.out, mode)
    return 2  # pragma: no cover - argparse rejects unknown commands


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
