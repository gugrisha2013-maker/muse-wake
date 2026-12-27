"""Muse Wake для Windows v2 — голосовой «Джарвис».

Wake-слово «Мус» (или старая фраза «Эй, Мус, приём»), команда одной связкой:
«Мус, открой ютюб», «Мус, шортсы», «Мус, скриншот». Распознавание полностью
офлайн (Vosk), микрофон в shared-режиме WASAPI — параллельно Discord и
звонкам. Оверлей поверх окон показывает, что услышано и что выполняется.
Аудио никуда не отправляется.
"""
import json
import os
import queue
import subprocess
import sys
import threading
import time
import urllib.request
import zipfile
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from actions import (ScreenRecorder, find_ffmpeg, launch, media_key,
                     open_game_bar, open_muse, open_url, recording_path,
                     screenshot_path, speak, system_action)
from phrase import (EXAMPLES, MODEL_NAME, MODEL_URL, merge_commands,
                    parse_utterance, unified_grammar)

APP_NAME = "MuseWake"
VERSION = "2.0"
IS_WINDOWS = sys.platform.startswith("win")
ACCENT = "#38bdf8"
ACCENT2 = "#a78bfa"


def appdata_dir():
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    path = os.path.join(base, APP_NAME)
    os.makedirs(path, exist_ok=True)
    return path


def localappdata_dir():
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    path = os.path.join(base, APP_NAME)
    os.makedirs(path, exist_ok=True)
    return path


DEFAULT_CONFIG = {
    "config_version": 2,
    "enabled": True,
    "mic_device": None,
    "sensitivity": 1.0,
    "wake_mode": "mus",            # mus = «Мус» + старая фраза; phrase = только «Эй, Мус, приём»
    "sound": True,
    "voice_answers": True,         # голосовые ответы SAPI (время, дата)
    "action_type": "app_or_url",
    "action_value": "https://muse.ai",
    "autostart": False,
    "first_run_done": False,
    "hotkey": "ctrl+alt+m",
    "cooldown_sec": 2,
    "command_window_sec": 6,
    "confirm_window_sec": 10,
    "quiet_hours": None,
    "open_muse_on_unknown": True,  # непонятная команда в окне -> Muse
    "open_muse_on_timeout": False, # молчание после «Мус» -> просто спрятать оверлей
    "ffmpeg_path": "",
    "opencode_path": "",
    "openlauncher_path": "",
    "record_fps": 30,
    "exe_cache": {},
    "custom_commands": {},
}

_OLD_V1_COMMAND_IDS = {"ютюб", "дискорд", "стим", "роблокс", "опенкод",
                       "телеграм", "браузер", "пауза", "громче", "тише"}


class Config:
    def __init__(self):
        self.path = os.path.join(appdata_dir(), "config.json")
        self.data = dict(DEFAULT_CONFIG)
        if os.path.exists(self.path):
            try:
                with open(self.path, encoding="utf-8") as f:
                    loaded = json.load(f)
                self._migrate(loaded)
                self.data.update(loaded)
            except Exception:
                pass
        self.save()

    def _migrate(self, loaded):
        """v1 -> v2: свои команды сохранить, дефолтные заменить новым реестром."""
        old_commands = loaded.pop("commands", None)
        if isinstance(old_commands, dict):
            custom = loaded.setdefault("custom_commands", {})
            for cid, cmd in old_commands.items():
                if cid not in _OLD_V1_COMMAND_IDS and isinstance(cmd, dict):
                    custom.setdefault(cid, cmd)
        loaded["config_version"] = 2

    def get(self, key):
        return self.data.get(key, DEFAULT_CONFIG.get(key))

    def set(self, key, value):
        self.data[key] = value
        self.save()

    def save(self):
        try:
            with open(self.path, "w", encoding="utf-8") as f:
                json.dump(self.data, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    @property
    def commands(self):
        return merge_commands(self.get("custom_commands"))


def log_event(text):
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    try:
        with open(os.path.join(appdata_dir(), "events.log"), "a",
                  encoding="utf-8") as f:
            f.write(f"[{stamp}] {text}\n")
    except Exception:
        pass


def read_log_tail(lines=200):
    path = os.path.join(appdata_dir(), "events.log")
    try:
        with open(path, encoding="utf-8") as f:
            return "".join(f.readlines()[-lines:])
    except Exception:
        return "(журнал пуст)"


def ensure_model(status_cb=lambda s: None):
    model_dir = os.path.join(localappdata_dir(), MODEL_NAME)
    if os.path.isdir(os.path.join(model_dir, "am")):
        return model_dir
    zip_path = os.path.join(localappdata_dir(), MODEL_NAME + ".zip")
    status_cb("Скачиваю модель распознавания (~45 МБ)…")
    urllib.request.urlretrieve(MODEL_URL, zip_path)
    status_cb("Распаковываю модель…")
    with zipfile.ZipFile(zip_path) as z:
        z.extractall(localappdata_dir())
    os.remove(zip_path)
    return model_dir


def beep(enabled, kind="wake"):
    if not enabled:
        return

    def _play():
        try:
            import winsound
            if kind == "wake":
                winsound.Beep(880, 90)
                winsound.Beep(1320, 90)
            elif kind == "ok":
                winsound.Beep(1320, 90)
                winsound.Beep(1760, 110)
            else:
                winsound.Beep(520, 160)
        except Exception:
            pass
    threading.Thread(target=_play, daemon=True).start()


def in_quiet_hours(cfg):
    q = cfg.get("quiet_hours")
    if not q:
        return False
    try:
        now = datetime.now().strftime("%H:%M")
        start, end = q["from"], q["to"]
        if start <= end:
            return start <= now < end
        return now >= start or now < end
    except Exception:
        return False


def set_autostart(enabled):
    if not IS_WINDOWS:
        return
    import winreg
    key = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                         r"Software\Microsoft\Windows\CurrentVersion\Run",
                         0, winreg.KEY_SET_VALUE)
    if enabled:
        exe = sys.executable
        cmd = f'"{exe}"' if getattr(sys, "frozen", False) else \
            f'"{exe}" "{os.path.abspath(__file__)}"'
        winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, cmd)
    else:
        try:
            winreg.DeleteValue(key, APP_NAME)
        except FileNotFoundError:
            pass
    winreg.CloseKey(key)


