"""Логика wake-слова и команд Muse Wake (Windows v2, «Джарвис»).

Без внешних зависимостей — тестируется везде.

Wake: просто «Мус» (варианты распознавания мус/мусс/муз/мос) или старая
фраза «Эй, Мус, приём». Команда говорится одной связкой: «Мус, открой ютюб»,
«Мус, шортсы», «Мус, скриншот». Голое «Мус» открывает окно команд.

Слова проверены по словарю vosk-model-small-ru-0.22 программно
(KaldiRecognizer с грамматикой, предупреждения о missing words):
в словаре НЕТ: шортсы, шортс, вотсап, лаунчер, мьют, перезагрузи, дискорд,
опенкод, гитхаб, спотифай, майнкрафт, приём есть, «прием» без ё нет.
Поэтому фонетические алиасы: «шорт сы»/«шорты», «диск орт», «опен код»,
«гит хаб», «спот и фай», «майн крафт», «без звука», «перезагрузка».
Произносить надо обычные слова — распознаватель услышит их как алиасы.
"""

MODEL_NAME = "vosk-model-small-ru-0.22"
MODEL_URL = "https://alphacephei.com/vosk/models/vosk-model-small-ru-0.22.zip"

# Варианты, как Vosk может услышать «Мус». «муж» — только в длинной фразе:
# голое «муж» слишком обычное слово, будут ложные срабатывания.
WAKE_WORDS = ["мус", "мусс", "муз", "мос"]
LONG_WAKE = [f"эй {w} приём" for w in WAKE_WORDS + ["муж"]]

VERBS = ["открой", "вруби", "включи", "запусти"]


def normalize(text: str) -> str:
    text = (text or "").lower().replace("ё", "е").replace("[unk]", " ")
    return " ".join(text.split())


def _app(noun_forms, title, **action):
    """Команда открытия: say = существительное и глагольные формы."""
    say = []
    for noun in noun_forms:
        say.append(noun)
        for verb in ("открой", "вруби"):
            say.append(f"{verb} {noun}")
    return {"title": title, "say": say, "action": action}


def _act(say, title, **action):
    return {"title": title, "say": say, "action": action}


