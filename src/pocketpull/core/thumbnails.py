"""Image & HEIC thumbnail decoding utilities for PocketPull."""

from __future__ import annotations

import io
from typing import Optional

_HEIF_REGISTERED = False


def _ensure_heif_registered() -> None:
    global _HEIF_REGISTERED
    if _HEIF_REGISTERED:
        return
    try:
        import pillow_heif

        pillow_heif.register_heif_opener()
    except Exception:
        pass
    _HEIF_REGISTERED = True


def render_thumbnail_bytes(raw_bytes: bytes, max_size: int = 360) -> Optional[bytes]:
    """Decode raw image bytes (JPG, PNG, HEIC, WebP, GIF, etc.) into a PNG thumbnail."""
    if not raw_bytes:
        return None
    try:
        from PIL import Image, ImageOps

        _ensure_heif_registered()
        with Image.open(io.BytesIO(raw_bytes)) as img:
            img = ImageOps.exif_transpose(img)
            img.thumbnail((max_size, max_size), Image.Resampling.LANCZOS)
            if img.mode not in ("RGB", "RGBA"):
                img = img.convert("RGB")
            buf = io.BytesIO()
            img.save(buf, format="PNG", optimize=True)
            return buf.getvalue()
    except Exception:
        return None


def render_video_thumbnail_from_fileobj(fileobj: object, max_size: int = 360) -> Optional[bytes]:
    """Decode the first video frame from a seekable file-like object into a PNG thumbnail.

    Reads only the container index (`moov`) and first keyframe — extracts a thumbnail
    from multi-gigabyte iPhone .MOV/.MP4 videos in ~0.2-0.4s without downloading the whole file.
    """
    try:
        import av
        from PIL import Image

        with av.open(fileobj, mode="r") as container:
            if not container.streams.video:
                return None
            stream = container.streams.video[0]
            stream.thread_type = "AUTO"
            # Determine rotation angle (portrait iPhone videos store 90 / 270 / -90 metadata)
            rotation = 0
            try:
                rot_meta = stream.metadata.get("rotate")
                if rot_meta is not None:
                    rotation = int(round(float(rot_meta))) % 360
            except Exception:
                rotation = 0

            for frame in container.decode(stream):
                img = frame.to_image()
                if rotation == 90:
                    img = img.transpose(Image.Transpose.ROTATE_270)
                elif rotation == 180:
                    img = img.transpose(Image.Transpose.ROTATE_180)
                elif rotation == 270:
                    img = img.transpose(Image.Transpose.ROTATE_90)
                img.thumbnail((max_size, max_size), Image.Resampling.LANCZOS)
                if img.mode not in ("RGB", "RGBA"):
                    img = img.convert("RGB")
                buf = io.BytesIO()
                img.save(buf, format="PNG", optimize=True)
                return buf.getvalue()
    except Exception:
        return None
    return None


def generate_demo_image_bytes(
    title: str,
    accent_rgb: tuple[int, int, int],
    fmt: str = "JPEG",
    width: int = 640,
    height: int = 480,
) -> bytes:
    """Create a real synthetic photo for Demo Mode previews and tests."""
    from PIL import Image, ImageDraw

    _ensure_heif_registered()
    img = Image.new("RGB", (width, height))
    draw = ImageDraw.Draw(img)

    r0, g0, b0 = accent_rgb
    # Smooth vertical gradient backdrop
    for y in range(height):
        t = y / max(1, height - 1)
        r = int(r0 * (1 - t) + 15 * t)
        g = int(g0 * (1 - t) + 23 * t)
        b = int(b0 * (1 - t) + 42 * t)
        draw.line([(0, y), (width, y)], fill=(r, g, b))

    # Stylized sun/hills landscape accent
    draw.ellipse([width - 170, 55, width - 70, 155], fill=(253, 224, 71))
    draw.polygon(
        [(0, height), (width // 3, height - 170), (width * 2 // 3, height)],
        fill=(30, 41, 59),
    )
    draw.polygon(
        [(width // 3, height), (width * 3 // 4, height - 210), (width, height)],
        fill=(15, 23, 42),
    )
    draw.rectangle([24, height - 64, width - 24, height - 20], fill=(15, 23, 42))
    draw.text((38, height - 50), f"iPhone Pull Demo · {title}", fill=(241, 245, 249))

    buf = io.BytesIO()
    save_fmt = fmt.upper()
    if save_fmt == "HEIF":
        try:
            img.save(buf, format="HEIF", quality=75)
            return buf.getvalue()
        except Exception:
            save_fmt = "JPEG"
    if save_fmt == "PNG":
        img.save(buf, format="PNG")
    else:
        img.save(buf, format="JPEG", quality=85)
    return buf.getvalue()
