"""Qt front end for the NXT photo processing graph."""

from pathlib import Path
import sys

from PySide6 import QtCore, QtWidgets as Qt

from .graph import run


class PathField(Qt.QWidget):
    def __init__(self, placeholder, file=False):
        super().__init__()
        self.text = Qt.QLineEdit()
        self.text.setPlaceholderText(placeholder)
        self.file = file
        browse = Qt.QPushButton("Browse…")
        browse.clicked.connect(self.browse)
        layout = Qt.QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.text)
        layout.addWidget(browse)

    def browse(self):
        initial = self.text.text().strip() or str(Path.home())
        if self.file:
            selected, _ = Qt.QFileDialog.getOpenFileName(self, "Select Real-ESRGAN", initial)
        else:
            selected = Qt.QFileDialog.getExistingDirectory(self, "Choose folder", initial)
        if selected:
            self.text.setText(selected)

    def value(self):
        return self.text.text().strip()


class Worker(QtCore.QThread):
    success = QtCore.Signal(dict)
    failure = QtCore.Signal(str)

    def __init__(self, settings, parent):
        super().__init__(parent)
        self.settings = settings

    def run(self):
        try:
            result = run(**self.settings)
        except Exception as error:
            self.failure.emit(str(error))
        else:
            self.success.emit(result)


class Window(Qt.QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("NXT Photo Tools")
        self.resize(660, 510)
        self.worker = None
        layout = Qt.QVBoxLayout(self)
        self.settings = Qt.QWidget()
        form = Qt.QFormLayout(self.settings)
        form.setContentsMargins(0, 0, 0, 0)
        self.source = PathField("Choose your camera or photo folder")
        self.output = PathField("Defaults to Photo Output inside the source")
        form.addRow("Source folder", self.source)
        form.addRow("Output folder", self.output)
        self.recursive = Qt.QCheckBox("Include subfolders")
        form.addRow("", self.recursive)

        self.convert = Qt.QCheckBox("Convert HEIC / HEIF to JPEG")
        self.convert.setChecked(True)
        form.addRow("1. Convert", self.convert)

        self.denoise = Qt.QCheckBox("Denoise JPEG and PNG")
        form.addRow("2. Denoise", self.denoise)
        strengths = Qt.QWidget()
        strength_row = Qt.QHBoxLayout(strengths)
        strength_row.setContentsMargins(0, 0, 0, 0)
        self.luminance = Qt.QSpinBox()
        self.color = Qt.QSpinBox()
        for label, field, value in (("Luminance", self.luminance, 4), ("Colour", self.color, 6)):
            field.setRange(0, 30)
            field.setValue(value)
            field.setAccessibleName(label)
            strength_row.addWidget(Qt.QLabel(label))
            strength_row.addWidget(field)
        strength_row.addStretch()
        strengths.setEnabled(False)
        self.denoise.toggled.connect(strengths.setEnabled)
        form.addRow("", strengths)

        self.upscale = Qt.QCheckBox("Upscale 4× with Real-ESRGAN")
        form.addRow("3. Upscale", self.upscale)
        self.upscaler = PathField("Real-ESRGAN executable (optional if on PATH)", file=True)
        self.upscaler.setEnabled(False)
        self.upscale.toggled.connect(self.upscaler.setEnabled)
        form.addRow("", self.upscaler)

        self.organize = Qt.QCheckBox("Copy into year and month folders by capture date")
        form.addRow("4. Organize", self.organize)
        self.by_day = Qt.QCheckBox("Add day folders")
        self.include_videos = Qt.QCheckBox("Include MP4 files in sorting")
        for field in (self.by_day, self.include_videos):
            field.setEnabled(False)
            self.organize.toggled.connect(field.setEnabled)
            form.addRow("", field)
        layout.addWidget(self.settings)

        self.start = Qt.QPushButton("Run selected steps")
        self.start.clicked.connect(self.start_batch)
        layout.addWidget(self.start)
        self.progress = Qt.QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.hide()
        layout.addWidget(self.progress)
        self.log = Qt.QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setPlaceholderText("Results and skipped files appear here.")
        layout.addWidget(self.log)

    @QtCore.Slot()
    def start_batch(self):
        settings = {name: getattr(self, name).isChecked() for name in (
            "recursive", "convert", "denoise", "upscale", "organize", "by_day", "include_videos")}
        if not self.source.value():
            self.log.setPlainText("Choose a source folder.")
            return
        if not any(settings[name] for name in ("convert", "denoise", "upscale", "organize")):
            self.log.setPlainText("Select at least one processing step.")
            return
        settings.update(source=self.source.value(), output=self.output.value(),
                        upscaler=self.upscaler.value(), luminance=self.luminance.value(),
                        color=self.color.value())
        self.log.setPlainText("Processing photos…")
        self.settings.setEnabled(False)
        self.start.setEnabled(False)
        self.progress.show()
        self.worker = Worker(settings, self)
        self.worker.success.connect(self.show_results)
        self.worker.failure.connect(self.log.setPlainText)
        self.worker.finished.connect(self.finish_batch)
        self.worker.start()

    @QtCore.Slot(dict)
    def show_results(self, report):
        counts = " · ".join(f"{key.title()} {report[key]}" for key in
                            ("converted", "denoised", "upscaled", "organized", "skipped", "errors"))
        scan = f"Media files found: {report['found']} ({report['in_subfolders']} in subfolders)"
        if report["denoise_candidates"] is not None:
            scan += f" · Eligible for denoise: {report['denoise_candidates']}"
        self.log.setPlainText("\n".join([scan, counts, f"Output folder: {report['output']}", *report["messages"]]))

    @QtCore.Slot()
    def finish_batch(self):
        self.worker.deleteLater()
        self.worker = None
        self.progress.hide()
        self.settings.setEnabled(True)
        self.start.setEnabled(True)

    def closeEvent(self, event):
        if self.worker is not None:
            self.log.appendPlainText("Wait for the batch to finish before closing.")
            event.ignore()
        else:
            super().closeEvent(event)


_window = None


def _show_window():
    global _window
    if _window is None:
        _window = Window()
    if _window.isMinimized():
        _window.showNormal()
    else:
        _window.show()
    _window.raise_()
    _window.activateWindow()


def show():
    app = Qt.QApplication.instance()
    if app is None:
        app = Qt.QApplication(sys.argv)
        _show_window()
        return app.exec()
    if QtCore.QThread.currentThread() == app.thread():
        _show_window()
    else:
        # NXT executes nodes on a worker. Widgets belong to the Qt GUI thread.
        QtCore.QTimer.singleShot(0, app, _show_window)
    return 0


def main():
    return show()
