"""Prism RGB desktop interface."""

from dataclasses import replace
from datetime import datetime
from threading import Event

from PySide6.QtCore import QObject, QRectF, QRunnable, Qt, QThreadPool, QTimer, Signal, Slot
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QApplication, QColorDialog, QFileDialog, QFrame, QHBoxLayout, QLabel,
    QLineEdit, QMainWindow, QMessageBox, QPlainTextEdit, QPushButton, QSlider,
    QVBoxLayout, QWidget,
)

from prism_rgb.device import Detection, detect_keyboard
from prism_rgb.live_rgb import FRAME_INTERVAL_SECONDS, LiveKeyboard, solid_frame
from prism_rgb.profiles import Profile, load_profile, normalize_color, save_profile


_KEY_ROWS = (
    (("Esc", 1), *((key, 1) for key in "1234567890-="), ("Backspace", 2)),
    (("Tab", 1.5), *((key, 1) for key in "QWERTYUIOP[]"), ("\\", 1.5)),
    (("Caps Lock", 1.75), *((key, 1) for key in "ASDFGHJKL;'"), ("Enter", 2.25)),
    (("Shift", 2.25), *((key, 1) for key in "ZXCVBNM,./"), ("Shift", 2.75)),
    (("Ctrl", 1.25), ("Win", 1.25), ("Alt", 1.25), ("Space", 6.25),
     ("Alt", 1.25), ("Fn", 1.25), ("Menu", 1.25), ("Ctrl", 1.25)),
)

_STYLE = """
QWidget { color: #edf0fa; font-family: 'Segoe UI'; font-size: 13px; }
QMainWindow, QWidget#surface { background: #10121b; }
QFrame#card { background: #181b27; border: 1px solid #2b3042; border-radius: 15px; }
QLabel#brand { font-size: 29px; font-weight: 700; }
QLabel#section { font-size: 18px; font-weight: 650; }
QLabel#device { font-size: 14px; font-weight: 650; }
QLabel#muted { color: #a6aec5; }
QLabel#value { color: #c4b5ff; font-weight: 650; }
QPushButton, QLineEdit {
    background: #232737; border: 1px solid #363d53; border-radius: 8px; padding: 8px 12px;
}
QPushButton:hover { background: #30354a; }
QPushButton:focus, QLineEdit:focus { border-color: #a991ff; }
QPushButton:checked { background: #392b63; border-color: #a991ff; }
QPushButton:disabled { color: #9097ac; background: #202331; border-color: #2d3141; }
QLineEdit { font-family: Consolas; }
QSlider::groove:horizontal { height: 6px; background: #34394c; border-radius: 3px; }
QSlider::sub-page:horizontal { background: #a991ff; border-radius: 3px; }
QSlider::handle:horizontal {
    background: #e1d7ff; width: 16px; margin: -5px 0; border-radius: 8px;
}
QPlainTextEdit {
    background: #11131d; color: #b4bdd5; border: 1px solid #2b3042; border-radius: 8px;
    font-family: Consolas; padding: 8px;
}
"""


def label(text, style=""):
    widget = QLabel(text)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    widget.setObjectName(style)
    return widget


def card():
    panel = QFrame()
    panel.setObjectName("card")
    column = QVBoxLayout(panel)
    column.setContentsMargins(18, 16, 18, 16)
    column.setSpacing(12)
    return panel, column


