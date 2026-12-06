from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PIL import Image
from pillow_heif import register_heif_opener

from nxt_photos.graph import run


class WorkflowTest(unittest.TestCase):
    def test_camera_batch_and_rerun(self):
        register_heif_opener()
        with TemporaryDirectory(prefix="nxt photo test ") as folder:
            source = Path(folder)
            exif = Image.Exif()
            exif[34665] = {36867: "2026:10:21 09:16:17"}
            image = Image.new("RGB", (32, 24), "purple")
            heic = source / "lantern.HEIC"
            image.save(heic, format="HEIF", exif=exif)
            bad = source / "unreadable.HEIC"
            bad.write_text("Not a photo")
            png = source / "overlay.png"
            exif[274] = 6
            Image.new("RGBA", (32, 24), (100, 50, 25, 123)).save(png, exif=exif)

            settings = dict(source=source, recursive=True, denoise=True, organize=True, by_day=True)
            report = run(**settings)
            self.assertEqual((report["converted"], report["denoised"], report["organized"], report["errors"]),
                             (1, 2, 2, 1))
            output = source / "Photo Output"
            jpeg = output / "2026" / "October" / "21" / "jpegs" / "lantern_denoised.jpg"
            with Image.open(jpeg) as result:
                self.assertEqual(result.size, (32, 24))
                self.assertEqual(result.getexif().get_ifd(34665)[36867], "2026:10:21 09:16:17")
            with Image.open(output / "denoised" / "overlay_denoised.png") as result:
                self.assertEqual(result.size, (24, 32))
                self.assertEqual(result.getchannel("A").getextrema(), (123, 123))
            snapshot = jpeg.read_bytes()

            rerun = run(**settings)
            self.assertEqual(rerun["found"], 3)
            self.assertEqual((rerun["converted"], rerun["denoised"], rerun["organized"]), (0, 0, 0))
            self.assertEqual(jpeg.read_bytes(), snapshot)
            self.assertTrue(all(p.is_file() for p in (heic, png, bad)))


    def test_first_denoise_creates_output_parents_before_subfolders(self):
        with TemporaryDirectory() as folder:
            source = Path(folder)
            photo = source / "camera.jpg"
            Image.new("RGB", (32, 24), "purple").save(photo)
            mkdir = Path.mkdir

            def mkdir_with_existing_parent(path, *args, **kwargs):
                if not path.parent.is_dir():
                    raise FileNotFoundError(f"Parent must exist before mkdir: {path.parent}")
                return mkdir(path, *args, **kwargs)

            with patch.object(Path, "mkdir", mkdir_with_existing_parent):
                report = run(source=source, convert=False, denoise=True)

            self.assertEqual(report["errors"], 0, report["messages"])
            self.assertEqual(report["denoised"], 1)
            self.assertTrue((source / "Photo Output" / "denoised" / "camera_denoised.jpg").is_file())
            self.assertTrue(photo.is_file())

    def test_denoise_falls_back_without_creating_a_folder_or_overwriting(self):
        with TemporaryDirectory() as folder:
            source = Path(folder)
            photo = source / "camera.jpg"
            Image.new("RGB", (32, 24), "purple").save(photo)
            original = photo.read_bytes()

            with patch.object(Path, "mkdir", side_effect=PermissionError("Directory blocked")):
                first = run(source=source, convert=False, denoise=True)
                fallback = source / "camera_denoise.jpg"
                cleaned = fallback.read_bytes()
                second = run(source=source, convert=False, denoise=True)

            self.assertEqual(first["denoised"], 1, first["messages"])
            self.assertIn(f"Saved beside source: {fallback}", first["messages"])
            self.assertEqual(second["denoised"], 0, second["messages"])
            self.assertEqual(second["skipped"], 1)
            self.assertEqual(fallback.read_bytes(), cleaned)
            self.assertEqual(photo.read_bytes(), original)
            self.assertFalse((source / "Photo Output").exists())


    def test_report_distinguishes_scanned_media_from_denoise_candidates(self):
        with TemporaryDirectory() as folder:
            source = Path(folder)
            image = Image.new("RGB", (24, 24), "purple")
            image.save(source / "camera.jpg")
            image.save(source / "camera_denoise.jpg")
            nested = source / "nested"
            nested.mkdir()
            (nested / "camera.heic").touch()

            report = run(source=source, recursive=True, convert=False, denoise=True)

            self.assertEqual(report["found"], 3)
            self.assertEqual(report["in_subfolders"], 1)
            self.assertEqual(report["denoise_candidates"], 1)
            self.assertEqual(report["denoised"], 1)
