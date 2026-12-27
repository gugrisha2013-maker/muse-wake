package com.musewake;

import java.util.LinkedHashMap;
import java.util.Map;

/**
 * Локальные команды окна после фразы активации (Android).
 * Слова проверены по словарю vosk-model-small-ru-0.22 (find_word):
 * «открой/вруби/включи/запусти», «ютюб/ютуб», «диск/орт/диско/рот»,
 * «стим», «роблокс», «телеграм», «ватсап», «спот/и/фай», «опен/код» есть;
 * «дискорд», «спотифай», «опенкод» нет — для них фонетические алиасы,
 * произносить надо обычное слово.
 */
public final class CommandMatcher {
    // произносимая фраза (нормализованная) -> пакет приложения
    private static final Map<String, String> COMMANDS = new LinkedHashMap<>();
    // пакет -> человеческое имя для уведомления/лога
    private static final Map<String, String> NAMES = new LinkedHashMap<>();

    private static final String[] VERBS = {"открой", "вруби", "включи", "запусти"};

    static {
        add("ютюб", "com.google.android.youtube", "ютюб", "ютуб");
        add("дискорд", "com.discord", "диск орт", "диско рот");
        add("стим", "com.valvesoftware.android.steam.community", "стим");
        add("роблокс", "com.roblox.client", "роблокс");
        add("телеграм", "org.telegram.messenger", "телеграм");
        add("ватсап", "com.whatsapp", "ватсап");
        add("спотифай", "com.spotify.music", "спот и фай");
        add("опенкод", "ai.opencode.mobilecode", "опен код");
    }

    private CommandMatcher() {}

    private static void add(String name, String pkg, String... nouns) {
        NAMES.put(pkg, name);
        for (String verb : VERBS) {
            for (String noun : nouns) {
                COMMANDS.put(PhraseMatcher.normalize(verb + " " + noun), pkg);
            }
        }
    }

    /** Пакет по распознанному тексту команды или null. */
    public static String matchPackage(String text) {
        return COMMANDS.get(PhraseMatcher.normalize(text));
    }

    public static String nameForPackage(String pkg) {
        String name = NAMES.get(pkg);
        return name != null ? name : pkg;
    }

    public static String grammarJson() {
        StringBuilder sb = new StringBuilder("[");
        for (String phrase : COMMANDS.keySet()) {
            // В грамматику Vosk слова с ё не нужны, но наши фразы без ё.
            sb.append('"').append(phrase).append("\", ");
        }
        sb.append("\"[unk]\"]");
        return sb.toString();
    }
}