class KeyboardPreview(QWidget):
    def __init__(self):
        super().__init__()
        self.profile = Profile()
        self.setMinimumHeight(260)
        self.setAccessibleName("Illustration of the current preset on a generic keyboard")

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        unit = min((self.width() - 28) / 15, (self.height() - 36) / 5)
        start_x = (self.width() - 15 * unit) / 2
        start_y = (self.height() - 5 * unit) / 2
        painter.setPen(QPen(QColor("#32384d"), 1))
        painter.setBrush(QColor("#11131f"))
        painter.drawRoundedRect(QRectF(start_x - 12, start_y - 12,
                                       15 * unit + 24, 5 * unit + 24), 13, 13)
        font = QFont("Segoe UI")
        font.setPixelSize(max(8, min(12, int(unit * 0.24))))
        painter.setFont(font)
        strength = self.profile.brightness / 100 if self.profile.enabled else 0
        tint = QColor(self.profile.color)
        base = QColor("#24293b")
        fill = QColor.fromRgbF(*(
            original + (colored - original) * strength * 0.32
            for original, colored in zip(base.getRgbF()[:3], tint.getRgbF()[:3])
        ))
        border = QColor(tint)
        border.setAlphaF(0.28 + strength * 0.60)
        if not strength:
            border = QColor("#42485b")
        for row_index, row in enumerate(_KEY_ROWS):
            x = start_x
            for name, width in row:
                rect = QRectF(x + 2, start_y + row_index * unit + 2,
                              width * unit - 4, unit - 4)
                painter.setPen(QPen(border, 1))
                painter.setBrush(fill)
                painter.drawRoundedRect(rect, 5, 5)
                painter.setPen(QColor("#e4e8f6"))
                painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, name)
                x += width * unit


class ScanSignals(QObject):
    done = Signal(object)


class Scan(QRunnable):
    def __init__(self):
        super().__init__()
        self.signals = ScanSignals()

    def run(self):
        try:
            state = detect_keyboard()
        except Exception as error:
            state = Detection("error", "Detection failed", str(error))
        self.signals.done.emit(state)


class LightingSignals(QObject):
    ready = Signal()
    done = Signal(str)


class Lighting(QRunnable):
    def __init__(self, profile):
        super().__init__()
        self.profile = profile
        self.stop = Event()
        self.signals = LightingSignals()

    def run(self):
        error = ""
        try:
            with LiveKeyboard() as keyboard:
                last = None
                while not self.stop.is_set():
                    profile = self.profile
                    if profile != last:
                        report = solid_frame(profile.color, profile.brightness, profile.enabled)
                    keyboard.send(report)
                    if last is None:
                        self.signals.ready.emit()
                    last = profile
                    self.stop.wait(FRAME_INTERVAL_SECONDS)
        except (OSError, ValueError) as failure:
            error = str(failure)
        finally:
            self.signals.done.emit(error)


