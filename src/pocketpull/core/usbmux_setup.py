"""Cross-platform Apple USB (usbmuxd) detection and guided installation helpers."""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
import sys
from dataclasses import dataclass
from typing import Optional

APPLE_DEVICES_MSSTORE_ID = "9NP83LWLPZ9K"
APPLE_DEVICES_STORE_URI = f"ms-windows-store://pdp/?productid={APPLE_DEVICES_MSSTORE_ID}"
APPLE_DEVICES_AUMID = "AppleInc.AppleDevices_nzyj5cx40ttqa!App"


@dataclass(frozen=True, slots=True)
class UsbmuxStatus:
    """Snapshot of Apple USB (`usbmuxd`) availability on the current host."""

    available: bool
    platform: str
    summary: str
    detail: str


def is_usbmux_running(timeout_s: float = 0.25) -> bool:
    """Fast non-blocking check for whether the Apple USB muxer (`usbmuxd`) is reachable."""
    if sys.platform == "win32":
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(timeout_s)
        try:
            sock.connect(("127.0.0.1", 27015))
            return True
        except OSError:
            return False
        finally:
            sock.close()

    # macOS & Linux use the /var/run/usbmuxd UNIX domain socket
    sock_path = "/var/run/usbmuxd"
    if not os.path.exists(sock_path):
        return False
    if hasattr(socket, "AF_UNIX"):
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(timeout_s)
        try:
            sock.connect(sock_path)
            return True
        except OSError:
            return False
        finally:
            sock.close()
    return True


def get_usbmux_status() -> UsbmuxStatus:
    """Return a user-friendly status summary for Apple USB support."""
    running = is_usbmux_running()
    plat = sys.platform

    if running:
        extra = (
            " If your iPhone still only shows as Windows Native PTP/WPD, click Agree inside Apple Devices, "
            "unlock your iPhone, tap 'Trust This Computer', and unplug/replug the USB cable once."
            if plat == "win32"
            else ""
        )
        return UsbmuxStatus(
            available=True,
            platform=plat,
            summary="Apple USB Support (usbmuxd) is active",
            detail=(
                "Full 5-section iPhone access is available (Photos & Videos, Voice Memos, "
                "App Documents, Downloads, and All USB Files)." + extra
            ),
        )

    if plat == "win32":
        if is_apple_devices_installed():
            return UsbmuxStatus(
                available=False,
                platform=plat,
                summary="Apple Devices is installed — launch it once to start USB service",
                detail=(
                    "Apple Devices is installed on this PC, but its background USB service (usbmuxd) "
                    "isn't running yet. Click 'Launch Apple Devices' below, accept any welcome prompt, "
                    "then click 'Check Status & Refresh Devices'."
                ),
            )
        return UsbmuxStatus(
            available=False,
            platform=plat,
            summary="Apple USB Support is not installed or not running",
            detail=(
                "Photos & Videos already work via Windows Native PTP/WPD. "
                "Install Apple Devices (Microsoft Store) to unlock Voice Memos, App Documents, "
                "Downloads & Media, and faster full-library USB scanning."
            ),
        )

    if plat == "darwin":
        return UsbmuxStatus(
            available=False,
            platform=plat,
            summary="macOS usbmuxd socket not reachable",
            detail=(
                "Apple USB support is built into macOS. Try reconnecting your iPhone, "
                "unlocking it, and tapping 'Trust This Computer'."
            ),
        )

    return UsbmuxStatus(
        available=False,
        platform=plat,
        summary="Linux usbmuxd service is not running",
        detail=(
            "Install and start `usbmuxd` using your distribution's package manager to enable "
            "full iPhone USB access."
        ),
    )


def has_winget() -> bool:
    """Return True if `winget` is available on Windows."""
    return sys.platform == "win32" and shutil.which("winget") is not None


def windows_apple_devices_winget_cmd() -> list[str]:
    """Return the official winget command to install Apple Devices from Microsoft Store."""
    return [
        "winget",
        "install",
        APPLE_DEVICES_MSSTORE_ID,
        "--source",
        "msstore",
        "--accept-package-agreements",
        "--accept-source-agreements",
    ]


def linux_install_command() -> tuple[str, str]:
    """Return `(distro_hint, command)` for installing & enabling `usbmuxd` on Linux."""
    if shutil.which("apt-get") or shutil.which("apt"):
        return (
            "Debian / Ubuntu",
            "sudo apt update && sudo apt install -y usbmuxd libimobiledevice-utils && sudo systemctl enable --now usbmuxd",
        )
    if shutil.which("dnf"):
        return (
            "Fedora / RHEL",
            "sudo dnf install -y usbmuxd libimobiledevice-utils && sudo systemctl enable --now usbmuxd",
        )
    if shutil.which("pacman"):
        return (
            "Arch / Manjaro",
            "sudo pacman -S --needed usbmuxd libimobiledevice && sudo systemctl enable --now usbmuxd",
        )
    if shutil.which("zypper"):
        return (
            "openSUSE",
            "sudo zypper install -y usbmuxd libimobiledevice-tools && sudo systemctl enable --now usbmuxd",
        )
    return (
        "Linux",
        "sudo apt install -y usbmuxd && sudo systemctl enable --now usbmuxd",
    )


def is_apple_devices_installed() -> bool:
    """Return True if Microsoft Store Apple Devices (`AppleInc.AppleDevices`) is installed on Windows."""
    if sys.platform != "win32":
        return False
    # Fast (<1ms) Windows Registry check for the installed AppX package — avoids spawning PowerShell!
    try:
        import winreg

        key_path = (
            r"Software\Classes\Local Settings\Software\Microsoft\Windows\CurrentVersion"
            r"\AppModel\Repository\Packages"
        )
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
            idx = 0
            while True:
                try:
                    sub = winreg.EnumKey(key, idx)
                except OSError:
                    break
                if sub.startswith("AppleInc.AppleDevices_"):
                    return True
                idx += 1
        return False
    except OSError:
        pass

    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        res = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                "(Get-AppxPackage -Name 'AppleInc.AppleDevices' -ErrorAction SilentlyContinue) -ne $null",
            ],
            capture_output=True,
            text=True,
            timeout=5,
            creationflags=creationflags,
        )
        return res.stdout.strip().lower() == "true"
    except Exception:
        return False


def launch_apple_devices_app() -> Optional[str]:
    """Launch Microsoft Store Apple Devices so it starts `AppleMobileDeviceProcess` (port 27015).

    Returns None on success or an error string on failure.
    """
    if sys.platform != "win32":
        return "Apple Devices is only available on Windows."
    try:
        subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{APPLE_DEVICES_AUMID}"])
        return None
    except OSError as exc:
        return str(exc)


def open_microsoft_store_apple_devices() -> Optional[str]:
    """Launch Microsoft Store directly to the official Apple Devices page on Windows.

    Returns None on success or an error string on failure.
    """
    if sys.platform != "win32":
        return "Microsoft Store is only available on Windows."
    try:
        os.startfile(APPLE_DEVICES_STORE_URI)  # type: ignore[attr-defined]
        return None
    except OSError as exc:
        return str(exc)
