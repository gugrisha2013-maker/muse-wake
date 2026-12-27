import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "windows"))
from actions import ffmpeg_record_command, recording_path, screenshot_path
from phrase import (DEFAULT_COMMANDS, EXAMPLES, command_grammar, is_wake_phrase,
                    match_command, merge_commands, normalize, parse_utterance,
                    unified_grammar, wake_grammar)

CMDS = merge_commands(None)


def test_old_phrase_still_works():
    assert is_wake_phrase("эй мус приём")
    assert is_wake_phrase("эй мус прием")  # ё нормализуется
    assert not is_wake_phrase("мус приём")
    assert parse_utterance("эй мус приём", CMDS) == ("wake_only", None)
    assert parse_utterance("эй мус приём открой ютюб", CMDS) == (
        "wake_command", "youtube")


def test_bare_mus_wake():
    assert parse_utterance("мус", CMDS) == ("wake_only", None)
    assert parse_utterance("мусс", CMDS) == ("wake_only", None)
    # «муж» голым wake не является — слишком обычное слово.
    assert parse_utterance("муж", CMDS)[0] != "wake_only"
    assert parse_utterance("эй муж приём", CMDS) == ("wake_only", None)


def test_wake_command_one_breath():
    cases = {
        "мус открой ютюб": "youtube",
        "мус шорт сы": "shorts",
        "мус шорты": "shorts",
        "мус гит хаб": "github",
        "мус опен код": "opencode",
        "мус вруби диск орт": "discord",
        "мус стим": "steam",
        "мус роблокс студия": "roblox_studio",
        "мус скриншот": "screenshot",
        "мус запись экрана": "record",
        "мус останови запись": "record",
        "мус пауза": "pause",
        "мус громче": "volume_up",
        "мус без звука": "mute",
        "мус сколько времени": "time",
        "мус выключи компьютер": "shutdown",
        "мус перезагрузка": "reboot",
        "мус заблокируй": "lock",
        "мус майн крафт": "minecraft",
        "мус ватсап": "whatsapp",
        "мус спот и фай": "spotify",
        "мус найди": "search",
        "мус что ты умеешь": "help",
    }
    for text, cid in cases.items():
        assert parse_utterance(text, CMDS) == ("wake_command", cid), text


def test_command_only_and_unknown():
    assert parse_utterance("открой ютюб", CMDS) == ("command_only", "youtube")
    assert parse_utterance("пауза", CMDS) == ("command_only", "pause")
    assert parse_utterance("какая то фигня", CMDS) == ("none", None)
    assert parse_utterance("", CMDS) == ("none", None)
    assert parse_utterance("[unk]", CMDS) == ("none", None)
    # Wake + непонятное: всё равно wake, дальше окно команд.
    assert parse_utterance("мус абракадабра", CMDS) == ("wake_only", None)


def test_confirm_words():
    assert parse_utterance("да", CMDS)[0] == "confirm_yes"
    assert parse_utterance("точно да", CMDS)[0] == "confirm_yes"
    assert parse_utterance("нет", CMDS)[0] == "confirm_no"
    assert parse_utterance("отмена", CMDS)[0] == "confirm_no"


def test_dangerous_commands_need_confirm():
    for cid in ("shutdown", "reboot", "sleep"):
        assert DEFAULT_COMMANDS[cid]["action"]["type"] == "confirm_system", cid
    assert DEFAULT_COMMANDS["lock"]["action"]["type"] == "system"


def test_phrase_only_mode():
    assert parse_utterance("мус открой ютюб", CMDS, "phrase")[0] != "wake_command"
    assert parse_utterance(
        "эй мус приём открой ютюб", CMDS, "phrase") == (
        "wake_command", "youtube")


def test_grammar():
    grammar = unified_grammar(CMDS, "mus")
    assert grammar[-1] == "[unk]"
    assert "мус" in grammar
    assert "мус открой ютюб" in grammar
    assert "мус шорт сы" in grammar
    assert "эй мус приём" in grammar
    assert "да" in grammar and "нет" in grammar
    assert len(grammar) == len(set(grammar))  # без дублей
    # Грамматика не должна раздуваться до тысяч фраз: точность падает.
    assert len(grammar) < 700, len(grammar)
    assert wake_grammar()[-1] == "[unk]"
    assert command_grammar(CMDS)[-1] == "[unk]"


def test_match_command_and_examples():
    assert match_command("открой ютюб", CMDS) == "youtube"
    assert match_command("мус открой ютюб", CMDS) is None
    for cid in DEFAULT_COMMANDS:
        assert cid in EXAMPLES, f"нет примера для {cid}"
        assert DEFAULT_COMMANDS[cid]["say"], f"нет say для {cid}"
        assert DEFAULT_COMMANDS[cid]["title"], f"нет title для {cid}"


def test_custom_commands_merge():
    merged = merge_commands({
        "моя": {"say": ["открой мою"], "type": "url", "value": "https://x"},
        "youtube": {"title": "YT", "say": ["труба"],
                    "action": {"type": "launch", "web": "https://y"}},
    })
    assert parse_utterance("мус открой мою", merged) == ("wake_command", "моя")
    assert parse_utterance("мус труба", merged) == ("wake_command", "youtube")
    assert "discord" in merged  # дефолтные не потерялись


def test_normalize():
    assert normalize("Эй  Мус\tПриём") == "эй мус прием"
    assert normalize("[unk] мус [unk]") == "мус"


def test_ffmpeg_command_and_paths():
    cmd = ffmpeg_record_command("ffmpeg", "C:\\Videos\\rec.mp4", fps=30)
    assert cmd[0] == "ffmpeg"
    assert "gdigrab" in cmd and "desktop" in cmd
    assert cmd[-1].endswith("rec.mp4")
    assert screenshot_path().endswith(".png")
    assert "MuseWake" in screenshot_path()
    assert recording_path().endswith(".mp4")
    assert "MuseWake" in recording_path()


if __name__ == "__main__":
    for name, fn in sorted(list(globals().items())):
        if name.startswith("test_"):
            fn()
            print("ok", name)
    print("ALL TESTS PASSED")
