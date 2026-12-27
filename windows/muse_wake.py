"""Muse Wake для Windows: офлайн-вызов Muse фразой «Эй, Мус, приём».

Слушает микрофон в shared-режиме WASAPI (параллельно звонкам и Discord),
распознаёт только фразу активации через Vosk (офлайн, аудио никуда не уходит),
после фразы — короткое окно локальных команд, остальное открывает Muse.
"""
import ctypes
import json
import os
import queue
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
import zipfile
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from phrase import (DEFAULT_COMMANDS, MODEL_NAME, MODEL_URL, command_grammar,
                    is_wake_phrase, match_command, wake_grammar)

APP_NAME = "MuseWake"
IS_WINDOWS = sys.platform.startswith("win")


def appdata_dir() -> str:
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    path = os.path.join(base, APP_NAME)
    os.makedirs(path, exist_ok=True)
    return path


def localappdata_dir() -> str:
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    path = os.path.join(base, APP_NAME)
    os.makedirs(path, exist_ok=True)
    return path


DEFAULT_CONFIG = {
    "enabled": True,
    "mic_device": None,            # имя устройства или null = по умолчанию
    "sensitivity": 1.0,            # 0.5..2.0, выше = слышит тише
    "sound": True,                 # звук подтверждения
    "action_type": "app_or_url",   # app_or_url | url | command
    "action_value": "https://muse.ai",
    "autostart": False,
    "first_run_done": False,
    "hotkey": "ctrl+alt+m",
    "cooldown_sec": 5,
    "command_window_sec": 6,
    "quiet_hours": None,           # например {"from": "23:00", "to": "07:00"}
    "commands": DEFAULT_COMMANDS,
}


class Config:
    def __init__(self):
        self.path = os.path.join(appdata_dir(), "config.json")
        self.data = dict(DEFAULT_CONFIG)
        if os.path.exists(self.path):
            try:
                with open(self.path, encoding="utf-8") as f:
                    self.data.update(json.load(f))
            except Exception:
                pass
        else:
            self.save()

    def get(self, key):
        return self.data.get(key, DEFAULT_CONFIG.get(key))

    def set(self, key, value):
        self.data[key] = value
        self.save()

    def save(self):
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(self.data, f, ensure_ascii=False, indent=2)


def log_event(text: str):
    path = os.path.join(appdata_dir(), "events.log")
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    try:
        with open(path, "a", encoding="utf-8") as f:
            f.write(f"[{stamp}] {text}\n")
    except Exception:
        pass


def ensure_model(status_cb=lambda s: None) -> str:
    """Скачать русскую модель Vosk при первом запуске (официальный источник)."""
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


def beep(enabled: bool):
    if not enabled:
        return
    try:
        import winsound
        winsound.Beep(880, 120)
        winsound.Beep(1320, 120)
    except Exception:
        pass


MEDIA_KEYS = {"play_pause": 0xB3, "volume_up": 0xAF, "volume_down": 0xAE,
              "next": 0xB0, "prev": 0xB1}


def media_key(name: str):
    if not IS_WINDOWS or name not in MEDIA_KEYS:
        return
    vk = MEDIA_KEYS[name]
    ctypes.windll.user32.keybd_event(vk, 0, 0, 0)
    ctypes.windll.user32.keybd_event(vk, 0, 2, 0)


def find_app_exe(exe_name: str):
    roots = [os.environ.get("LOCALAPPDATA", ""), os.environ.get("ProgramFiles", ""),
             os.environ.get("ProgramFiles(x86)", "")]
    for root in roots:
        if not root:
            continue
        for dirpath, _dirs, files in os.walk(root):
            if exe_name.lower() in (f.lower() for f in files):
                return os.path.join(dirpath, exe_name)
            if dirpath.count(os.sep) - root.count(os.sep) > 3:
                _dirs[:] = []
    return None


def open_muse(cfg: Config):
    action_type = cfg.get("action_type")
    value = cfg.get("action_value") or "https://muse.ai"
    if action_type == "command":
        subprocess.Popen(value, shell=True)
        return
    if action_type == "app_or_url" and IS_WINDOWS:
        exe = find_app_exe("Muse.exe")
        if exe:
            subprocess.Popen([exe])
            return
    webbrowser.open(value if value.startswith("http") else "https://muse.ai")


