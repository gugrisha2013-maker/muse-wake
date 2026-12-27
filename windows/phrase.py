"""Логика фразы активации и команд. Без внешних зависимостей — тестируется везде."""

# Слова проверены по словарю vosk-model-small-ru-0.22:
# «эй», «мус», «мусс», «муз», «мос», «приём» есть; «прием» (без ё) нет.
WAKE_VARIANTS = [
    "эй мус приём",
    "эй мусс приём",
    "эй муз приём",
    "эй мос приём",
]

MODEL_NAME = "vosk-model-small-ru-0.22"
MODEL_URL = "https://alphacephei.com/vosk/models/vosk-model-small-ru-0.22.zip"


def normalize(text: str) -> str:
    return " ".join((text or "").lower().replace("ё", "е").split())


_NORMALIZED_WAKE = {normalize(v) for v in WAKE_VARIANTS}


def is_wake_phrase(text: str) -> bool:
    """Точное совпадение нормализованного текста с одним из вариантов фразы."""
    return normalize(text) in _NORMALIZED_WAKE


def wake_grammar() -> list:
    return WAKE_VARIANTS + ["[unk]"]


# Команды по умолчанию: имя -> {say: [как произносится для грамматики], type, value}
# «дискорд» и «опенкод» отсутствуют в словаре модели, поэтому фонетические алиасы.
DEFAULT_COMMANDS = {
    "ютюб": {"say": ["открой ютюб", "открой ютуб"], "type": "url",
              "value": "https://www.youtube.com"},
    "дискорд": {"say": ["открой диск орт", "открой диско рот"], "type": "url",
                "value": "discord://"},
    "стим": {"say": ["открой стим"], "type": "url", "value": "steam://open/main"},
    "роблокс": {"say": ["открой роблокс"], "type": "url", "value": "roblox://"},
    "опенкод": {"say": ["открой опен код"], "type": "app_search",
                "value": "OpenCode.exe"},
    "телеграм": {"say": ["открой телеграм"], "type": "url", "value": "tg://"},
    "браузер": {"say": ["открой браузер"], "type": "url", "value": "https://"},
    "пауза": {"say": ["пауза", "стоп"], "type": "media", "value": "play_pause"},
    "громче": {"say": ["громче"], "type": "media", "value": "volume_up"},
    "тише": {"say": ["тише"], "type": "media", "value": "volume_down"},
}


def command_grammar(commands: dict) -> list:
    phrases = []
    for cmd in commands.values():
        phrases.extend(cmd.get("say", []))
    return phrases + ["[unk]"]


def match_command(text: str, commands: dict):
    """Вернуть имя команды по распознанному тексту или None."""
    norm = normalize(text)
    if not norm or norm == "[unk]":
        return None
    for name, cmd in commands.items():
        for say in cmd.get("say", []):
            if normalize(say) == norm:
                return name
    return None
