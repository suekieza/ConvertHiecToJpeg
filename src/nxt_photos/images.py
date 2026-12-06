"""Photo operations shared by the NXT graph and Python callers."""

from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
import os
import shutil
import subprocess
from tempfile import NamedTemporaryFile, TemporaryDirectory

from PIL import Image, ImageOps
from pillow_heif import register_heif_opener

register_heif_opener()

HEIF = {".heic", ".heif"}
JPEG = {".jpg", ".jpeg"}
PHOTOS = HEIF | JPEG | {".png"}


class OutputDirectoryError(OSError):
    """The requested output directory could not be prepared."""


def ensure_directory(directory):
    """Create missing directories from the nearest existing parent downward."""
    missing = []
    while not directory.is_dir():
        if directory.exists() or directory.is_symlink() or directory == directory.parent:
            raise OutputDirectoryError(f"Output directory is unavailable: {directory}")
        missing.append(directory)
        directory = directory.parent

    for path in reversed(missing):
        try:
            path.mkdir(exist_ok=True)
        except OSError as error:
            raise OutputDirectoryError(f"Could not create output folder {path}: {error}") from error


@contextmanager
def new_output(destination):
    """Publish only complete files, without replacing an existing destination."""
    ensure_directory(destination.parent)
    # Stage in the destination directory without requiring another mkdir.
    with NamedTemporaryFile(prefix=".nxt-photos-", suffix=destination.suffix,
                            dir=destination.parent, delete=False) as temp:
        staged = Path(temp.name)
    try:
        yield staged
        if os.name == "nt":
            staged.rename(destination)
        else:
            os.link(staged, destination)
    finally:
        staged.unlink(missing_ok=True)


def metadata(image):
    return {key: image.info[key] for key in ("exif", "icc_profile") if image.info.get(key)}


def convert_heif(source, destination):
    with Image.open(source) as original, new_output(destination) as staged:
        photo = ImageOps.exif_transpose(original).convert("RGB")
        photo.save(staged, format="JPEG", quality=95, **metadata(photo))


def denoise(source, destination, luminance=4, color=6):
    import cv2
    import numpy as np

    with Image.open(source) as original, new_output(destination) as staged:
        oriented = ImageOps.exif_transpose(original)
        photo = oriented.convert("RGB")
        bgr = cv2.cvtColor(np.asarray(photo), cv2.COLOR_RGB2BGR)
        cleaned = cv2.fastNlMeansDenoisingColored(bgr, None, luminance, color, 7, 21)
        result = Image.fromarray(cv2.cvtColor(cleaned, cv2.COLOR_BGR2RGB))
        options = metadata(photo)
        if destination.suffix.lower() == ".png":
            if "A" in oriented.getbands() or "transparency" in oriented.info:
                result.putalpha(oriented.convert("RGBA").getchannel("A"))
            result.save(staged, format="PNG", **options)
        else:
            result.save(staged, format="JPEG", quality=95, **options)


def upscale(source, destination, executable):
    with TemporaryDirectory(prefix="nxt-upscale-") as temp:
        input_path = Path(temp) / "input.png"
        output_path = Path(temp) / "upscaled.png"
        with Image.open(source) as image:
            photo = ImageOps.exif_transpose(image).convert("RGB")
            options = metadata(photo)
            photo.save(input_path, format="PNG")
        process = subprocess.run(
            [str(executable), "-i", str(input_path), "-o", str(output_path),
             "-m", str(executable.parent / "models"), "-n", "realesrgan-x4plus", "-s", "4"],
            cwd=executable.parent, capture_output=True, text=True, errors="replace",
        )
        if process.returncode:
            raise RuntimeError(process.stderr.strip() or f"Real-ESRGAN exited with {process.returncode}")
        with Image.open(output_path) as result, new_output(destination) as staged:
            result.save(staged, format="PNG", **options)


def capture_date(path):
    if path.suffix.lower() == ".mp4":
        ffprobe = shutil.which("ffprobe")
        if ffprobe:
            try:
                result = subprocess.run(
                    [ffprobe, "-v", "error", "-show_entries", "format_tags=creation_time",
                     "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
                    capture_output=True, text=True, check=True, timeout=10,
                )
                return datetime.fromisoformat(result.stdout.strip().replace("Z", "+00:00"))
            except (ValueError, OSError, subprocess.SubprocessError):
                pass
        return datetime.fromtimestamp(path.stat().st_mtime)

    with Image.open(path) as photo:
        exif = photo.getexif()
        timestamp = exif.get_ifd(34665).get(36867) or exif.get(36867)
    if isinstance(timestamp, str):
        try:
            return datetime.strptime(timestamp.strip(" \x00"), "%Y:%m:%d %H:%M:%S")
        except ValueError:
            pass
    return None