def list_mics():
    try:
        import sounddevice as sd
        names = []
        for dev in sd.query_devices():
            if dev["max_input_channels"] > 0 and dev["name"] not in names:
                names.append(dev["name"])
        return names
    except Exception:
        return []


# ---------------------------------------------------------------------------
# Слушатель: один распознаватель, единая грамматика, мгновенные события.
# ---------------------------------------------------------------------------

try:
    from PySide6.QtCore import QObject, Signal
except Exception:  # тесты логики без Qt
    QObject = object

    def Signal(*a, **k):
        return None


class Listener(QObject):
    status = Signal(str)
    event = Signal(str, str, str)   # kind, command_id, heard_text
    unknown_final = Signal(str)
    level_changed = Signal(float)

    _model = None

    def __init__(self, cfg):
        super().__init__()
        self.cfg = cfg
        self.stop_flag = threading.Event()
        self.reset_flag = threading.Event()
        self.thread = None
        self.level = 0.0
        self._last_emit = {}        # (kind, cid) -> время, антидубль partial
        self.suppress_until = 0.0   # после выполнения команды не слушать эхо

    def start(self):
        if self.thread and self.thread.is_alive():
            return
        self.stop_flag.clear()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def stop(self):
        self.stop_flag.set()

    def restart(self):
        self.stop()
        if self.thread:
            self.thread.join(timeout=2)
        self.start()

    def request_reset(self):
        self.reset_flag.set()

    def suppress(self, seconds=1.2):
        self.suppress_until = time.time() + seconds

    @staticmethod
    def _rms(data):
        import array
        samples = array.array("h")
        samples.frombytes(data[: len(data) // 2 * 2])
        if not samples:
            return 0.0
        return (sum(s * s for s in samples) / len(samples)) ** 0.5 / 32768.0

    def _emit(self, kind, cid, heard):
        now = time.time()
        key = (kind, cid)
        if now - self._last_emit.get(key, 0) < 1.5:
            return
        self._last_emit[key] = now
        self.event.emit(kind, cid or "", heard)

    def _run(self):
        try:
            import sounddevice as sd
            from vosk import KaldiRecognizer, Model, SetLogLevel
        except Exception as exc:
            self.status.emit(f"Нет зависимостей: {exc}")
            return
        SetLogLevel(-1)
        try:
            model_path = ensure_model(lambda s: self.status.emit(s))
            if Listener._model is None:
                self.status.emit("Загружаю модель…")
                Listener._model = Model(model_path)
        except Exception as exc:
            self.status.emit(f"Ошибка модели: {exc}")
            return

        commands = self.cfg.commands
        wake_mode = self.cfg.get("wake_mode") or "mus"
        grammar = unified_grammar(commands, wake_mode)
        recognizer = KaldiRecognizer(
            Listener._model, 16000, json.dumps(grammar, ensure_ascii=False))
        log_event(f"Слушатель запущен, грамматика: {len(grammar)} фраз, "
                  f"wake_mode={wake_mode}")

        audio_q = queue.Queue()

        def callback(indata, frames, time_info, status):
            audio_q.put(bytes(indata))

        extra = None
        if IS_WINDOWS:
            # Shared WASAPI: микрофон не эксклюзивный, Discord/звонки живут.
            extra = sd.WasapiSettings(exclusive=False)
        try:
            stream = sd.RawInputStream(
                samplerate=16000, blocksize=2000,
                device=self.cfg.get("mic_device"),
                dtype="int16", channels=1, callback=callback,
                extra_settings=extra)
        except Exception as exc:
            self.status.emit(f"Микрофон недоступен: {exc}")
            log_event(f"Микрофон недоступен: {exc}")
            return

        self.status.emit("Слушаю: «Мус»")
        with stream:
            while not self.stop_flag.is_set():
                try:
                    data = audio_q.get(timeout=0.5)
                except queue.Empty:
                    continue
                self.level = self._rms(data)
                self.level_changed.emit(self.level)
                if self.reset_flag.is_set():
                    recognizer.Reset()
                    self.reset_flag.clear()
                    while not audio_q.empty():
                        try:
                            audio_q.get_nowait()
                        except queue.Empty:
                            break
                    continue
                if not self.cfg.get("enabled") or in_quiet_hours(self.cfg):
                    continue
                if time.time() < self.suppress_until:
                    continue
                if self.level * float(self.cfg.get("sensitivity") or 1.0) < 0.004:
                    continue
                if recognizer.AcceptWaveform(data):
                    text = json.loads(recognizer.Result()).get("text", "")
                    if text:
                        kind, cid = parse_utterance(text, commands, wake_mode)
                        if kind == "none":
                            self.unknown_final.emit(text)
                        else:
                            self._emit(kind, cid, text)
                else:
                    partial = json.loads(
                        recognizer.PartialResult()).get("partial", "")
                    if partial:
                        kind, cid = parse_utterance(
                            partial, commands, wake_mode)
                        # Мгновенный отклик: wake и связку выполняем по
                        # partial, не дожидаясь конца фразы.
                        if kind in ("wake_only", "wake_command",
                                    "command_only", "confirm_yes",
                                    "confirm_no"):
                            self._emit(kind, cid, partial)


# ---------------------------------------------------------------------------
# Оверлей «Джарвис»
# ---------------------------------------------------------------------------

def build_gui(cfg):
    from PySide6.QtCore import Qt, QTimer, Slot
    from PySide6.QtGui import (QColor, QFont, QGuiApplication, QIcon,
                               QPainter, QPen, QPixmap)
    from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox,
                                   QDialog, QFormLayout, QHBoxLayout, QLabel,
                                   QLineEdit, QMenu, QMessageBox, QPushButton,
                                   QSlider, QSystemTrayIcon, QTableWidget,
                                   QTableWidgetItem, QTabWidget, QTextEdit,
                                   QVBoxLayout, QWidget)

    class Overlay(QWidget):
        """Тёмная карточка поверх окон: пульс, волна микрофона, текст."""

        def __init__(self):
            super().__init__()
            self.setWindowFlags(
                Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
                | Qt.Tool | Qt.WindowDoesNotAcceptFocus)
            self.setAttribute(Qt.WA_TranslucentBackground)
            self.setAttribute(Qt.WA_ShowWithoutActivating)
            self.resize(560, 190)
            self.level = 0.0
            self._level_smooth = 0.0
            self._phase = 0.0
            self.listening = False

            layout = QVBoxLayout(self)
            layout.setContentsMargins(96, 18, 24, 18)
            self.title = QLabel("Мус")
            self.title.setFont(QFont("Segoe UI", 15, QFont.Bold))
            self.title.setStyleSheet(f"color: {ACCENT}; background: transparent;")
            self.status = QLabel("Слушаю…")
            self.status.setFont(QFont("Segoe UI", 12))
            self.status.setStyleSheet("color: #e5e7eb; background: transparent;")
            self.status.setWordWrap(True)
            self.heard = QLabel("")
            heard_font = QFont("Segoe UI", 10)
            heard_font.setItalic(True)
            self.heard.setFont(heard_font)
            self.heard.setStyleSheet("color: #9ca3af; background: transparent;")
            self.thumb = QLabel()
            self.thumb.hide()
            layout.addWidget(self.title)
            layout.addWidget(self.status)
            layout.addWidget(self.heard)
            layout.addWidget(self.thumb)

            btn_row = QHBoxLayout()
            self.btn_yes = QPushButton("Да")
            self.btn_no = QPushButton("Нет")
            for btn, color in ((self.btn_yes, ACCENT), (self.btn_no, "#f87171")):
                btn.setStyleSheet(
                    f"QPushButton {{ background: {color}; color: #0b1220; "
                    "border: none; border-radius: 8px; padding: 6px 22px; "
                    "font-weight: bold; }")
                btn.hide()
                btn_row.addWidget(btn)
            btn_row.addStretch()
            layout.addLayout(btn_row)

            self._anim = QTimer(self)
            self._anim.timeout.connect(self._tick)
            self._hide_timer = QTimer(self)
            self._hide_timer.setSingleShot(True)
            self._hide_timer.timeout.connect(self.hide_overlay)

        def _tick(self):
            self._phase += 0.12
            self._level_smooth += (self.level - self._level_smooth) * 0.35
            self.update()

        def paintEvent(self, _event):
            painter = QPainter(self)
            painter.setRenderHint(QPainter.Antialiasing)
            rect = self.rect().adjusted(1, 1, -1, -1)
            painter.setBrush(QColor(11, 18, 32, 235))
            painter.setPen(QPen(QColor(56, 189, 248, 160), 1.5))
            painter.drawRoundedRect(rect, 22, 22)
            # Пульсирующий орб слева.
            cx, cy = 52, self.height() // 2
            pulse = 1.0 + 0.10 * abs(__import__("math").sin(self._phase))
            loud = min(1.0, self._level_smooth * 14) if self.listening else 0.0
            radius = (24 + 14 * loud) * pulse
            for ring, alpha in ((1.7, 40), (1.35, 80), (1.0, 220)):
                painter.setBrush(QColor(56, 189, 248, alpha))
                painter.setPen(Qt.NoPen)
                r = radius * ring
                painter.drawEllipse(int(cx - r), int(cy - r),
                                    int(2 * r), int(2 * r))
            painter.setBrush(QColor(167, 139, 250, 255))
            painter.drawEllipse(cx - 9, cy - 9, 18, 18)
            # Волна уровня микрофона под орбом.
            if self.listening:
                painter.setPen(QPen(QColor(56, 189, 248), 3))
                import math
                for i in range(9):
                    x = cx - 32 + i * 8
                    h = 4 + 26 * loud * abs(math.sin(self._phase * 1.7 + i))
                    painter.drawLine(x, int(cy + 44 - h / 2),
                                     x, int(cy + 44 + h / 2))

        def show_overlay(self, title, status, heard="", timeout_ms=4000,
                         listening=False, confirm=False, thumbnail=None):
            self.title.setText(title)
            self.status.setText(status)
            self.heard.setText(heard)
            self.listening = listening
            self.btn_yes.setVisible(confirm)
            self.btn_no.setVisible(confirm)
            if thumbnail is not None:
                self.thumb.setPixmap(thumbnail)
                self.thumb.show()
                self.resize(560, 330)
            else:
                self.thumb.hide()
                self.resize(560, 190)
            screen = QGuiApplication.primaryScreen().availableGeometry()
            self.move(screen.center().x() - self.width() // 2,
                      screen.bottom() - self.height() - 28)
            self.show()
            self.raise_()
            self._anim.start(50)
            if timeout_ms:
                self._hide_timer.start(timeout_ms)
            else:
                self._hide_timer.stop()

        @Slot()
        def hide_overlay(self):
            self._anim.stop()
            self.hide()

        def mousePressEvent(self, _event):
            self.hide_overlay()

    class SettingsDialog(QDialog):
        def __init__(self, controller):
            super().__init__()
            self.controller = controller
            self.cfg = controller.cfg
            self.setWindowTitle(f"Muse Wake {VERSION} — настройки")
            self.resize(640, 560)
            self.setStyleSheet(
                "QDialog, QWidget { background: #0b1220; color: #e5e7eb; }"
                "QLabel, QCheckBox { color: #e5e7eb; background: transparent; }"
                "QLineEdit, QComboBox, QTextEdit { background: #111827; "
                "color: #e5e7eb; border: 1px solid #1f2937; "
                "border-radius: 6px; padding: 4px; }"
                "QPushButton { background: #1f2937; color: #e5e7eb; "
                "border: 1px solid #374151; border-radius: 8px; "
                "padding: 6px 14px; }"
                "QPushButton:hover { background: #164e63; }"
                "QTabWidget::pane { border: 1px solid #1f2937; }"
                "QTabBar::tab { background: #111827; color: #9ca3af; "
                "padding: 6px 16px; }"
                "QTabBar::tab:selected { background: #164e63; color: #e5e7eb; }"
                "QTableWidget { background: #111827; color: #e5e7eb; "
                "gridline-color: #1f2937; }"
                "QHeaderView::section { background: #1f2937; "
                "color: #e5e7eb; }")
            tabs = QTabWidget()
            tabs.addTab(self._settings_tab(), "Настройки")
            tabs.addTab(self._commands_tab(), "Команды")
            tabs.addTab(self._journal_tab(), "Журнал")
            layout = QVBoxLayout(self)
            layout.addWidget(tabs)

        def _settings_tab(self):
            cfg = self.cfg
            page = QWidget()
            form = QFormLayout(page)
            self.mic_combo = QComboBox()
            self.mic_combo.addItem("(по умолчанию)", None)
            for name in list_mics():
                self.mic_combo.addItem(name, name)
            idx = self.mic_combo.findData(cfg.get("mic_device"))
            self.mic_combo.setCurrentIndex(max(0, idx))
            form.addRow("Микрофон:", self.mic_combo)
            self.mic_level = QLabel("Уровень: — (скажи что-нибудь)")
            form.addRow("", self.mic_level)
            self.wake_combo = QComboBox()
            self.wake_combo.addItem("«Мус» + «Эй, Мус, приём»", "mus")
            self.wake_combo.addItem("Только «Эй, Мус, приём» (меньше ложных)",
                                    "phrase")
            self.wake_combo.setCurrentIndex(
                max(0, self.wake_combo.findData(cfg.get("wake_mode"))))
            form.addRow("Wake-слово:", self.wake_combo)
            self.sens = QSlider(Qt.Horizontal)
            self.sens.setRange(5, 20)
            self.sens.setValue(int(float(cfg.get("sensitivity") or 1.0) * 10))
            form.addRow("Чувствительность:", self.sens)
            self.sound = QCheckBox("Звук подтверждения")
            self.sound.setChecked(bool(cfg.get("sound")))
            form.addRow("", self.sound)
            self.voice = QCheckBox("Голосовые ответы (время, дата)")
            self.voice.setChecked(bool(cfg.get("voice_answers")))
            form.addRow("", self.voice)
            self.autostart = QCheckBox("Автозапуск с Windows")
            self.autostart.setChecked(bool(cfg.get("autostart")))
            form.addRow("", self.autostart)
            self.hotkey = QLineEdit(cfg.get("hotkey") or "ctrl+alt+m")
            form.addRow("Горячая клавиша:", self.hotkey)
            q = cfg.get("quiet_hours") or {}
            self.quiet = QLineEdit(
                f"{q.get('from','')}-{q.get('to','')}" if q else "")
            self.quiet.setPlaceholderText("23:00-07:00, пусто = нет")
            form.addRow("Тихие часы:", self.quiet)
            self.opencode_path = QLineEdit(cfg.get("opencode_path") or "")
            self.opencode_path.setPlaceholderText(
                "Путь к OpenCode.exe, пусто = искать сам")
            form.addRow("OpenCode:", self.opencode_path)
            self.openlauncher_path = QLineEdit(
                cfg.get("openlauncher_path") or "")
            self.openlauncher_path.setPlaceholderText(
                "Путь к OpenLauncher.exe, пусто = искать сам")
            form.addRow("OpenLauncher:", self.openlauncher_path)
            ffmpeg = find_ffmpeg(cfg.get, deep=False)
            self.ffmpeg_path = QLineEdit(cfg.get("ffmpeg_path") or "")
            self.ffmpeg_path.setPlaceholderText(
                f"ffmpeg: {ffmpeg or 'не найден — запись экрана через Win+G'}")
            form.addRow("ffmpeg:", self.ffmpeg_path)
            save_btn = QPushButton("Сохранить и перезапустить слушатель")
            save_btn.clicked.connect(self._save)
            form.addRow("", save_btn)
            folder_btn = QPushButton("Открыть папку конфига и журнала")
            folder_btn.clicked.connect(
                lambda: open_url(appdata_dir()) if IS_WINDOWS else None)
            form.addRow("", folder_btn)
            return page

        def _commands_tab(self):
            page = QWidget()
            layout = QVBoxLayout(page)
            layout.addWidget(QLabel(
                "Говори одной связкой: «Мус, открой ютюб». Или «Мус», "
                "а следом команду в окне ~6 секунд."))
            table = QTableWidget()
            commands = self.cfg.commands
            table.setRowCount(len(commands))
            table.setColumnCount(2)
            table.setHorizontalHeaderLabels(["Скажи", "Что сделает"])
            for row, (cid, cmd) in enumerate(commands.items()):
                table.setItem(row, 0, QTableWidgetItem(
                    EXAMPLES.get(cid, f"Мус, {cmd.get('say', [''])[0]}")))
                table.setItem(row, 1, QTableWidgetItem(cmd.get("title", cid)))
            table.resizeColumnsToContents()
            table.setEditTriggers(QTableWidget.NoEditTriggers)
            layout.addWidget(table)
            return page

        def _journal_tab(self):
            page = QWidget()
            layout = QVBoxLayout(page)
            self.journal = QTextEdit()
            self.journal.setReadOnly(True)
            self.journal.setPlainText(read_log_tail())
            layout.addWidget(self.journal)
            refresh = QPushButton("Обновить")
            refresh.clicked.connect(
                lambda: self.journal.setPlainText(read_log_tail()))
            layout.addWidget(refresh)
            return page

        def _save(self):
            cfg = self.cfg
            cfg.set("mic_device", self.mic_combo.currentData())
            cfg.set("wake_mode", self.wake_combo.currentData())
            cfg.set("sensitivity", self.sens.value() / 10.0)
            cfg.set("sound", self.sound.isChecked())
            cfg.set("voice_answers", self.voice.isChecked())
            cfg.set("hotkey", self.hotkey.text().strip() or "ctrl+alt+m")
            cfg.set("opencode_path", self.opencode_path.text().strip())
            cfg.set("openlauncher_path",
                    self.openlauncher_path.text().strip())
            cfg.set("ffmpeg_path", self.ffmpeg_path.text().strip())
            quiet = self.quiet.text().strip()
            if len(quiet) == 11 and quiet[5] == "-":
                start, end = quiet.split("-")
                cfg.set("quiet_hours", {"from": start, "to": end})
            else:
                cfg.set("quiet_hours", None)
            auto = self.autostart.isChecked()
            cfg.set("autostart", auto)
            set_autostart(auto)
            self.controller.listener.restart()
            self.controller.toast("Настройки сохранены", "Слушаю: «Мус»")
            self.accept()

    class Controller:
        """Состояния: idle -> armed (окно команд) / confirm (подтверждение)."""

        def __init__(self, app):
            self.app = app
            self.cfg = cfg
            self.overlay = Overlay()
            self.recorder = ScreenRecorder(cfg.get)
            self.listener = Listener(cfg)
            self.state = "idle"
            self.pending_confirm = None  # (command_id, title)
            self._armed_timer = QTimer()
            self._armed_timer.setSingleShot(True)
            self._armed_timer.timeout.connect(self._armed_timeout)
            self._confirm_timer = QTimer()
            self._confirm_timer.setSingleShot(True)
            self._confirm_timer.timeout.connect(self._confirm_timeout)
            self.settings_dialog = None

            self.listener.event.connect(self._on_event)
            self.listener.unknown_final.connect(self._on_unknown)
            self.listener.status.connect(self._on_status)
            self.listener.level_changed.connect(self._on_level)
            self.overlay.btn_yes.clicked.connect(
                lambda: self._answer_confirm(True))
            self.overlay.btn_no.clicked.connect(
                lambda: self._answer_confirm(False))
            self._build_tray()
            self._register_hotkey()
            self.listener.start()
            if not cfg.get("first_run_done"):
                QTimer.singleShot(1200, self._first_run)

        # -- интерфейс --
        def toast(self, title, status, timeout_ms=4000, heard="",
                  listening=False, confirm=False, thumbnail=None):
            self.overlay.show_overlay(title, status, heard, timeout_ms,
                                      listening, confirm, thumbnail)

        def _build_tray(self):
            pixmap = QPixmap(64, 64)
            pixmap.fill(Qt.transparent)
            painter = QPainter(pixmap)
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setBrush(QColor(56, 189, 248))
            painter.setPen(Qt.NoPen)
            painter.drawEllipse(6, 6, 52, 52)
            painter.setBrush(QColor(167, 139, 250))
            painter.drawEllipse(24, 24, 16, 16)
            painter.end()
            self.tray = QSystemTrayIcon(QIcon(pixmap))
            self.tray.setToolTip("Muse Wake — скажи «Мус»")
            menu = QMenu()
            self.act_enabled = menu.addAction("Слушатель включён")
            self.act_enabled.setCheckable(True)
            self.act_enabled.setChecked(bool(self.cfg.get("enabled")))
            self.act_enabled.triggered.connect(
                lambda checked: self.cfg.set("enabled", checked))
            menu.addAction("Слушаю команду (как «Мус»)",
                           lambda: self._arm("вручную"))
            menu.addAction("Открыть Muse",
                           lambda: self._run_open_muse())
            menu.addAction("Команды и настройки…", self._open_settings)
            menu.addAction("Скриншот", self._screenshot)
            menu.addAction("Запись экрана старт/стоп", self._toggle_record)
            self.act_autostart = menu.addAction("Автозапуск с Windows")
            self.act_autostart.setCheckable(True)
            self.act_autostart.setChecked(bool(self.cfg.get("autostart")))
            self.act_autostart.triggered.connect(self._toggle_autostart)
            menu.addSeparator()
            menu.addAction("Выход", self._quit)
            self.tray.setContextMenu(menu)
            self.tray.activated.connect(
                lambda reason: self._open_settings()
                if reason == QSystemTrayIcon.DoubleClick else None)
            self.tray.show()

        def _toggle_autostart(self, checked):
            self.cfg.set("autostart", checked)
            set_autostart(checked)

        def _quit(self):
            self.listener.stop()
            self.app.quit()

        def _open_settings(self):
            if self.settings_dialog is None:
                self.settings_dialog = SettingsDialog(self)
            self.settings_dialog.journal.setPlainText(read_log_tail())
            self.settings_dialog.show()
            self.settings_dialog.raise_()
            self.settings_dialog.activateWindow()

        def _register_hotkey(self):
            try:
                import keyboard
                keyboard.add_hotkey(
                    self.cfg.get("hotkey") or "ctrl+alt+m",
                    lambda: self.listener.event.emit(
                        "wake_only", "", "горячая клавиша"))
            except Exception as exc:
                log_event(f"Горячая клавиша не зарегистрирована: {exc}")

        def _first_run(self):
            answer = QMessageBox.question(
                None, "Muse Wake",
                "Джарвис готов: скажи «Мус, открой ютюб» или просто «Мус» "
                "и команду следом.\n\nВключать Muse Wake автоматически "
                "при входе в Windows?")
            auto = answer == QMessageBox.Yes
            self.cfg.set("autostart", auto)
            set_autostart(auto)
            self.cfg.set("first_run_done", True)
            self.act_autostart.setChecked(auto)

        def _on_status(self, text):
            log_event(text)
            # Не перебивать оверлей окна команд/подтверждения.
            if self.state == "idle":
                self.toast("Мус", text, 3500)

        def _on_level(self, level):
            self.overlay.level = level
            if self.settings_dialog and self.settings_dialog.isVisible():
                bars = "█" * min(24, int(level * 240))
                self.settings_dialog.mic_level.setText(
                    f"Уровень: {bars or '—'}")

        # -- состояния и события --
        def _arm(self, heard):
            self.state = "armed"
            beep(bool(self.cfg.get("sound")), "wake")
            self.toast("Мус", "Слушаю команду…", timeout_ms=0,
                       heard=heard, listening=True)
            self._armed_timer.start(
                int(float(self.cfg.get("command_window_sec") or 6) * 1000))

        def _armed_timeout(self):
            if self.state != "armed":
                return
            self.state = "idle"
            if self.cfg.get("open_muse_on_timeout"):
                self._run_open_muse()
            else:
                self.overlay.hide_overlay()

        def _on_event(self, kind, cid, heard):
            log_event(f"Событие: {kind} {cid} «{heard}» (состояние {self.state})")
            if self.state == "confirm":
                if kind == "confirm_yes":
                    self._answer_confirm(True)
                elif kind == "confirm_no":
                    self._answer_confirm(False)
                return
            if kind == "wake_command" and cid:
                self._armed_timer.stop()
                self.state = "idle"
                self._execute(cid, heard)
            elif kind == "wake_only":
                if self.state != "armed":
                    self._arm(heard)
                else:  # повторный wake продлевает окно
                    self._armed_timer.start(
                        int(float(self.cfg.get("command_window_sec") or 6)
                            * 1000))
            elif kind == "command_only" and cid and self.state == "armed":
                self._armed_timer.stop()
                self.state = "idle"
                self._execute(cid, heard)
            # command_only в idle игнорируем: без «Мус» команд нет,
            # иначе телевизор будет открывать ютюб.

        def _on_unknown(self, text):
            if self.state != "armed":
                return
            self._armed_timer.stop()
            self.state = "idle"
            log_event(f"Непонятная команда «{text}»")
            if self.cfg.get("open_muse_on_unknown"):
                self.toast("Мус", "Не понял — открываю Muse, диктуй там",
                           heard=text)
                self._run_open_muse()
            else:
                beep(bool(self.cfg.get("sound")), "error")
                self.toast("Мус", "Не понял команду", heard=text)

        def _answer_confirm(self, yes):
            if self.state != "confirm" or not self.pending_confirm:
                return
            self._confirm_timer.stop()
            cid, title = self.pending_confirm
            self.pending_confirm = None
            self.state = "idle"
            self.listener.request_reset()
            self.listener.suppress()
            if not yes:
                beep(bool(self.cfg.get("sound")), "error")
                self.toast("Мус", "Отменено")
                log_event(f"Подтверждение отклонено: {cid}")
                return
            action = self.cfg.commands[cid]["action"]
            ok, message = system_action(action.get("value", ""))
            log_event(f"Подтверждено и выполнено: {cid} -> {message}")
            self.toast("Мус", message)

        def _confirm_timeout(self):
            if self.state != "confirm":
                return
            self.pending_confirm = None
            self.state = "idle"
            self.toast("Мус", "Не дождался подтверждения — отменено")

        # -- выполнение команд --
        def _execute(self, cid, heard):
            commands = self.cfg.commands
            cmd = commands.get(cid)
            if not cmd:
                return
            action = cmd.get("action", {})
            title = cmd.get("title", cid)
            self.listener.request_reset()
            self.listener.suppress()
            log_event(f"Команда: {cid} «{heard}»")
            atype = action.get("type")
            if atype == "confirm_system":
                self.listener.suppress_until = 0  # «да» могут сказать сразу
                self.state = "confirm"
                self.pending_confirm = (cid, title)
                beep(bool(self.cfg.get("sound")), "wake")
                self.toast("Мус", f"Точно: {title.lower()}? Скажи «да» "
                                  "или нажми кнопку",
                           timeout_ms=0, heard=heard, confirm=True)
                self._confirm_timer.start(
                    int(float(self.cfg.get("confirm_window_sec") or 10)
                        * 1000))
                return
            beep(bool(self.cfg.get("sound")), "ok")
            if atype == "launch":
                self.toast("Мус", f"Открываю: {title}", heard=heard)
                threading.Thread(target=self._launch_bg,
                                 args=(action, title), daemon=True).start()
            elif atype == "open_muse":
                self._run_open_muse(heard)
            elif atype == "media":
                repeat = 3 if action.get("value") in (
                    "volume_up", "volume_down") else 1
                media_key(action.get("value", ""), repeat=repeat)
                self.toast("Мус", title, heard=heard, timeout_ms=1800)
            elif atype == "shell":
                subprocess.Popen(action.get("value", ""), shell=True)
                self.toast("Мус", f"Открываю: {title}", heard=heard)
            elif atype == "url":
                open_url(action.get("value", ""))
                self.toast("Мус", f"Открываю: {title}", heard=heard)
            elif atype == "app_search":
                self.toast("Мус", f"Открываю: {title}", heard=heard)
                threading.Thread(
                    target=self._launch_bg,
                    args=({"exe": [action.get("value", "")]}, title),
                    daemon=True).start()
            elif atype == "search":
                open_url("https://www.google.com")
                self.toast("Мус", "Поиск открыт — введи запрос. Свободный "
                                  "текст голосом офлайн-модель не умеет",
                           heard=heard, timeout_ms=5000)
            elif atype == "help":
                self._open_settings()
                self.toast("Мус", "Вот все команды", heard=heard)
            elif atype == "system":
                self._system(action.get("value", ""), heard)
            else:
                self.toast("Мус", f"Не знаю, как выполнить: {title}",
                           heard=heard)

        def _launch_bg(self, action, title):
            cache = self.cfg.get("exe_cache") or {}
            ok, message = launch(action, self.cfg.get, cache)
            self.cfg.set("exe_cache", cache)
            log_event(f"Запуск {title}: {message}")
            if not ok:
                # Из фонового потока в GUI — через сигнал слушателя нельзя,
                # используем QTimer из главного потока через invokeMethod.
                from PySide6.QtCore import QMetaObject, Qt as _Qt
                QMetaObject.invokeMethod(
                    self.overlay, "hide_overlay", _Qt.QueuedConnection)
                self.listener.status.emit(f"{title}: {message}")

        def _run_open_muse(self, heard=""):
            self.toast("Мус", "Открываю Muse", heard=heard)

            def _bg():
                cache = self.cfg.get("exe_cache") or {}
                open_muse(self.cfg.get, cache)
                self.cfg.set("exe_cache", cache)
            threading.Thread(target=_bg, daemon=True).start()

        def _system(self, name, heard):
            if name == "screenshot":
                self._screenshot(heard)
            elif name == "record":
                self._toggle_record(heard)
            elif name == "time":
                now = datetime.now()
                text = f"Сейчас {now.strftime('%H:%M')}"
                self.toast("Мус", text, heard=heard, timeout_ms=5000)
                if self.cfg.get("voice_answers"):
                    speak(f"Сейчас {now.hour} часов {now.minute} минут")
            elif name == "date":
                now = datetime.now()
                days = ["понедельник", "вторник", "среда", "четверг",
                        "пятница", "суббота", "воскресенье"]
                months = ["января", "февраля", "марта", "апреля", "мая",
                          "июня", "июля", "августа", "сентября", "октября",
                          "ноября", "декабря"]
                text = (f"Сегодня {days[now.weekday()]}, {now.day} "
                        f"{months[now.month - 1]} {now.year}")
                self.toast("Мус", text, heard=heard, timeout_ms=6000)
                if self.cfg.get("voice_answers"):
                    speak(text)
            elif name == "lock":
                ok, message = system_action("lock")
                self.toast("Мус", message, heard=heard)
            else:
                self.toast("Мус", "Неизвестное действие", heard=heard)

        def _screenshot(self, heard=""):
            # Спрятать оверлей, чтобы не попал в кадр.
            self.overlay.hide_overlay()
            QTimer.singleShot(180, lambda: self._grab(heard))

        def _grab(self, heard):
            screen = QGuiApplication.primaryScreen()
            pixmap = screen.grabWindow(0)
            path = screenshot_path()
            if pixmap.save(path, "PNG"):
                log_event(f"Скриншот: {path}")
                thumb = pixmap.scaledToWidth(460)
                self.toast("Мус", f"Скриншот сохранён:\n{path}",
                           heard=heard, timeout_ms=6000, thumbnail=thumb)
            else:
                self.toast("Мус", "Скриншот не сохранился", heard=heard)

        def _toggle_record(self, heard=""):
            ok, message = self.recorder.toggle()
            log_event(f"Запись экрана: {message}")
            self.toast("Мус", message, heard=heard, timeout_ms=6000)
            if not ok and "ffmpeg" in message:
                QTimer.singleShot(600, open_game_bar)

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    controller = Controller(app)
    return app, controller


def single_instance():
    """True, если мы первый экземпляр (Windows mutex)."""
    if not IS_WINDOWS:
        return True
    import ctypes
    handle = ctypes.windll.kernel32.CreateMutexW(None, False, "MuseWake2")
    return ctypes.windll.kernel32.GetLastError() != 183  # ERROR_ALREADY_EXISTS


def main():
    cfg = Config()
    if not single_instance():
        log_event("Второй экземпляр не запущен: Muse Wake уже работает")
        return
    try:
        app, _controller = build_gui(cfg)
    except Exception as exc:
        log_event(f"GUI не стартовал: {exc}")
        print(f"Muse Wake: GUI не стартовал: {exc}")
        return
    log_event(f"Muse Wake {VERSION} запущен")
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
