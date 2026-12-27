"""Выполнение команд Muse Wake: запуск приложений, медиа, система, запись.

Чистые помощники (построение команды ffmpeg, пути) тестируются без Windows.
"""
import ctypes
import os
import shutil
import subprocess
import sys
import webbrowser
from datetime import datetime

IS_WINDOWS = sys.platform.startswith("win")

MEDIA_KEYS = {
    "play_pause": 0xB3, "next": 0xB0, "prev": 0xB1,
    "volume_up": 0xAF, "volume_down": 0xAE, "mute": 0xAD,
}


def media_key(name, repeat=1):
    if not IS_WINDOWS or name not in MEDIA_KEYS:
        return False
    vk = MEDIA_KEYS[name]
    for _ in range(max(1, repeat)):
        ctypes.windll.user32.keybd_event(vk, 0, 0, 0)
        ctypes.windll.user32.keybd_event(vk, 0, 2, 0)
    return True


def _known_paths(exe_name):
    """Быстрые известные места установки, без полного обхода диска."""
    local = os.environ.get("LOCALAPPDATA", "")
    roaming = os.environ.get("APPDATA", "")
    pf = os.environ.get("ProgramFiles", "")
    pf86 = os.environ.get("ProgramFiles(x86)", "")
    home = os.path.expanduser("~")
    candidates = [
        os.path.join(local, "Programs", exe_name),
        os.path.join(local, exe_name),
        os.path.join(roaming, exe_name),
        os.path.join(pf, exe_name),
        os.path.join(pf86, exe_name),
        os.path.join(home, "AppData", "Local", "Programs", exe_name),
        # Частые конкретные раскладки:
        os.path.join(pf, "Google", "Chrome", "Application", exe_name),
        os.path.join(local, "Google", "Chrome", "Application", exe_name),
        os.path.join(roaming, "Telegram Desktop", exe_name),
        os.path.join(local, "Discord", exe_name),
        os.path.join(roaming, "Spotify", exe_name),
        os.path.join(local, "Microsoft", "WindowsApps", exe_name),
    ]
    # Roblox прячется в Versions\<hash>\.
    versions = os.path.join(local, "Roblox", "Versions")
    if os.path.isdir(versions):
        for entry in sorted(os.listdir(versions), reverse=True):
            candidates.append(os.path.join(versions, entry, exe_name))
    return [c for c in candidates if c]


def find_app_exe(exe_name, cache=None):
    """Найти exe: кэш -> известные пути -> ограниченный обход (глубина 3)."""
    if cache and cache.get(exe_name) and os.path.exists(cache[exe_name]):
        return cache[exe_name]
    for path in _known_paths(exe_name):
        if os.path.isfile(path):
            if cache is not None:
                cache[exe_name] = path
            return path
    roots = [os.environ.get("LOCALAPPDATA", ""),
             os.environ.get("ProgramFiles", ""),
             os.environ.get("ProgramFiles(x86)", "")]
    for root in roots:
        if not root or not os.path.isdir(root):
            continue
        for dirpath, dirs, files in os.walk(root):
            depth = dirpath.count(os.sep) - root.count(os.sep)
            if depth > 3:
                dirs[:] = []
                continue
            for f in files:
                if f.lower() == exe_name.lower():
                    path = os.path.join(dirpath, f)
                    if cache is not None:
                        cache[exe_name] = path
                    return path
    return None


def open_url(url):
    if IS_WINDOWS:
        os.startfile(url)  # noqa: S606 - локальная команда пользователя
    else:
        webbrowser.open(url)


def launch(action, cfg_get, cache=None):
    """Запуск приложения/сайта. Возвращает (ok, сообщение для оверлея)."""
    # Явный путь из конфига важнее всего (OpenCode, OpenLauncher).
    config_key = action.get("config_path")
    if config_key:
        configured = cfg_get(config_key)
        if configured and os.path.exists(configured):
            subprocess.Popen([configured])
            return True, "Открываю"
    # Протокол приложения (discord://, steam://, tg://...).
    url = action.get("url")
    if url:
        try:
            open_url(url)
            return True, "Открываю"
        except Exception:
            pass
    for exe_name in action.get("exe", []):
        exe = find_app_exe(exe_name, cache)
        if exe:
            subprocess.Popen([exe])
            return True, "Открываю"
    web = action.get("web")
    if web:
        open_url(web)
        return True, "Открываю в браузере"
    return False, "Не нашёл приложение — укажи путь в настройках"


def open_muse(cfg_get, cache=None):
    action_type = cfg_get("action_type") or "app_or_url"
    value = cfg_get("action_value") or "https://muse.ai"
    if action_type == "command" and value:
        subprocess.Popen(value, shell=True)
        return True, "Открываю Muse"
    if action_type == "app_or_url" and IS_WINDOWS:
        exe = find_app_exe("Muse.exe", cache)
        if exe:
            subprocess.Popen([exe])
            return True, "Открываю Muse"
    open_url(value if str(value).startswith("http") else "https://muse.ai")
    return True, "Открываю Muse"


