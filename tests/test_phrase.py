import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "windows"))
from phrase import (DEFAULT_COMMANDS, command_grammar, is_wake_phrase,
                    match_command, normalize, wake_grammar)


def test_wake_exact():
    assert is_wake_phrase("эй мус приём")
    assert is_wake_phrase("Эй, Мусс приём".replace(",", ""))
    assert is_wake_phrase("эй мус прием")  # ё нормализуется
    assert is_wake_phrase("  эй   муз   приём ")


def test_wake_rejects_partial_and_extra():
    assert not is_wake_phrase("мус приём")
    assert not is_wake_phrase("эй мус")
    assert not is_wake_phrase("эй мус приём открой ютюб")
    assert not is_wake_phrase("")
    assert not is_wake_phrase("[unk]")


def test_grammar_has_unk():
    assert wake_grammar()[-1] == "[unk]"
    assert command_grammar(DEFAULT_COMMANDS)[-1] == "[unk]"


def test_commands():
    assert match_command("открой ютюб", DEFAULT_COMMANDS) == "ютюб"
    assert match_command("открой диск орт", DEFAULT_COMMANDS) == "дискорд"
    assert match_command("открой опен код", DEFAULT_COMMANDS) == "опенкод"
    assert match_command("пауза", DEFAULT_COMMANDS) == "пауза"
    assert match_command("громче", DEFAULT_COMMANDS) == "громче"
    assert match_command("что-нибудь непонятное", DEFAULT_COMMANDS) is None
    assert match_command("[unk]", DEFAULT_COMMANDS) is None
    assert match_command("", DEFAULT_COMMANDS) is None


def test_normalize():
    assert normalize("Эй  Мус\tПриём") == "эй мус прием"


if __name__ == "__main__":
    for name, fn in sorted(list(globals().items())):
        if name.startswith("test_"):
            fn()
            print("ok", name)
    print("ALL TESTS PASSED")