# Реестр команд: id -> {title, say: [фразы для грамматики], action: {...}}
# action.type: launch (url/exe/web), media, system, confirm_system,
#              shell, open_muse, search, help
DEFAULT_COMMANDS = {
    # --- Приложения и сайты ---
    "youtube": _app(["ютюб", "ютуб"], "YouTube", type="launch",
                    web="https://www.youtube.com"),
    "shorts": _app(["шорт сы", "шорты", "короткие видео"], "YouTube Shorts",
                   type="launch", web="https://www.youtube.com/shorts"),
    "discord": _app(["диск орт", "диско рот"], "Discord", type="launch",
                    url="discord://", exe=["Discord.exe"],
                    web="https://discord.com/app"),
    "steam": _app(["стим"], "Steam", type="launch",
                  url="steam://open/main", exe=["Steam.exe"],
                  web="https://store.steampowered.com"),
    "roblox": _app(["роблокс"], "Roblox", type="launch",
                   url="roblox://", exe=["RobloxPlayerBeta.exe"],
                   web="https://www.roblox.com"),
    "roblox_studio": _app(["роблокс студия", "роблокс студию", "студия"],
                          "Roblox Studio", type="launch",
                          exe=["RobloxStudioBeta.exe"],
                          web="https://create.roblox.com"),
    "telegram": _app(["телеграм"], "Telegram", type="launch",
                     url="tg://", exe=["Telegram.exe"],
                     web="https://web.telegram.org"),
    "whatsapp": _app(["ватсап"], "WhatsApp", type="launch",
                     url="whatsapp://", exe=["WhatsApp.exe"],
                     web="https://web.whatsapp.com"),
    "spotify": _app(["спот и фай"], "Spotify", type="launch",
                    url="spotify:", exe=["Spotify.exe"],
                    web="https://open.spotify.com"),
    "chrome": _app(["хром"], "Chrome", type="launch",
                   exe=["chrome.exe"], web="https://www.google.com"),
    "github": _app(["гит хаб"], "GitHub", type="launch",
                   web="https://github.com"),
    "opencode": _app(["опен код"], "OpenCode", type="launch",
                     exe=["OpenCode.exe"], config_path="opencode_path",
                     web="https://opencode.ai"),
    "muse": _app(["муз"], "Muse", type="open_muse"),
    "minecraft": _app(["майн крафт"], "Minecraft / OpenLauncher",
                      type="launch", exe=["OpenLauncher.exe"],
                      config_path="openlauncher_path",
                      web="https://www.minecraft.net"),
    "browser": _app(["браузер"], "Браузер", type="launch",
                    web="https://www.google.com"),
    "music": _app(["музыка"], "YouTube Music", type="launch",
                  web="https://music.youtube.com"),
    "explorer": _app(["файлы", "проводник"], "Проводник", type="launch",
                     exe=["explorer.exe"]),
    "settings": _app(["настройки"], "Настройки Windows", type="launch",
                     url="ms-settings:"),
    "calculator": _app(["калькулятор"], "Калькулятор", type="shell",
                       value="calc"),
    "notepad": _app(["блокнот"], "Блокнот", type="shell", value="notepad"),
    # --- Медиа ---
    "pause": _act(["пауза", "стоп", "плей", "играй"], "Пауза / плей",
                  type="media", value="play_pause"),
    "next_track": _act(["следующий трек", "следующая песня", "дальше"],
                       "Следующий трек", type="media", value="next"),
    "prev_track": _act(["назад", "предыдущий трек"], "Предыдущий трек",
                       type="media", value="prev"),
    "volume_up": _act(["громче"], "Громче", type="media", value="volume_up"),
    "volume_down": _act(["тише"], "Тише", type="media", value="volume_down"),
    "mute": _act(["без звука", "выключи звук", "включи звук"], "Звук вкл/выкл",
                 type="media", value="mute"),
    # --- Система и инструменты ---
    "screenshot": _act(["скриншот", "скрин", "снимок экрана", "сделай скриншот"],
                       "Скриншот", type="system", value="screenshot"),
    "record": _act(["запись экрана", "запиши экран", "запись видео",
                    "останови запись", "стоп запись"],
                   "Запись экрана старт/стоп", type="system", value="record"),
    "time": _act(["время", "сколько времени", "сколько часов"], "Время",
                 type="system", value="time"),
    "date": _act(["дата", "какой сегодня день", "сегодня"], "Дата",
                 type="system", value="date"),
    "search": _act(["найди", "поиск", "поищи", "гугл"], "Поиск в интернете",
                   type="search"),
    "help": _act(["помощь", "команды", "что ты умеешь", "список команд"],
                 "Список команд", type="help"),
    "lock": _act(["заблокируй", "блокировка"], "Блокировка ПК",
                 type="system", value="lock"),
    # --- С подтверждением ---
    "sleep": _act(["сон", "спать", "усни"], "Сон ПК",
                  type="confirm_system", value="sleep"),
    "reboot": _act(["перезагрузка", "перезагрузка компьютера"],
                   "Перезагрузка ПК", type="confirm_system", value="reboot"),
    "shutdown": _act(["выключи компьютер", "выключение", "выключи пк"],
                     "Выключение ПК", type="confirm_system", value="shutdown"),
}

CONFIRM_YES = {"да", "точно да", "да точно", "подтверждаю"}
CONFIRM_NO = {"нет", "отмена", "отмени", "стоп"}

# Примеры для интерфейса/справки: id -> как говорить человеку.
EXAMPLES = {
    "youtube": "Мус, открой ютюб",
    "shorts": "Мус, шортсы",
    "discord": "Мус, вруби дискорд",
    "steam": "Мус, стим",
    "roblox": "Мус, роблокс",
    "roblox_studio": "Мус, роблокс студия",
    "telegram": "Мус, телеграм",
    "whatsapp": "Мус, ватсап",
    "spotify": "Мус, спотифай",
    "chrome": "Мус, хром",
    "github": "Мус, гитхаб",
    "opencode": "Мус, опенкод",
    "muse": "Мус, открой муз (Muse)",
    "minecraft": "Мус, майнкрафт",
    "browser": "Мус, браузер",
    "music": "Мус, музыка",
    "explorer": "Мус, файлы",
    "settings": "Мус, настройки",
    "calculator": "Мус, калькулятор",
    "notepad": "Мус, блокнот",
    "pause": "Мус, пауза",
    "next_track": "Мус, следующий трек",
    "prev_track": "Мус, назад",
    "volume_up": "Мус, громче",
    "volume_down": "Мус, тише",
    "mute": "Мус, без звука",
    "screenshot": "Мус, скриншот",
    "record": "Мус, запись экрана / останови запись",
    "time": "Мус, сколько времени",
    "date": "Мус, какой сегодня день",
    "search": "Мус, найди",
    "help": "Мус, что ты умеешь",
    "lock": "Мус, заблокируй",
    "sleep": "Мус, сон (спросит подтверждение)",
    "reboot": "Мус, перезагрузка (спросит подтверждение)",
    "shutdown": "Мус, выключи компьютер (спросит подтверждение)",
}