class Window(QMainWindow):
    detection_changed = Signal(object)

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Prism RGB")
        self.resize(1060, 650)
        self.setMinimumSize(840, 570)
        self.profile = Profile()
        self.scan = None
        self.detection = None
        self.lighting = None

        surface = QWidget()
        surface.setObjectName("surface")
        self.setCentralWidget(surface)
        layout = QVBoxLayout(surface)
        layout.setContentsMargins(28, 22, 28, 22)
        layout.setSpacing(16)
        layout.addLayout(self._header())

        content = QHBoxLayout()
        content.setSpacing(14)
        preview_panel, preview_column = card()
        preview_column.addWidget(label("Keyboard preview", "section"))
        preview_column.addWidget(label("Generic layout · Changes appear here", "muted"))
        self.preview = KeyboardPreview()
        preview_column.addWidget(self.preview, 1)
        content.addWidget(preview_panel, 1)
        content.addWidget(self._preset_panel())
        layout.addLayout(content, 1)
        layout.addLayout(self._footer())

        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(150)
        self.log.setFixedHeight(112)
        self.log.setAccessibleName("Diagnostic log")
        self.log.hide()
        layout.addWidget(self.log)
        self._render_profile()

        self.timer = QTimer(self)
        self.timer.setInterval(3000)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()
        QTimer.singleShot(0, self.refresh)

    def _header(self):
        line = QHBoxLayout()
        line.setSpacing(12)
        line.addWidget(label("Prism RGB", "brand"))
        line.addStretch()
        self.indicator = label("●", "value")
        self.indicator.setAccessibleName("Device status")
        line.addWidget(self.indicator)
        state = QVBoxLayout()
        state.setSpacing(2)
        self.device = label("Detecting keyboard", "device")
        self.detail = label("", "muted")
        self.detail.setMaximumWidth(310)
        self.detail.setWordWrap(True)
        state.addWidget(self.device)
        state.addWidget(self.detail)
        line.addLayout(state)
        self.refresh_button = QPushButton("Refresh")
        self.refresh_button.clicked.connect(self.refresh)
        line.addWidget(self.refresh_button)
        return line

    def _preset_panel(self):
        panel, box = card()
        panel.setFixedWidth(280)
        box.addWidget(label("Preset", "section"))

        box.addWidget(label("Color"))
        color_row = QHBoxLayout()
        self.swatch = QPushButton()
        self.swatch.setFixedSize(40, 36)
        self.swatch.setAccessibleName("Open the color picker")
        self.swatch.clicked.connect(self._pick_color)
        color_row.addWidget(self.swatch)
        self.hex = QLineEdit()
        self.hex.setAccessibleName("Hex RGB color")
        self.hex.setMaxLength(7)
        self.hex.editingFinished.connect(self._edit_color)
        color_row.addWidget(self.hex)
        box.addLayout(color_row)

        levels = QHBoxLayout()
        levels.addWidget(label("Brightness"))
        levels.addStretch()
        self.level = label("", "value")
        levels.addWidget(self.level)
        box.addLayout(levels)
        self.brightness = QSlider(Qt.Orientation.Horizontal)
        self.brightness.setRange(0, 100)
        self.brightness.setAccessibleName("Preview brightness")
        self.brightness.valueChanged.connect(self._edit_brightness)
        box.addWidget(self.brightness)

        self.preview_toggle = QPushButton()
        self.preview_toggle.setCheckable(True)
        self.preview_toggle.toggled.connect(self._edit_power)
        box.addWidget(self.preview_toggle)
        box.addStretch()

        files = QHBoxLayout()
        load = QPushButton("Load preset")
        save = QPushButton("Save preset")
        load.clicked.connect(self._load)
        save.clicked.connect(self._save)
        files.addWidget(load)
        files.addWidget(save)
        box.addLayout(files)
        return panel

    def _footer(self):
        line = QHBoxLayout()
        diagnostics = QPushButton("Diagnostics")
        diagnostics.setCheckable(True)
        diagnostics.toggled.connect(lambda checked: self.log.setVisible(checked))
        line.addWidget(diagnostics)
        line.addStretch()
        self.lighting_note = label("Connect the keyboard to apply lighting.", "muted")
        self.lighting_note.setWordWrap(True)
        line.addWidget(self.lighting_note)
        self.apply_button = QPushButton("Apply to keyboard")
        self.apply_button.setEnabled(False)
        self.apply_button.clicked.connect(self._toggle_lighting)
        line.addWidget(self.apply_button)
        return line

    def _render_profile(self):
        profile = self.profile
        self.hex.setText(profile.color)
        self.swatch.setStyleSheet(f"background-color: {profile.color}; border: 1px solid #d5caff;")
        self.level.setText(f"{profile.brightness}%")
        for control, setter, value in (
            (self.brightness, self.brightness.setValue, profile.brightness),
            (self.preview_toggle, self.preview_toggle.setChecked, profile.enabled),
        ):
            blocked = control.blockSignals(True)
            setter(value)
            control.blockSignals(blocked)
        self.preview_toggle.setText("Preview lighting on" if profile.enabled else "Preview lighting off")
        self.preview.profile = profile
        self.preview.update()
        if self.lighting is not None:
            self.lighting.profile = profile

    def _toggle_lighting(self):
        if self.lighting is not None:
            self._release_lighting()
        elif self.detection is not None and self.detection.live_path:
            self.lighting = Lighting(self.profile)
            self.lighting.signals.ready.connect(self._lighting_ready)
            self.lighting.signals.done.connect(self._lighting_done)
            self.apply_button.setEnabled(False)
            self.lighting_note.setText("Connecting to the lighting interface…")
            QThreadPool.globalInstance().start(self.lighting)

    def _release_lighting(self):
        if self.lighting is not None:
            self.lighting.stop.set()
            self.apply_button.setEnabled(False)

    @Slot()
    def _lighting_ready(self):
        if self.lighting is not None and not self.lighting.stop.is_set():
            self.lighting_note.setText("Live lighting active.")
            self.apply_button.setText("Release keyboard")
            self.apply_button.setEnabled(True)
            self._log("Started the K668 live lighting stream.")

    @Slot(str)
    def _lighting_done(self, error):
        self.lighting = None
        self._update_lighting_button()
        if error:
            self.lighting_note.setText("Lighting stopped. See Diagnostics.")
            self._log(f"Lighting stopped. {error}")
        else:
            self._log("Released the K668 lighting interface.")

    def _update_lighting_button(self):
        enabled = self.detection is not None and self.detection.live_path is not None
        self.apply_button.setEnabled(enabled)
        self.apply_button.setText("Apply to keyboard")
        self.lighting_note.setText("Close Redragon before applying lighting." if enabled else
                                   "Connect the keyboard to apply lighting.")

    def _edit_color(self):
        try:
            color = normalize_color(self.hex.text())
        except ValueError as error:
            self._render_profile()
            self._log(str(error))
            self.statusBar().showMessage(str(error), 4000)
            return
        self.profile = replace(self.profile, color=color)
        self._render_profile()

    def _pick_color(self):
        picked = QColorDialog.getColor(QColor(self.profile.color), self, "Choose preview color")
        if picked.isValid():
            self.profile = replace(self.profile, color=picked.name())
            self._render_profile()

    def _edit_brightness(self, value):
        self.profile = replace(self.profile, brightness=value)
        self._render_profile()

    def _edit_power(self, enabled):
        self.profile = replace(self.profile, enabled=enabled)
        self._render_profile()

    def _load(self):
        path, _ = QFileDialog.getOpenFileName(self, "Load preset", "", "Prism RGB preset (*.json)")
        if path:
            try:
                self.profile = load_profile(path)
                self._render_profile()
                self._log("Preset loaded.")
                self.statusBar().showMessage("Preset loaded.", 3000)
            except (ValueError, OSError, RecursionError) as error:
                QMessageBox.warning(self, "Could not load preset", str(error))

    def _save(self):
        path, _ = QFileDialog.getSaveFileName(self, "Save preset", "", "Prism RGB preset (*.json)")
        if path:
            try:
                save_profile(path, self.profile)
                self._log("Preset saved.")
                self.statusBar().showMessage("Preset saved.", 3000)
            except OSError as error:
                QMessageBox.warning(self, "Could not save preset", str(error))

    def refresh(self):
        if self.scan is None:
            self.refresh_button.setEnabled(False)
            self.scan = Scan()
            self.scan.signals.done.connect(self._show_detection)
            QThreadPool.globalInstance().start(self.scan)

    @Slot(object)
    def _show_detection(self, detection):
        self.scan = None
        self.refresh_button.setEnabled(True)
        if detection != self.detection:
            self.detection = detection
            self.device.setText(detection.title)
            self.detail.setText(detection.detail)
            dot = {"detected": "#77deb3", "absent": "#a6aec5"}.get(detection.state, "#ffcf86")
            self.indicator.setStyleSheet(f"color: {dot}")
            self._log(f"{detection.title}. {detection.detail}")
            self.detection_changed.emit(detection)
            if self.lighting is None:
                self._update_lighting_button()
            elif detection.live_path is None:
                self._release_lighting()

    def closeEvent(self, event):
        self.timer.stop()
        self._release_lighting()
        super().closeEvent(event)

    def _log(self, message):
        self.log.appendPlainText(f"{datetime.now():%H:%M:%S}  {message}")


def create_application():
    app = QApplication([])
    app.setApplicationName("Prism RGB")
    app.setStyle("Fusion")
    app.setStyleSheet(_STYLE)
    return app
