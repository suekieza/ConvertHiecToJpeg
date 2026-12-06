from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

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
