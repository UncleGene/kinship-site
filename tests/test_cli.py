"""The `kinship validate` command."""

from __future__ import annotations

from kinship.cli import main
from synthetic import write_bundle


def test_validate_reports_ok_and_exits_zero(tmp_path, capsys):
    bundle = write_bundle(tmp_path)
    assert main(["validate", "--bundle", str(bundle)]) == 0
    assert "ok" in capsys.readouterr().out


def test_validate_reports_errors_and_exits_one(tmp_path, capsys):
    def mutate(data, files):
        data["persons.json"][0]["visibility"] = "Public"

    bundle = write_bundle(tmp_path, mutate)
    assert main(["validate", "--bundle", str(bundle)]) == 1
    err = capsys.readouterr().err
    assert "error:" in err
    assert "persons.json" in err


def test_validate_rejects_a_missing_directory(tmp_path, capsys):
    assert main(["validate", "--bundle", str(tmp_path / "nope")]) == 1
    assert "not a directory" in capsys.readouterr().err


def test_validate_prints_every_issue(tmp_path, capsys):
    def mutate(data, files):
        data["persons.json"][0]["visibility"] = "Public"
        data["persons.json"][1]["visibility"] = "secret"

    bundle = write_bundle(tmp_path, mutate)
    assert main(["validate", "--bundle", str(bundle)]) == 1
    err = capsys.readouterr().err
    assert "[I1]" in err and "[I2]" in err
    assert "2 error(s)" in err


def test_validate_reports_non_utf8_file(tmp_path, capsys):
    bundle = write_bundle(tmp_path)
    (bundle / "families.json").write_bytes(b"\xff\xfe[")
    assert main(["validate", "--bundle", str(bundle)]) == 1
    assert "families.json" in capsys.readouterr().err
