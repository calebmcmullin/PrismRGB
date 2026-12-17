"""Prism RGB desktop interface."""

from dataclasses import replace
from datetime import datetime
from pathlib import Path
from threading import Event
from time import monotonic

from PySide6.QtCore import QObject, QRectF, QRunnable, QStandardPaths, Qt, QThreadPool, QTimer, Signal, Slot
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QApplication, QColorDialog, QComboBox, QFileDialog, QFrame, QHBoxLayout, QLabel,
    QLineEdit, QMainWindow, QMessageBox, QPlainTextEdit, QPushButton, QSlider,
    QVBoxLayout, QWidget,
)

from prism_rgb.animation import Animation
from prism_rgb.device import Detection, detect_keyboard
from prism_rgb.layout import KEYS, LAYOUT_WIDTH, LAYOUT_HEIGHT
from prism_rgb.live_rgb import FRAME_INTERVAL_SECONDS
from prism_rgb.profiles import EFFECTS, Profile, load_profile, normalize_color, save_profile
from prism_rgb.stream import stream_lighting

_STYLE = """
QWidget { color: #edf0fa; font-family: 'Segoe UI'; font-size: 13px; }
QMainWindow, QWidget#surface { background: #10121b; }
QFrame#card { background: #181b27; border: 1px solid #2b3042; border-radius: 15px; }
QLabel#brand { font-size: 29px; font-weight: 700; }
QLabel#section { font-size: 18px; font-weight: 650; }
QLabel#device { font-size: 14px; font-weight: 650; }
QLabel#muted { color: #a6aec5; }
QLabel#value { color: #c4b5ff; font-weight: 650; }
QPushButton, QLineEdit, QComboBox {
    background: #232737; border: 1px solid #363d53; border-radius: 8px; padding: 8px 12px;
}
QPushButton:hover { background: #30354a; }
QPushButton:focus, QLineEdit:focus { border-color: #a991ff; }
QPushButton:checked { background: #392b63; border-color: #a991ff; }
QPushButton:disabled { color: #9097ac; background: #202331; border-color: #2d3141; }
QComboBox QAbstractItemView { background: #232737; selection-background-color: #392b63; }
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
    selection_changed = Signal()

    def __init__(self):
        super().__init__()
        self.animation = Animation(Profile())
        self.selected = set()
        self.start = monotonic()
        self.setMinimumHeight(260)
        self.setAccessibleName("K668 keyboard layout")
        self.timer = QTimer(self)
        self.timer.setInterval(round(FRAME_INTERVAL_SECONDS * 1000))
        self.timer.timeout.connect(self.update)

    def show_profile(self, profile):
        if profile != self.animation.profile:
            self.animation = Animation(profile)
        if self.animation.animated:
            if not self.timer.isActive():
                self.timer.start()
        else:
            self.timer.stop()
        self.update()

    def _geometry(self):
        scale = min((self.width() - 16) / LAYOUT_WIDTH, (self.height() - 16) / LAYOUT_HEIGHT)
        return ((self.width() - LAYOUT_WIDTH * scale) / 2,
                (self.height() - LAYOUT_HEIGHT * scale) / 2, scale)

    @staticmethod
    def _rect(key, x, y, scale):
        return QRectF(x + key.left * scale, y + key.top * scale,
                      (key.right - key.left) * scale, (key.bottom - key.top) * scale)

    def mousePressEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            return super().mousePressEvent(event)
        geometry = self._geometry()
        slot = next((key.slot for key in KEYS if self._rect(key, *geometry).contains(event.position())), None)
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            if slot is not None:
                self.selected.symmetric_difference_update((slot,))
        else:
            self.selected = {slot} if slot is not None else set()
        self.selection_changed.emit()
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        x, y, scale = self._geometry()
        painter.setPen(QPen(QColor("#32384d"), 1))
        painter.setBrush(QColor("#11131f"))
        painter.drawRoundedRect(QRectF(x, y, LAYOUT_WIDTH * scale, LAYOUT_HEIGHT * scale), 13, 13)
        font = QFont("Segoe UI")
        report = self.animation.frame(monotonic() - self.start)
        for key in KEYS:
            rect = self._rect(key, x, y, scale)
            offset = 4 + 3 * key.slot
            rgb = report[offset:offset + 3]
            fill = QColor(*(base + channel // 3 for base, channel in zip((36, 41, 59), rgb)))
            border = QColor("#e6d8ff") if key.slot in self.selected else QColor(
                *(base + channel // 2 for base, channel in zip((55, 61, 80), rgb)))
            painter.setPen(QPen(border, 2 if key.slot in self.selected else 1))
            painter.setBrush(fill)
            painter.drawRoundedRect(rect, 4, 4)
            font.setPixelSize(max(7, min(12, int(11 * scale), int(rect.width() / max(2, len(key.label)) * 1.85))))
            painter.setFont(font)
            painter.setPen(QColor("#e4e8f6"))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, key.label)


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
    status = Signal(str, str)
    done = Signal()


class Lighting(QRunnable):
    def __init__(self, profile, path):
        super().__init__()
        self.profile = profile
        self.path = path
        self.stop = Event()
        self.signals = LightingSignals()

    def run(self):
        try:
            stream_lighting(self.stop, lambda: self.path, lambda: self.profile, self.signals.status.emit)
        except Exception as failure:
            self.signals.status.emit("error", str(failure))
        finally:
            self.signals.done.emit()


class Window(QMainWindow):
    detection_changed = Signal(object)

    def __init__(self, settings_path=None):
        super().__init__()
        self.setWindowTitle("Prism RGB")
        self.resize(1060, 650)
        self.setMinimumSize(840, 570)
        if settings_path is None:
            settings_directory = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)
            settings_path = Path(settings_directory) / "last-profile.json"
        self.settings_path = Path(settings_path)
        self.settings_error = ""
        try:
            self.profile = load_profile(self.settings_path)
        except FileNotFoundError:
            self.profile = Profile()
        except (OSError, ValueError, RecursionError) as error:
            self.profile = Profile()
            self.settings_error = str(error)
        self.save_timer = QTimer(self)
        self.save_timer.setSingleShot(True)
        self.save_timer.setInterval(300)
        self.save_timer.timeout.connect(self._save_last_profile)
        self.scan = None
        self.detection = None
        self.lighting = None
        self.lighting_status = None
        self.closing = False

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
        preview_column.addWidget(label("K668WBO-RGB", "section"))
        preview_column.addWidget(label("Select a key. Ctrl-click to select multiple keys.", "muted"))
        self.preview = KeyboardPreview()
        preview_column.addWidget(self.preview, 1)
        key_actions = QHBoxLayout()
        self.selection_label = label("No keys selected", "muted")
        key_actions.addWidget(self.selection_label, 1)
        self.key_color = QPushButton("Set key color")
        self.key_color.clicked.connect(self._pick_key_color)
        key_actions.addWidget(self.key_color)
        self.clear_keys = QPushButton("Reset selected")
        self.clear_keys.clicked.connect(self._reset_key_colors)
        key_actions.addWidget(self.clear_keys)
        preview_column.addLayout(key_actions)
        self.preview.selection_changed.connect(self._show_selection)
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
        if self.settings_error:
            self._log(f"Could not restore the last preset. {self.settings_error}")

        self.timer = QTimer(self)
        self.timer.setInterval(2000)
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

        box.addWidget(label("Effect"))
        self.effect = QComboBox()
        self.effect.setAccessibleName("Lighting effect")
        for effect, title in EFFECTS:
            self.effect.addItem(title, effect)
        self.effect.currentIndexChanged.connect(self._edit_effect)
        box.addWidget(self.effect)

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

        speed_row = QHBoxLayout()
        speed_row.addWidget(label("Animation speed"))
        speed_row.addStretch()
        self.speed_level = label("", "value")
        speed_row.addWidget(self.speed_level)
        box.addLayout(speed_row)
        self.speed = QSlider(Qt.Orientation.Horizontal)
        self.speed.setRange(1, 100)
        self.speed.setAccessibleName("Animation speed")
        self.speed.valueChanged.connect(self._edit_speed)
        box.addWidget(self.speed)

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
        self.speed_level.setText(f"{profile.speed}%")
        self.speed.setEnabled(profile.effect != "static")
        for control, setter, value in (
            (self.brightness, self.brightness.setValue, profile.brightness),
            (self.effect, self.effect.setCurrentIndex, self.effect.findData(profile.effect)),
            (self.speed, self.speed.setValue, profile.speed),
            (self.preview_toggle, self.preview_toggle.setChecked, profile.enabled),
        ):
            blocked = control.blockSignals(True)
            setter(value)
            control.blockSignals(blocked)
        self.preview_toggle.setText("Lighting on" if profile.enabled else "Lighting off")
        self.preview.show_profile(profile)
        self._show_selection()
        if self.lighting is not None:
            self.lighting.profile = profile

    def _set_profile(self, profile):
        if profile != self.profile:
            self.profile = profile
            self.save_timer.start()
        self._render_profile()

    def _save_last_profile(self):
        try:
            self.settings_path.parent.mkdir(parents=True, exist_ok=True)
            save_profile(self.settings_path, self.profile)
        except OSError as error:
            self._log(f"Could not save the last preset. {error}")

    def _show_selection(self):
        selected = self.preview.selected
        self.selection_label.setText(f"{len(selected)} selected" if selected else "No keys selected")
        self.key_color.setEnabled(bool(selected))
        self.clear_keys.setEnabled(any(slot in selected for slot, _ in self.profile.key_colors))

    def _pick_key_color(self):
        colors = dict(self.profile.key_colors)
        slot = min(self.preview.selected)
        picked = QColorDialog.getColor(QColor(colors.get(slot, self.profile.color)), self, "Set key color")
        if picked.isValid():
            colors.update((slot, picked.name()) for slot in self.preview.selected)
            self._set_profile(replace(self.profile, key_colors=tuple(colors.items())))

    def _reset_key_colors(self):
        remaining = tuple((slot, color) for slot, color in self.profile.key_colors
                          if slot not in self.preview.selected)
        self._set_profile(replace(self.profile, key_colors=remaining))

    def _toggle_lighting(self):
        if self.lighting is not None:
            self._release_lighting()
        elif self.detection is not None and self.detection.live_path:
            self.lighting = Lighting(self.profile, self.detection.live_path)
            self.lighting_status = None
            self.lighting.signals.status.connect(self._lighting_status_changed)
            self.lighting.signals.done.connect(self._lighting_done)
            self.apply_button.setText("Release keyboard")
            self.lighting_note.setText("Connecting to the lighting interface…")
            QThreadPool.globalInstance().start(self.lighting)

    def _release_lighting(self):
        if self.lighting is not None:
            self.lighting.stop.set()
            self.apply_button.setEnabled(False)

    @Slot(str, str)
    def _lighting_status_changed(self, state, detail):
        if self.lighting is None or self.lighting.stop.is_set() or (state, detail) == self.lighting_status:
            return
        self.lighting_status = (state, detail)
        if state == "active":
            self.lighting_note.setText("Live lighting active.")
            self._log("K668 live lighting connected.")
        elif state == "waiting":
            self.lighting_note.setText("Waiting for the keyboard to reconnect…")
            self._log(f"Waiting for the keyboard. {detail}".rstrip())
        else:
            self.lighting_note.setText("Lighting stopped. See Diagnostics.")
            self._log(f"Lighting stopped. {detail}")

    @Slot()
    def _lighting_done(self):
        self.lighting = None
        if self.closing:
            if self.scan is None:
                QTimer.singleShot(0, self.close)
            return
        self._update_lighting_button()
        if self.lighting_status and self.lighting_status[0] == "error":
            self.lighting_note.setText("Lighting stopped. See Diagnostics.")
        else:
            self._log("Released the K668 lighting interface.")

    def _update_lighting_button(self):
        enabled = not self.closing and self.detection is not None and self.detection.live_path is not None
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
        self._set_profile(replace(self.profile, color=color))

    def _pick_color(self):
        picked = QColorDialog.getColor(QColor(self.profile.color), self, "Choose preview color")
        if picked.isValid():
            self._set_profile(replace(self.profile, color=picked.name()))

    def _edit_brightness(self, value):
        self._set_profile(replace(self.profile, brightness=value))

    def _edit_effect(self, index):
        self._set_profile(replace(self.profile, effect=self.effect.itemData(index)))

    def _edit_speed(self, speed):
        self._set_profile(replace(self.profile, speed=speed))

    def _edit_power(self, enabled):
        self._set_profile(replace(self.profile, enabled=enabled))

    def _load(self):
        path, _ = QFileDialog.getOpenFileName(self, "Load preset", "", "Prism RGB preset (*.json)")
        if path:
            try:
                self._set_profile(load_profile(path))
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
        if self.scan is None and not self.closing:
            self.refresh_button.setEnabled(False)
            self.scan = Scan()
            self.scan.signals.done.connect(self._show_detection)
            QThreadPool.globalInstance().start(self.scan)

    @Slot(object)
    def _show_detection(self, detection):
        self.scan = None
        if self.closing:
            if self.lighting is None:
                QTimer.singleShot(0, self.close)
            return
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
            else:
                self.lighting.path = detection.live_path

    def closeEvent(self, event):
        self.closing = True
        self.timer.stop()
        self._release_lighting()
        if self.save_timer.isActive():
            self.save_timer.stop()
            self._save_last_profile()
        if self.lighting is not None or self.scan is not None:
            event.ignore()
            return
        super().closeEvent(event)

    def _log(self, message):
        self.log.appendPlainText(f"{datetime.now():%H:%M:%S}  {message}")


def create_application():
    app = QApplication([])
    app.setApplicationName("Prism RGB")
    app.setStyle("Fusion")
    app.setStyleSheet(_STYLE)
    return app
