"""CLI integration tests using Demo Mode."""

from __future__ import annotations

from pathlib import Path

from pocketpull.cli import main as cli_main


def test_cli_devices_demo(capsys) -> None:
    rc = cli_main(["--demo", "devices"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "DEMO-IPHONE-16-PRO-0001" in out


def test_cli_list_and_pull_demo(tmp_path: Path, capsys) -> None:
    rc = cli_main(["--demo", "list", "photos", "--match", "*.HEIC"])
    assert rc == 0
    out = capsys.readouterr().out
    assert ".HEIC" in out

    export_dir = tmp_path / "cli_out"
    rc = cli_main(
        [
            "--demo",
            "pull",
            "voice",
            "-o",
            str(export_dir),
            "--limit",
            "2",
            "--organize",
            "flat",
            "--delete",
        ]
    )
    assert rc == 0
    pulled = list(export_dir.glob("*.m4a"))
    assert len(pulled) == 2
