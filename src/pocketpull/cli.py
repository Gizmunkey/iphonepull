"""Command-line interface for PocketPull (shares backend & verified transfer engine with GUI)."""

from __future__ import annotations

import argparse
import fnmatch
import sys
from pathlib import Path
from typing import Optional

from pocketpull import __app_name__, __version__
from pocketpull.backends.base import DeviceBackend
from pocketpull.backends.composite_backend import AutoDeviceBackend
from pocketpull.backends.demo_backend import DemoDeviceBackend
from pocketpull.core.models import (
    CollisionPolicy,
    FileSection,
    OrganizationMode,
    TransferOptions,
    format_bytes,
)
from pocketpull.core.transfer import TransferCallbacks, TransferEngine

SECTION_ALIASES = {
    "photos": FileSection.PHOTOS_VIDEOS,
    "photos_videos": FileSection.PHOTOS_VIDEOS,
    "dcim": FileSection.PHOTOS_VIDEOS,
    "voice": FileSection.VOICE_MEMOS,
    "voice_memos": FileSection.VOICE_MEMOS,
    "recordings": FileSection.VOICE_MEMOS,
    "apps": FileSection.APP_DOCUMENTS,
    "app_documents": FileSection.APP_DOCUMENTS,
    "downloads": FileSection.DOWNLOADS_MEDIA,
    "downloads_media": FileSection.DOWNLOADS_MEDIA,
    "all": FileSection.ALL_USB_FILES,
    "all_usb_files": FileSection.ALL_USB_FILES,
}


def _make_backend(demo: bool) -> DeviceBackend:
    return DemoDeviceBackend() if demo else AutoDeviceBackend()


def _cleanup_backend(backend: DeviceBackend) -> None:
    if isinstance(backend, DemoDeviceBackend):
        backend.cleanup()
    else:
        backend.close()


def _connect_first_or_udid(backend: DeviceBackend, udid: Optional[str]):
    devices = backend.list_devices()
    if not devices:
        raise RuntimeError("No iPhone detected. Plug in via USB or pass --demo to test.")
    target = udid or devices[0].udid
    return backend.connect(target)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pocketpull-cli",
        description=f"{__app_name__} CLI v{__version__} — Pull and optionally delete iPhone files over USB",
    )
    parser.add_argument("--demo", action="store_true", help="Use sandboxed virtual Demo iPhone")
    parser.add_argument("--udid", help="Specific device UDID to connect to")

    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("devices", help="List connected iOS devices")

    list_p = sub.add_parser("list", help="List files in a section")
    list_p.add_argument(
        "section",
        choices=sorted(SECTION_ALIASES.keys()),
        help="File section to scan (photos, voice, apps, downloads, all)",
    )
    list_p.add_argument("--app", dest="app_bundle_id", help="Filter App Documents by bundle ID")
    list_p.add_argument("--match", help="Optional glob pattern to filter filenames (e.g. '*.HEIC')")

    pull_p = sub.add_parser("pull", help="Pull files from a section (and optionally delete after verification)")
    pull_p.add_argument(
        "section",
        choices=sorted(SECTION_ALIASES.keys()),
        help="File section to pull from (photos, voice, apps, downloads, all)",
    )
    pull_p.add_argument("-o", "--out", required=True, help="Local destination folder")
    pull_p.add_argument("--app", dest="app_bundle_id", help="Filter App Documents by bundle ID")
    pull_p.add_argument("--match", help="Optional glob pattern to select files (e.g. '*.MOV')")
    pull_p.add_argument("--limit", type=int, help="Pull at most N files")
    pull_p.add_argument(
        "--organize",
        choices=[m.value for m in OrganizationMode],
        default=OrganizationMode.PRESERVE_STRUCTURE.value,
        help="Folder organization mode",
    )
    pull_p.add_argument(
        "--on-conflict",
        choices=[c.value for c in CollisionPolicy],
        default=CollisionPolicy.RENAME.value,
        help="Behavior if destination file already exists",
    )
    pull_p.add_argument(
        "--delete",
        action="store_true",
        help="Delete each file from the iPhone AFTER verifying its size on disk",
    )
    pull_p.add_argument("--dry-run", action="store_true", help="Preview actions without copying or deleting")

    return parser


def main(argv: Optional[list[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    backend = _make_backend(args.demo)

    try:
        if args.command == "devices":
            devices = backend.list_devices()
            if not devices:
                print("No iOS devices detected.")
                return 0
            for d in devices:
                print(f"{d.udid}  {d.display_title}")
            return 0

        dev = _connect_first_or_udid(backend, args.udid)
        print(f"Connected: {dev.display_title}")

        section = SECTION_ALIASES[args.section]
        files = backend.list_section_files(section, app_bundle_id=getattr(args, "app_bundle_id", None))
        pattern = getattr(args, "match", None)
        if pattern:
            files = [f for f in files if fnmatch.fnmatch(f.name.lower(), pattern.lower())]

        if args.command == "list":
            total = sum(f.size for f in files)
            for f in files:
                print(f"{format_bytes(f.size):>10}  [{f.media_kind:<9}]  {f.source_label:<16}  {f.remote_path}")
            print(f"\nTotal: {len(files)} file(s), {format_bytes(total)}")
            return 0

        if args.command == "pull":
            if args.limit is not None:
                files = files[: max(0, args.limit)]
            if not files:
                print("No matching files to pull.")
                return 0

            options = TransferOptions(
                destination_dir=Path(args.out),
                delete_after_transfer=args.delete,
                verify_size=True,
                organization=OrganizationMode(args.organize),
                collision_policy=CollisionPolicy(args.on_conflict),
                dry_run=args.dry_run,
            )

            engine = TransferEngine(backend)
            summary = engine.run(
                files,
                options,
                callbacks=TransferCallbacks(on_log=lambda line: print(line)),
            )
            print(
                f"\nDone: {summary.succeeded_count} pulled ({format_bytes(summary.total_bytes)}), "
                f"{summary.deleted_count} deleted, {summary.skipped_count} skipped, {summary.failed_count} failed."
            )
            return 0 if summary.failed_count == 0 else 1

        return 0
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    finally:
        _cleanup_backend(backend)


if __name__ == "__main__":
    raise SystemExit(main())
