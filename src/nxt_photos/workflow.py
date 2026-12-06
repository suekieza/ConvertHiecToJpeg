"""Batch state passed from one NXT processing node to the next."""

from collections import Counter
from dataclasses import dataclass
from pathlib import Path
import calendar
import shutil

from . import images


@dataclass
class Photo:
    source: Path
    current: Path


class Batch:
    def __init__(self, source, output, recursive=False, convert=True, denoise=False,
                 organize=False, by_day=False, include_videos=False, upscale=False,
                 upscaler="", luminance=4, color=6):
        if not source:
            raise ValueError("Choose a source folder.")
        self.source = Path(source).expanduser().resolve()
        self.output = Path(output or self.source / "Photo Output").expanduser().resolve()
        if not self.source.is_dir():
            raise ValueError(f"Source folder does not exist: {self.source}")
        if self.source.is_relative_to(self.output):
            raise ValueError("Choose an output folder inside or outside the source, separate from the source itself.")
        if not any((convert, denoise, organize, upscale)):
            raise ValueError("Select at least one processing step.")
        self.convert_enabled = convert
        self.denoise_enabled = denoise
        self.organize_enabled = organize
        self.upscale_enabled = upscale
        self.by_day = by_day
        self.luminance, self.color = int(luminance), int(color)
        if not 0 <= self.luminance <= 30 or not 0 <= self.color <= 30:
            raise ValueError("Denoise strengths must be between 0 and 30.")
        if upscale:
            executable = shutil.which(upscaler or "realesrgan-ncnn-vulkan")
            if not executable:
                raise ValueError("Choose the Real-ESRGAN executable or add it to PATH.")
            self.upscaler = Path(executable).resolve()
        suffixes = images.PHOTOS | ({".mp4"} if include_videos and organize else set())
        candidates = self.source.rglob("*") if recursive else self.source.iterdir()
        sources = [
            path for path in sorted(candidates)
            if not path.is_symlink() and path.is_file() and path.suffix.lower() in suffixes
            and not path.resolve().is_relative_to(self.output)
        ]
        self.photos = [Photo(path, path) for path in sources]
        self.jpg_sources = {str(path.with_suffix("")).casefold() for path in sources
                            if path.suffix.lower() in images.JPEG}
        self.heif_stems = Counter(str(path.with_suffix("")).casefold() for path in sources
                                  if path.suffix.lower() in images.HEIF)
        self.counts = Counter(found=len(sources), in_subfolders=sum(path.parent != self.source for path in sources))
        self.messages = []

    def apply(self, photo, destination, action, operation, reuse=False, fallback=None):
        try:
            if destination.exists() or destination.is_symlink():
                raise FileExistsError(destination)
            try:
                operation(photo.current, destination)
            except images.OutputDirectoryError as error:
                if fallback is None:
                    raise
                self.messages.append(f"{error}. Trying {fallback}")
                destination = fallback
                if destination.exists() or destination.is_symlink():
                    raise FileExistsError(destination)
                operation(photo.current, destination)
        except FileExistsError:
            self.counts["skipped"] += 1
            self.messages.append(f"Already exists: {destination}")
            if reuse and destination.is_file() and not destination.is_symlink():
                photo.current = destination
        except Exception as error:
            self.counts["errors"] += 1
            self.messages.append(f"{action} failed for {photo.source.name}: {error}")
        else:
            self.counts[action] += 1
            photo.current = destination
            if destination == fallback:
                self.messages.append(f"Saved beside source: {destination}")

    def convert_heif(self):
        if not self.convert_enabled:
            return
        for photo in self.photos:
            if photo.source.suffix.lower() not in images.HEIF:
                continue
            if str(photo.source.with_suffix("")).casefold() in self.jpg_sources:
                self.counts["skipped"] += 1
                self.messages.append(f"Using existing JPEG alongside {photo.source.name}.")
                continue
            relative = photo.source.relative_to(self.source)
            base = relative.name if self.heif_stems[str(photo.source.with_suffix("")).casefold()] > 1 else relative.stem
            destination = self.output / "converted" / relative.with_name(f"{base}.jpg")
            self.apply(photo, destination, "converted", images.convert_heif, reuse=True)

    def denoise(self):
        if not self.denoise_enabled:
            return
        for photo in self.photos:
            current = photo.current
            if current.suffix.lower() not in images.JPEG | {".png"} or current.stem.lower().endswith(("_denoise", "_denoised")):
                continue
            self.counts["denoise_candidates"] += 1
            relative = photo.source.relative_to(self.source)
            destination = self.output / "denoised" / relative.parent / f"{current.stem}_denoised{current.suffix.lower()}"
            fallback = photo.source.with_name(f"{current.stem}_denoise{current.suffix.lower()}")
            self.apply(photo, destination, "denoised",
                       lambda src, dst: images.denoise(src, dst, self.luminance, self.color),
                       reuse=True, fallback=fallback)

    def upscale(self):
        if not self.upscale_enabled:
            return
        for photo in self.photos:
            current = photo.current
            if current.suffix.lower() not in images.JPEG | {".png"} or current.stem.lower().endswith("_upscaled"):
                continue
            relative = photo.source.relative_to(self.source)
            destination = self.output / "upscaled" / relative.parent / f"{current.stem}_upscaled.png"
            self.apply(photo, destination, "upscaled",
                       lambda src, dst: images.upscale(src, dst, self.upscaler), reuse=True)

    def organize(self):
        if not self.organize_enabled:
            return
        categories = {".jpg": "jpegs", ".jpeg": "jpegs", ".png": "pngs", ".mp4": "mp4s"}
        for photo in self.photos:
            current = photo.current
            category = categories.get(current.suffix.lower())
            if not category:
                continue
            try:
                captured = images.capture_date(photo.source)
            except Exception as error:
                self.counts["errors"] += 1
                self.messages.append(f"Could not read capture date for {photo.source.name}: {error}")
                continue
            if captured is None:
                self.counts["skipped"] += 1
                self.messages.append(f"No readable EXIF capture date: {photo.source.name}")
                continue
            folder = self.output / str(captured.year) / calendar.month_name[captured.month]
            if self.by_day:
                folder /= f"{captured.day:02d}"
            destination = folder / category / current.name
            self.apply(photo, destination, "organized", copy_photo)

    def report(self):
        return {
            "output": str(self.output),
            **{key: self.counts[key] for key in ("found", "converted", "denoised", "upscaled", "organized", "skipped", "errors")},
            "in_subfolders": self.counts["in_subfolders"],
            "denoise_candidates": self.counts["denoise_candidates"] if self.denoise_enabled else None,
            "messages": self.messages,
        }


def copy_photo(source, destination):
    with images.new_output(destination) as staged:
        shutil.copy2(source, staged)
