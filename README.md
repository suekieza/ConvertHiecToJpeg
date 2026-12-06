# ConvertHiecToJpeg

NXT Photo Tools converts phone photos, denoises them, and organizes copies by capture date. Open the Qt widget from NXT or run the processing graph on its own.

## Run on Windows

Install Python 3.11–3.13 and clone this repository. Open Command Prompt in the repository folder and run:

```bat
py -3.12 -m venv .venv
.venv\Scripts\activate.bat
python -m pip install -e ".[ui]" nxt-editor==4.14.0
nxt ui
```

In the NXT editor, open `src/nxt_photos/graphs/PhotoTools.nxt` and execute **PhotoTools_GUI**. Run `nxt-photos` from the same environment to open the widget on its own.

1. Choose a source folder and tick **Include subfolders** if needed.
2. Select the steps you want. With conversion enabled, HEIC and HEIF become quality-95 JPEGs with camera orientation applied and EXIF and ICC profiles carried over. If an original JPEG already sits beside a HEIC with the same base name, the JPEG is used for the subsequent steps.
3. Enable denoising to apply the existing OpenCV settings of **4 luminance / 6 colour**, or adjust the strengths. JPEG and PNG files keep their respective formats and get the `_denoised` suffix.
4. Optionally upscale 4×. Install Real-ESRGAN NCNN Vulkan separately, keep its `models` directory next to the executable, and select the executable in the widget. Upscaled files are PNGs.
5. Enable organizing to copy the latest successful version of each image into `Year/Month/jpegs` or `Year/Month/pngs`. **Add day folders** inserts the day before the media folder, for example `2026/October/21/jpegs`. Images without an EXIF capture date are listed as skipped. Optional MP4 sorting uses embedded creation time via `ffprobe` when available, with last-modified time as a fallback.

Results go into **Photo Output** under the source by default. Intermediate outputs live in `converted`, `denoised`, and `upscaled`. Source files stay in place. Existing outputs are skipped, and existing intermediate results at the same path are reused. If the denoise output folder cannot be created, the workflow tries a separate `_denoise` copy beside the source and reports where it saved it. Existing copies are preserved. Choose a fresh output folder to compare different denoise settings. Sorted copies with identical destination names are logged as skips.

## Windows output folder permissions

The Python executable running NXT needs write permission for the output folder. On Windows, NXT Photo Tools can find your images and still report `[WinError 2]` when it tries to create `Photo Output` under `Pictures`. A blocked Python write can cause this even when the source path exists.

Choose an **Output folder** that Python can write to and run the batch again. If you use Controlled folder access, check **Windows Security → Virus & threat protection → Protection history** for a blocked `python.exe` entry at the time of the run. The `_denoise` fallback also needs write access to the source folder.

## If the widget does not open

Launch NXT with `nxt ui` from the activated environment above, so the editor and the installed photo tools use the same Python. Open `PhotoTools.nxt`, select **PhotoTools_GUI**, and execute that node. If it still does not open, check NXT’s **Show Log** for the traceback. Run `nxt-photos` from the same Command Prompt to check the widget independently.

## Run the processing graph

Open the teal **ProcessPhotos** layer to inspect the processing steps. Set the attributes on **ProcessPhotos** and execute the node, or call it from Python:

```python
from nxt_photos.graph import run

report = run(
    source=r"C:\Pictures\Camera",
    denoise=True,
    organize=True,
    by_day=True,
)
```

For headless use, install with `python -m pip install -e .`. Run `python -m unittest discover -s tests -v` to test the processing graph with generated photos.
