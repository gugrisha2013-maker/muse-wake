package com.musewake;

import java.util.Arrays;
import java.util.HashSet;
import java.util.Set;

/** Логика фразы активации. Слова проверены по словарю vosk-model-small-ru-0.22. */
public final class PhraseMatcher {
    public static final String[] WAKE_VARIANTS = {
            "эй мус приём",
            "эй мусс приём",
            "эй муз приём",
            "эй мос приём",
            "эй муж приём",
    };

    private static final Set<String> NORMALIZED = new HashSet<>();
    static {
        for (String v : WAKE_VARIANTS) NORMALIZED.add(normalize(v));
    }

    private PhraseMatcher() {}

    public static String normalize(String text) {
        if (text == null) return "";
        return text.toLowerCase().replace('ё', 'е').trim().replaceAll("\\s+", " ");
    }

    public static boolean isWakePhrase(String text) {
        return NORMALIZED.contains(normalize(text));
    }

    public static String grammarJson() {
        StringBuilder sb = new StringBuilder("[");
        for (String v : WAKE_VARIANTS) sb.append('"').append(v).append("\", ");
        sb.append("\"[unk]\"]");
        return sb.toString();
    }

    public static String extractText(String json, String field) {
        // Минимальный разбор {"text" : "..."} / {"partial" : "..."} без библиотек.
        if (json == null) return "";
        String key = "\"" + field + "\"";
        int i = json.indexOf(key);
        if (i < 0) return "";
        int colon = json.indexOf(':', i + key.length());
        int start = json.indexOf('"', colon);
        int end = json.indexOf('"', start + 1);
        if (start < 0 || end < 0) return "";
        return json.substring(start + 1, end);
    }

    static String[] variantsCopy() {
        return Arrays.copyOf(WAKE_VARIANTS, WAKE_VARIANTS.length);
    }
}
