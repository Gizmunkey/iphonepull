"""Verified Pull-and-Delete transfer engine for PocketPull."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Callable, Optional

from pocketpull.backends.base import DeviceBackend
from pocketpull.core.models import (
    CollisionPolicy,
    OrganizationMode,
    RemoteFile,
    TransferItemResult,
    TransferOptions,
    TransferStatus,
    TransferSummary,
)

_INVALID_PATH_CHARS = re.compile(r'[<>:"|?*\x00-\x1f]')


def sanitize_segment(segment: str) -> str:
    """Sanitize a single path component safely across Windows, macOS, and Linux."""
    cleaned = _INVALID_PATH_CHARS.sub("_", segment.strip())
    cleaned = cleaned.rstrip(". ")
    if cleaned in {"", ".", ".."}:
        return "_"
    return cleaned


def resolve_target_path(remote_file: RemoteFile, options: TransferOptions) -> Path:
    """Compute the initial destination path for `remote_file` before collision handling."""
    base = options.destination_dir
    safe_name = sanitize_segment(remote_file.name)

    if options.organization == OrganizationMode.FLAT:
        return base / safe_name

    if options.organization == OrganizationMode.BY_DATE:
        if remote_file.modified_at is not None:
            folder = remote_file.modified_at.strftime("%Y-%m")
        else:
            folder = "Unknown-Date"
        return base / folder / safe_name

    # PRESERVE_STRUCTURE
    raw_rel = remote_file.relative_path.replace("\\", "/").lstrip("/")
    parts = [sanitize_segment(p) for p in raw_rel.split("/") if p and p not in {".", ".."}]
    if not parts:
        parts = [safe_name]
    section_dir = sanitize_segment(remote_file.section.label)
    return base.joinpath(section_dir, *parts)


def apply_collision_policy(target: Path, policy: CollisionPolicy) -> Optional[Path]:
    """Resolve destination path collisions. Returns None if the file should be skipped."""
    if not target.exists():
        return target

    if policy == CollisionPolicy.SKIP:
        return None

    if policy == CollisionPolicy.OVERWRITE:
        return target

    # RENAME: foo.jpg -> foo (1).jpg
    stem = target.stem
    suffix = target.suffix
    parent = target.parent
    counter = 1
    while True:
        candidate = parent / f"{stem} ({counter}){suffix}"
        if not candidate.exists():
            return candidate
        counter += 1


class TransferCallbacks:
    """Optional hooks for UI / CLI progress reporting."""

    def __init__(
        self,
        on_file_start: Optional[Callable[[int, int, RemoteFile], None]] = None,
        on_file_progress: Optional[Callable[[RemoteFile, int, int], None]] = None,
        on_file_done: Optional[Callable[[int, int, TransferItemResult], None]] = None,
        on_log: Optional[Callable[[str], None]] = None,
        is_cancelled: Optional[Callable[[], bool]] = None,
    ) -> None:
        self.on_file_start = on_file_start
        self.on_file_progress = on_file_progress
        self.on_file_done = on_file_done
        self.on_log = on_log
        self.is_cancelled = is_cancelled


class TransferEngine:
    """Executes safe Pull -> Verify -> (Optional Delete) transfers."""

    def __init__(self, backend: DeviceBackend) -> None:
        self._backend = backend

    def run(
        self,
        files: list[RemoteFile],
        options: TransferOptions,
        callbacks: Optional[TransferCallbacks] = None,
    ) -> TransferSummary:
        cb = callbacks or TransferCallbacks()
        summary = TransferSummary()
        total = len(files)

        if not options.dry_run and not options.delete_only:
            options.destination_dir.mkdir(parents=True, exist_ok=True)

        for idx, rf in enumerate(files, start=1):
            if cb.is_cancelled and cb.is_cancelled():
                summary.cancelled = True
                if cb.on_log:
                    cb.on_log("Transfer cancelled by user.")
                break

            if cb.on_file_start:
                cb.on_file_start(idx, total, rf)

            result = self._transfer_one(rf, options, cb)
            summary.results.append(result)

            if cb.on_file_done:
                cb.on_file_done(idx, total, result)

            if result.status == TransferStatus.CANCELLED:
                summary.cancelled = True
                break

        return summary

    def _transfer_one(
        self,
        rf: RemoteFile,
        options: TransferOptions,
        cb: TransferCallbacks,
    ) -> TransferItemResult:
        if options.delete_only:
            if options.dry_run:
                if cb.on_log:
                    cb.on_log(f"[Dry Run] WOULD DELETE ONLY (no copy): {rf.remote_path}")
                return TransferItemResult(
                    remote_file=rf,
                    status=TransferStatus.DELETED_ONLY,
                    local_path=None,
                    bytes_transferred=0,
                    verified=False,
                    deleted_remote=False,
                )
            try:
                self._backend.delete_file(rf)
            except Exception as exc:
                if cb.on_log:
                    cb.on_log(f"ERROR deleting {rf.remote_path}: {exc}")
                return TransferItemResult(
                    remote_file=rf,
                    status=TransferStatus.FAILED,
                    error=f"Delete failed: {exc}",
                )
            if cb.on_log:
                cb.on_log(f"Deleted from iPhone (no local copy): {rf.remote_path}")
            return TransferItemResult(
                remote_file=rf,
                status=TransferStatus.DELETED_ONLY,
                local_path=None,
                bytes_transferred=0,
                verified=False,
                deleted_remote=True,
            )

        raw_target = resolve_target_path(rf, options)
        final_target = apply_collision_policy(raw_target, options.collision_policy)

        if final_target is None:
            if cb.on_log:
                cb.on_log(f"Skipped existing file (not deleted from iPhone): {rf.remote_path}")
            return TransferItemResult(
                remote_file=rf,
                status=TransferStatus.SKIPPED,
                local_path=raw_target,
            )

        if options.dry_run:
            action = "WOULD MOVE (copy+verify+delete)" if options.delete_after_transfer else "WOULD COPY"
            if cb.on_log:
                cb.on_log(f"[Dry Run] {action}: {rf.remote_path} -> {final_target}")
            return TransferItemResult(
                remote_file=rf,
                status=TransferStatus.MOVED if options.delete_after_transfer else TransferStatus.COPIED,
                local_path=final_target,
                bytes_transferred=rf.size,
                verified=True,
                deleted_remote=False,
            )

        final_target.parent.mkdir(parents=True, exist_ok=True)
        part_path = final_target.with_name(f".{final_target.name}.pocketpull.part")

        try:
            def _progress(written: int, expected: int) -> None:
                if cb.on_file_progress:
                    cb.on_file_progress(rf, written, expected)

            bytes_written = self._backend.pull_file(
                rf,
                part_path,
                progress_cb=_progress,
                cancel_check=cb.is_cancelled,
            )

            if cb.is_cancelled and cb.is_cancelled():
                self._cleanup_part(part_path)
                return TransferItemResult(
                    remote_file=rf,
                    status=TransferStatus.CANCELLED,
                )

            # Verification gate: mandatory before finalizing or deleting
            verified = True
            if options.verify_size or options.delete_after_transfer:
                if not part_path.exists():
                    raise RuntimeError("Downloaded temporary file is missing on disk.")
                actual_size = part_path.stat().st_size
                if actual_size != rf.size or bytes_written != rf.size:
                    raise RuntimeError(
                        f"Size verification failed (expected {rf.size} bytes, got {actual_size} bytes). "
                        "Remote file was NOT deleted."
                    )

            # Atomically move into place
            os.replace(part_path, final_target)

            # Preserve remote modification time when available
            if rf.modified_at is not None:
                try:
                    ts = rf.modified_at.timestamp()
                    os.utime(final_target, (ts, ts))
                except OSError:
                    pass

            if options.delete_after_transfer:
                try:
                    self._backend.delete_file(rf)
                except Exception as exc:
                    if cb.on_log:
                        cb.on_log(
                            f"WARNING: Copied & verified '{rf.name}', but failed to delete from iPhone: {exc}"
                        )
                    return TransferItemResult(
                        remote_file=rf,
                        status=TransferStatus.FAILED,
                        local_path=final_target,
                        bytes_transferred=bytes_written,
                        verified=verified,
                        deleted_remote=False,
                        error=f"Saved locally, but remote delete failed: {exc}",
                    )

                if cb.on_log:
                    cb.on_log(f"Moved (copied, verified & deleted): {rf.remote_path} -> {final_target}")
                return TransferItemResult(
                    remote_file=rf,
                    status=TransferStatus.MOVED,
                    local_path=final_target,
                    bytes_transferred=bytes_written,
                    verified=verified,
                    deleted_remote=True,
                )

            if cb.on_log:
                cb.on_log(f"Copied & verified: {rf.remote_path} -> {final_target}")
            return TransferItemResult(
                remote_file=rf,
                status=TransferStatus.COPIED,
                local_path=final_target,
                bytes_transferred=bytes_written,
                verified=verified,
                deleted_remote=False,
            )

        except Exception as exc:
            self._cleanup_part(part_path)
            if cb.on_log:
                cb.on_log(f"ERROR transferring {rf.remote_path}: {exc}")
            return TransferItemResult(
                remote_file=rf,
                status=TransferStatus.FAILED,
                local_path=final_target,
                error=str(exc),
            )

    @staticmethod
    def _cleanup_part(part_path: Path) -> None:
        try:
            if part_path.exists():
                part_path.unlink()
        except OSError:
            pass