# --- Скриншоты и запись экрана ---

def pictures_dir():
    base = os.path.join(os.path.expanduser("~"), "Pictures", "MuseWake")
    os.makedirs(base, exist_ok=True)
    return base


def videos_dir():
    base = os.path.join(os.path.expanduser("~"), "Videos", "MuseWake")
    os.makedirs(base, exist_ok=True)
    return base


def screenshot_path(now=None):
    stamp = (now or datetime.now()).strftime("%Y-%m-%d_%H-%M-%S")
    return os.path.join(pictures_dir(), f"screenshot_{stamp}.png")


def recording_path(now=None):
    stamp = (now or datetime.now()).strftime("%Y-%m-%d_%H-%M-%S")
    return os.path.join(videos_dir(), f"recording_{stamp}.mp4")


def find_ffmpeg(cfg_get, deep=True):
    configured = cfg_get("ffmpeg_path")
    if configured and os.path.exists(configured):
        return configured
    found = shutil.which("ffmpeg")
    if found:
        return found
    if deep:
        path = find_app_exe("ffmpeg.exe")
        if path:
            return path
    return None


def ffmpeg_record_command(ffmpeg, output_path, fps=30):
    """Команда записи рабочего стола через gdigrab (Windows)."""
    return [
        ffmpeg, "-y",
        "-f", "gdigrab",
        "-framerate", str(int(fps)),
        "-i", "desktop",
        "-c:v", "libx264", "-preset", "ultrafast",
        "-pix_fmt", "yuv420p",
        output_path,
    ]


class ScreenRecorder:
    """Старт/стоп записи экрана через ffmpeg; без ffmpeg — честный fallback."""

    def __init__(self, cfg_get):
        self.cfg_get = cfg_get
        self.process = None
        self.output_path = None

    @property
    def recording(self):
        return self.process is not None and self.process.poll() is None

    def toggle(self):
        """Возвращает (ok, сообщение)."""
        if self.recording:
            return self.stop()
        return self.start()

    def start(self):
        ffmpeg = find_ffmpeg(self.cfg_get)
        if not ffmpeg:
            return False, ("ffmpeg не найден: поставь его (winget install "
                           "Gyan.FFmpeg) или укажи путь в настройках. "
                           "Пока открываю игровую панель Win+G")
        self.output_path = recording_path()
        cmd = ffmpeg_record_command(
            ffmpeg, self.output_path, self.cfg_get("record_fps") or 30)
        try:
            self.process = subprocess.Popen(
                cmd, stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception as exc:
            self.process = None
            return False, f"Запись не стартовала: {exc}"
        return True, "Запись экрана идёт. «Мус, останови запись» — стоп"

    def stop(self):
        proc, self.process = self.process, None
        path = self.output_path
        if proc is None:
            return False, "Запись не шла"
        try:
            proc.stdin.write(b"q")
            proc.stdin.flush()
            proc.wait(timeout=10)
        except Exception:
            proc.terminate()
        return True, f"Видео сохранено: {path}"


def open_game_bar():
    """Win+G — встроенная запись Windows, fallback без ffmpeg."""
    if not IS_WINDOWS:
        return False
    vk_lwin, vk_g = 0x5B, 0x47
    ctypes.windll.user32.keybd_event(vk_lwin, 0, 0, 0)
    ctypes.windll.user32.keybd_event(vk_g, 0, 0, 0)
    ctypes.windll.user32.keybd_event(vk_g, 0, 2, 0)
    ctypes.windll.user32.keybd_event(vk_lwin, 0, 2, 0)
    return True


# --- Системные действия ---

def system_action(name):
    """lock/sleep/reboot/shutdown. sleep/reboot/shutdown вызываются только
    после подтверждения в интерфейсе."""
    if not IS_WINDOWS:
        return False, "Доступно только на Windows"
    try:
        if name == "lock":
            ctypes.windll.user32.LockWorkStation()
            return True, "Блокирую"
        if name == "sleep":
            ctypes.windll.powrprof.SetSuspendState(0, 1, 0)
            return True, "Засыпаю"
        if name == "reboot":
            subprocess.Popen(["shutdown", "/r", "/t", "5"])
            return True, "Перезагрузка через 5 секунд"
        if name == "shutdown":
            subprocess.Popen(["shutdown", "/s", "/t", "5"])
            return True, "Выключение через 5 секунд"
    except Exception as exc:
        return False, f"Не получилось: {exc}"
    return False, "Неизвестное действие"


def speak(text):
    """Голосовой ответ через встроенный SAPI Windows (без зависимостей).

    Текст — только наши шаблоны (время, дата, подтверждения), не ввод
    пользователя, поэтому подстановка в PowerShell безопасна после
    экранирования кавычек.
    """
    if not IS_WINDOWS or not text:
        return
    safe = text.replace("'", "''")
    script = ("Add-Type -AssemblyName System.Speech; "
              "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
              f"$s.Speak('{safe}')")
    try:
        subprocess.Popen(
            ["powershell", "-NoProfile", "-WindowStyle", "Hidden",
             "-Command", script],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        pass