def merge_commands(user_commands):
    """Дефолтные команды + пользовательские из конфига (свои/переопределения)."""
    merged = {cid: dict(cmd) for cid, cmd in DEFAULT_COMMANDS.items()}
    if isinstance(user_commands, dict):
        for cid, cmd in user_commands.items():
            if isinstance(cmd, dict) and cmd.get("say"):
                # Старый формат v1: {say, type, value} -> action.
                if "action" not in cmd and cmd.get("type"):
                    cmd = {"title": cid, "say": cmd["say"],
                           "action": {"type": cmd["type"],
                                      "value": cmd.get("value", "")}}
                merged[cid] = cmd
    return merged


def _say_index(commands):
    """Нормализованная фраза -> id команды. Длинные фразы приоритетнее."""
    index = {}
    for cid, cmd in commands.items():
        for say in cmd.get("say", []):
            index.setdefault(normalize(say), cid)
    return index


def match_command(text, commands):
    """Точное совпадение текста с фразой команды -> id или None."""
    return _say_index(commands).get(normalize(text))


def wake_prefixes(wake_mode="mus"):
    """Префиксы wake от длинных к коротким (нормализованные)."""
    long_norm = [normalize(p) for p in LONG_WAKE]
    if wake_mode == "phrase":
        return long_norm
    return long_norm + list(WAKE_WORDS)


def parse_utterance(text, commands, wake_mode="mus"):
    """Разобрать распознанный текст.

    Возвращает (kind, command_id):
      ("wake_command", id) — «мус открой ютюб» одной связкой;
      ("wake_only", None)  — голое «мус» / «эй мус приём»;
      ("command_only", id) — команда без wake (окно команд);
      ("confirm_yes"/"confirm_no", None);
      ("none", None).
    """
    norm = normalize(text)
    if not norm:
        return ("none", None)
    if norm in CONFIRM_YES:
        return ("confirm_yes", None)
    if norm in CONFIRM_NO:
        return ("confirm_no", None)
    index = _say_index(commands)
    for prefix in wake_prefixes(wake_mode):
        if norm == prefix:
            return ("wake_only", None)
        if norm.startswith(prefix + " "):
            rest = norm[len(prefix) + 1:]
            cid = index.get(rest)
            if cid:
                return ("wake_command", cid)
            # Wake услышан, остальное непонятно: всё равно wake, дальше окно.
            return ("wake_only", None)
    cid = index.get(norm)
    if cid:
        return ("command_only", cid)
    return ("none", None)


def is_wake_phrase(text):
    """Совместимость с v1: старая фраза целиком."""
    return normalize(text) in {normalize(p) for p in LONG_WAKE}


def unified_grammar(commands, wake_mode="mus"):
    """Единая грамматика одного распознавателя: wake, wake+команда, команда.

    Комбинации wake+команда генерируем только для главных вариантов wake
    (мус/мусс и эй мус приём), иначе грамматика раздувается и точность падает.
    Парсер при этом понимает все варианты, если распознаватель их выдаст.
    """
    say_forms = []
    for cmd in commands.values():
        say_forms.extend(cmd.get("say", []))
    phrases = list(dict.fromkeys(say_forms))  # без дублей, порядок сохранён
    if wake_mode == "phrase":
        combo_wakes = ["эй мус приём"]
    else:
        combo_wakes = ["мус", "мусс", "эй мус приём"]
    for wake in combo_wakes:
        phrases.extend(f"{wake} {say}" for say in say_forms)
    phrases.extend(WAKE_WORDS)
    phrases.extend(LONG_WAKE)
    phrases.extend(sorted(CONFIRM_YES | CONFIRM_NO))
    phrases = list(dict.fromkeys(phrases))
    return phrases + ["[unk]"]


# Совместимость со старыми именами (тесты/код v1).
def wake_grammar():
    return LONG_WAKE + ["[unk]"]


def command_grammar(commands):
    phrases = []
    for cmd in commands.values():
        phrases.extend(cmd.get("say", []))
    return phrases + ["[unk]"]