def run_command(name: str, cfg: Config) -> bool:
    cmd = cfg.get("commands", {}).get(name)
    if not cmd:
        return False
    ctype, value = cmd.get("type"), cmd.get("value", "")
    try:
        if ctype == "url":
            if IS_WINDOWS:
                os.startfile(value)  # noqa: S606 - локальная команда пользователя
            else:
                webbrowser.open(value)
        elif ctype == "media":
            media_key(value)
        elif ctype == "app_search":
            exe = find_app_exe(value)
            if not exe:
                log_event(f"Команда «{name}»: {value} не найден")
                return False
            subprocess.Popen([exe])
        elif ctype == "command":
            subprocess.Popen(value, shell=True)
        else:
            return False
    except Exception as exc:
        log_event(f"Команда «{name}» не выполнилась: {exc}")
        return False
    log_event(f"Команда: {name}")
    return True


def in_quiet_hours(cfg: Config) -> bool:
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


class Listener:
    """Поток слушателя: wake-фраза -> окно команд -> Muse."""

    def __init__(self, cfg: Config, status_cb=lambda s: None):
        self.cfg = cfg
        self.status_cb = status_cb
        self.stop_flag = threading.Event()
        self.thread = None
        self.level = 0.0          # текущий уровень микрофона 0..1 (для теста)
        self.last_trigger = 0.0
        self.model = None

    def start(self):
        if self.thread and self.thread.is_alive():
            return
        self.stop_flag.clear()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def stop(self):
        self.stop_flag.set()

    def _rms(self, data: bytes) -> float:
        import array
        samples = array.array("h")
        samples.frombytes(data[: len(data) // 2 * 2])
        if not samples:
            return 0.0
        return (sum(s * s for s in samples) / len(samples)) ** 0.5 / 32768.0

    def _run(self):
        try:
            import sounddevice as sd
            from vosk import KaldiRecognizer, Model, SetLogLevel
        except Exception as exc:
            self.status_cb(f"Нет зависимостей: {exc}")
            return
        SetLogLevel(-1)
        try:
            model_path = ensure_model(self.status_cb)
            if self.model is None:
                self.status_cb("Загружаю модель…")
                self.model = Model(model_path)
        except Exception as exc:
            self.status_cb(f"Ошибка модели: {exc}")
            return

        audio_q: queue.Queue = queue.Queue()

        def callback(indata, frames, time_info, status):
            audio_q.put(bytes(indata))

        device = self.cfg.get("mic_device")
        extra = None
        if IS_WINDOWS:
            # Shared WASAPI: микрофон НЕ захватывается эксклюзивно,
            # звонки и Discord продолжают работать параллельно.
            extra = sd.WasapiSettings(exclusive=False)
        try:
            stream = sd.RawInputStream(
                samplerate=16000, blocksize=4000, device=device,
                dtype="int16", channels=1, callback=callback,
                extra_settings=extra)
        except Exception as exc:
            self.status_cb(f"Микрофон недоступен: {exc}")
            return

        wake_rec = KaldiRecognizer(self.model, 16000,
                                   json.dumps(wake_grammar(), ensure_ascii=False))
        self.status_cb("Слушаю: «Эй, Мус, приём»")
        with stream:
            while not self.stop_flag.is_set():
                try:
                    data = audio_q.get(timeout=0.5)
                except queue.Empty:
                    continue
                self.level = self._rms(data)
                if not self.cfg.get("enabled") or in_quiet_hours(self.cfg):
                    continue
                # Порог чувствительности: совсем тихий шум не кормим распознавателю.
                if self.level * float(self.cfg.get("sensitivity") or 1.0) < 0.004:
                    continue
                text = ""
                if wake_rec.AcceptWaveform(data):
                    text = json.loads(wake_rec.Result()).get("text", "")
                else:
                    text = json.loads(wake_rec.PartialResult()).get("partial", "")
                if is_wake_phrase(text):
                    now = time.time()
                    if now - self.last_trigger < float(self.cfg.get("cooldown_sec") or 5):
                        continue
                    self.last_trigger = now
                    wake_rec.Reset()
                    self._on_wake(audio_q, sd)

    def _on_wake(self, audio_q, sd):
        from vosk import KaldiRecognizer
        log_event("Срабатывание: эй мус приём")
        beep(bool(self.cfg.get("sound")))
        self.status_cb("Слушаю команду…")
        commands = self.cfg.get("commands") or DEFAULT_COMMANDS
        rec = KaldiRecognizer(self.model, 16000,
                              json.dumps(command_grammar(commands), ensure_ascii=False))
        deadline = time.time() + float(self.cfg.get("command_window_sec") or 6)
        heard = ""
        while time.time() < deadline and not self.stop_flag.is_set():
            try:
                data = audio_q.get(timeout=0.5)
            except queue.Empty:
                continue
            self.level = self._rms(data)
            if rec.AcceptWaveform(data):
                heard = json.loads(rec.Result()).get("text", "")
                if heard:
                    break
            else:
                partial = json.loads(rec.PartialResult()).get("partial", "")
                if match_command(partial, commands):
                    heard = partial
                    break
        name = match_command(heard, commands)
        if name and run_command(name, self.cfg):
            self.status_cb(f"Выполнил: {name}")
        else:
            if heard:
                log_event(f"Непонятная команда «{heard}» — открываю Muse")
            open_muse(self.cfg)
            self.status_cb("Открыл Muse")
        # Сбросить накопившееся аудио, чтобы не сработать на эхо/остатки.
        while not audio_q.empty():
            try:
                audio_q.get_nowait()
            except queue.Empty:
                break


def set_autostart(enabled: bool):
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


def main():
    cfg = Config()
    listener = Listener(cfg, status_cb=lambda s: log_event(s))
    listener.start()

    # Горячая клавиша — запасной вызов Muse.
    try:
        import keyboard
        keyboard.add_hotkey(cfg.get("hotkey") or "ctrl+alt+m",
                            lambda: open_muse(cfg))
    except Exception as exc:
        log_event(f"Горячая клавиша не зарегистрирована: {exc}")

    try:
        import pystray
        from PIL import Image, ImageDraw
    except Exception:
        # Без трея просто держим процесс живым (консольный режим).
        print("Muse Wake слушает. Ctrl+C — выход.")
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            listener.stop()
        return

    img = Image.new("RGB", (64, 64), (30, 30, 46))
    draw = ImageDraw.Draw(img)
    draw.ellipse((14, 14, 50, 50), fill=(137, 180, 250))
    draw.text((26, 24), "M", fill=(30, 30, 46))

    def toggle(icon, item):
        cfg.set("enabled", not cfg.get("enabled"))

    def toggle_autostart(icon, item):
        new = not cfg.get("autostart")
        cfg.set("autostart", new)
        set_autostart(new)

    def open_settings(icon, item):
        threading.Thread(target=show_settings, args=(cfg, listener),
                         daemon=True).start()

    def test_mic(icon, item):
        threading.Thread(target=show_mic_test, args=(listener,),
                         daemon=True).start()

    def quit_app(icon, item):
        listener.stop()
        icon.stop()

    menu = pystray.Menu(
        pystray.MenuItem("Слушатель включён", toggle,
                         checked=lambda item: bool(cfg.get("enabled"))),
        pystray.MenuItem("Открыть Muse", lambda i, it: open_muse(cfg)),
        pystray.MenuItem("Настройки…", open_settings),
        pystray.MenuItem("Тест микрофона…", test_mic),
        pystray.MenuItem("Автозапуск с Windows", toggle_autostart,
                         checked=lambda item: bool(cfg.get("autostart"))),
        pystray.MenuItem("Выход", quit_app),
    )
    icon = pystray.Icon(APP_NAME, img, "Muse Wake — «Эй, Мус, приём»", menu)

    if not cfg.get("first_run_done"):
        threading.Thread(target=first_run_dialog, args=(cfg,), daemon=True).start()
    icon.run()


def first_run_dialog(cfg: Config):
    """Первый запуск: честно спросить про автозапуск, не включать молча."""
    try:
        import tkinter as tk
        from tkinter import messagebox
        root = tk.Tk()
        root.withdraw()
        answer = messagebox.askyesno(
            "Muse Wake",
            "Слушатель работает: скажи «Эй, Мус, приём».\n\n"
            "Включать Muse Wake автоматически при входе в Windows?")
        cfg.set("autostart", bool(answer))
        set_autostart(bool(answer))
        cfg.set("first_run_done", True)
        root.destroy()
    except Exception:
        cfg.set("first_run_done", True)


def show_mic_test(listener: Listener):
    import tkinter as tk
    root = tk.Tk()
    root.title("Тест микрофона — Muse Wake")
    root.geometry("340x120")
    label = tk.Label(root, text="Скажи что-нибудь, полоса должна двигаться:")
    label.pack(pady=8)
    canvas = tk.Canvas(root, width=300, height=24, bg="#222")
    canvas.pack()
    bar = canvas.create_rectangle(0, 0, 0, 24, fill="#89b4fa")

    def tick():
        width = min(300, int(listener.level * 3000))
        canvas.coords(bar, 0, 0, width, 24)
        root.after(80, tick)
    tick()
    root.mainloop()


def show_settings(cfg: Config, listener: Listener):
    import tkinter as tk
    from tkinter import ttk
    root = tk.Tk()
    root.title("Настройки Muse Wake")
    root.geometry("460x430")
    pad = {"padx": 10, "pady": 4, "sticky": "w"}

    tk.Label(root, text="Микрофон:").grid(row=0, column=0, **pad)
    mics = ["(по умолчанию)"] + list_mics()
    mic_var = tk.StringVar(value=cfg.get("mic_device") or "(по умолчанию)")
    ttk.Combobox(root, textvariable=mic_var, values=mics, width=38).grid(
        row=0, column=1, **pad)

    tk.Label(root, text="Чувствительность (0.5–2.0):").grid(row=1, column=0, **pad)
    sens_var = tk.DoubleVar(value=float(cfg.get("sensitivity") or 1.0))
    tk.Scale(root, from_=0.5, to=2.0, resolution=0.1, orient="horizontal",
             variable=sens_var, length=220).grid(row=1, column=1, **pad)

    sound_var = tk.BooleanVar(value=bool(cfg.get("sound")))
    tk.Checkbutton(root, text="Звук подтверждения", variable=sound_var).grid(
        row=2, column=1, **pad)
    autostart_var = tk.BooleanVar(value=bool(cfg.get("autostart")))
    tk.Checkbutton(root, text="Автозапуск с Windows",
                   variable=autostart_var).grid(row=3, column=1, **pad)

    tk.Label(root, text="Действие при срабатывании:").grid(row=4, column=0, **pad)
    action_var = tk.StringVar(value=cfg.get("action_type") or "app_or_url")
    ttk.Combobox(root, textvariable=action_var, width=38,
                 values=["app_or_url", "url", "command"]).grid(row=4, column=1, **pad)
    tk.Label(root, text="URL или команда:").grid(row=5, column=0, **pad)
    value_var = tk.StringVar(value=cfg.get("action_value") or "https://muse.ai")
    tk.Entry(root, textvariable=value_var, width=40).grid(row=5, column=1, **pad)

    tk.Label(root, text="Горячая клавиша:").grid(row=6, column=0, **pad)
    hotkey_var = tk.StringVar(value=cfg.get("hotkey") or "ctrl+alt+m")
    tk.Entry(root, textvariable=hotkey_var, width=40).grid(row=6, column=1, **pad)

    tk.Label(root, text="Тихие часы (ЧЧ:ММ–ЧЧ:ММ, пусто = нет):").grid(
        row=7, column=0, **pad)
    q = cfg.get("quiet_hours") or {}
    quiet_var = tk.StringVar(value=f"{q.get('from','')}-{q.get('to','')}" if q else "")
    tk.Entry(root, textvariable=quiet_var, width=40).grid(row=7, column=1, **pad)

    note = tk.Label(root, text="Команды и их список правятся в config.json\n"
                               "(папка %APPDATA%\\MuseWake).",
                    justify="left", fg="#555")
    note.grid(row=8, column=1, **pad)

    def save():
        mic = mic_var.get()
        cfg.set("mic_device", None if mic == "(по умолчанию)" else mic)
        cfg.set("sensitivity", round(float(sens_var.get()), 2))
        cfg.set("sound", bool(sound_var.get()))
        cfg.set("action_type", action_var.get())
        cfg.set("action_value", value_var.get().strip())
        cfg.set("hotkey", hotkey_var.get().strip() or "ctrl+alt+m")
        new_auto = bool(autostart_var.get())
        cfg.set("autostart", new_auto)
        set_autostart(new_auto)
        quiet = quiet_var.get().strip()
        if "-" in quiet and len(quiet) == 11:
            start, end = quiet.split("-")
            cfg.set("quiet_hours", {"from": start, "to": end})
        else:
            cfg.set("quiet_hours", None)
        listener.stop()
        time.sleep(0.6)
        listener.start()
        root.destroy()

    tk.Button(root, text="Сохранить", command=save, width=18).grid(
        row=9, column=1, padx=10, pady=12, sticky="e")
    root.mainloop()


if __name__ == "__main__":
    main()
