import com.musewake.CommandMatcher;
import com.musewake.PhraseMatcher;

/**
 * Тесты логики Android-матчеров (без Android SDK):
 * javac -d /tmp/classes android/app/src/main/java/com/musewake/PhraseMatcher.java \
 *   android/app/src/main/java/com/musewake/CommandMatcher.java tests/TestMatchers.java
 * java -cp /tmp/classes TestMatchers
 */
public class TestMatchers {
    private static int passed = 0;

    private static void check(boolean cond, String name) {
        if (!cond) throw new AssertionError("FAIL: " + name);
        passed++;
        System.out.println("ok " + name);
    }

    public static void main(String[] args) {
        // Фраза сама по себе
        check(CommandMatcher.match("эй мус приём").kind
                == CommandMatcher.Kind.WAKE_ONLY, "wake only");
        check(CommandMatcher.match("эй муж приём").kind
                == CommandMatcher.Kind.WAKE_ONLY, "wake only муж");
        check(CommandMatcher.match("эй мус прием").kind
                == CommandMatcher.Kind.WAKE_ONLY, "wake only без ё");

        // Фраза+команда одной связкой — главный фикс v3
        CommandMatcher.Match m = CommandMatcher.match("эй мус приём вруби ютюб");
        check(m.kind == CommandMatcher.Kind.WAKE_COMMAND
                && "com.google.android.youtube".equals(m.pkg), "связка вруби ютюб");
        m = CommandMatcher.match("эй муж приём открой диск орт");
        check(m.kind == CommandMatcher.Kind.WAKE_COMMAND
                && "com.discord".equals(m.pkg), "связка муж + дискорд");
        m = CommandMatcher.match("эй мус приём запусти опен код");
        check(m.kind == CommandMatcher.Kind.WAKE_COMMAND
                && "ai.opencode.mobilecode".equals(m.pkg), "связка опенкод");
        m = CommandMatcher.match("эй мус приём включи спот и фай");
        check(m.kind == CommandMatcher.Kind.WAKE_COMMAND
                && "com.spotify.music".equals(m.pkg), "связка спотифай");
        m = CommandMatcher.match("[unk] эй мус приём открой телеграм");
        check(m.kind == CommandMatcher.Kind.WAKE_COMMAND
                && "org.telegram.messenger".equals(m.pkg), "связка с [unk] впереди");

        // Самое длинное совпадение: связка важнее голой команды и фразы
        m = CommandMatcher.match("эй мус приём открой ютюб");
        check(m.matchedPhrase.equals("эй мус прием открой ютюб"),
                "длиннейшее совпадение");

        // Голые команды для окна после фразы
        m = CommandMatcher.match("открой роблокс");
        check(m.kind == CommandMatcher.Kind.BARE_COMMAND
                && "com.roblox.client".equals(m.pkg), "голая команда роблокс");
        m = CommandMatcher.match("вруби ватсап");
        check(m.kind == CommandMatcher.Kind.BARE_COMMAND
                && "com.whatsapp".equals(m.pkg), "голая команда ватсап");
        m = CommandMatcher.match("открой стим");
        check(m.kind == CommandMatcher.Kind.BARE_COMMAND
                && "com.valvesoftware.android.steam.community".equals(m.pkg),
                "голая команда стим");

        // Частичная связка: команда ещё не договорилась
        check(CommandMatcher.isPartialWakeCommand("эй мус приём вруби"),
                "partial связки вруби");
        check(CommandMatcher.isPartialWakeCommand("эй мус приём"),
                "partial связки только фраза");
        check(!CommandMatcher.isPartialWakeCommand("эй мус приём вруби ютюб"),
                "полная связка не partial");
        check(!CommandMatcher.isPartialWakeCommand("привет как дела"),
                "мусор не partial");

        // Мусор
        check(CommandMatcher.match("").kind == CommandMatcher.Kind.NONE, "пусто");
        check(CommandMatcher.match("[unk]").kind == CommandMatcher.Kind.NONE, "[unk]");
        check(CommandMatcher.match("привет как дела").kind
                == CommandMatcher.Kind.NONE, "мусор");
        check(CommandMatcher.match("мус приём").kind
                == CommandMatcher.Kind.NONE, "без эй не фраза");

        // Грамматика: 5 фраз + 5*40 связок + 40 команд, все уникальны
        check(CommandMatcher.grammarPhrases().size() == 5 + 200 + 40,
                "размер единой грамматики");
        check(CommandMatcher.unifiedGrammarJson().contains("\"[unk]\""),
                "грамматика с [unk]");
        check(PhraseMatcher.isWakePhrase("эй мус приём"), "старый матчер жив");

        System.out.println("ALL " + passed + " TESTS PASSED");
    }
}
