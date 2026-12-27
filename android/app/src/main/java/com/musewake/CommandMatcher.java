package com.musewake;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;

/**
 * Команды и единая грамматика «фраза + команда» (Android v3).
 *
 * v2 теряла команду одной связкой: wake срабатывал по partial, грамматика
 * переключалась на окно команд, а «вруби ютюб» уже прозвучало. Теперь один
 * распознаватель с одной грамматикой: фраза сама по себе, фраза+глагол+
 * приложение целиком и голые команды для окна после фразы. Матчинг —
 * самое длинное совпадение по границам слов.
 *
 * Слова проверены по словарю vosk-model-small-ru-0.22 (find_word):
 * «открой/вруби/включи/запусти», «ютюб/ютуб», «диск/орт/диско/рот»,
 * «стим», «роблокс», «телеграм», «ватсап», «спот/и/фай», «опен/код» есть;
 * «дискорд», «спотифай», «опенкод» нет — для них фонетические алиасы,
 * произносить надо обычное слово.
 */
public final class CommandMatcher {
    public enum Kind { NONE, WAKE_ONLY, WAKE_COMMAND, BARE_COMMAND }

    public static final class Match {
        public final Kind kind;
        public final String pkg;           // null, если не команда
        public final String matchedPhrase; // что именно совпало

        Match(Kind kind, String pkg, String matchedPhrase) {
            this.kind = kind;
            this.pkg = pkg;
            this.matchedPhrase = matchedPhrase;
        }
    }

    // голая команда «глагол + приложение» -> пакет
    private static final Map<String, String> COMMANDS = new LinkedHashMap<>();
    // «фраза активации + команда» целиком -> пакет
    private static final Map<String, String> UNIFIED = new LinkedHashMap<>();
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
        for (String wake : PhraseMatcher.WAKE_VARIANTS) {
            String wakeNorm = PhraseMatcher.normalize(wake);
            for (Map.Entry<String, String> e : COMMANDS.entrySet()) {
                UNIFIED.put(wakeNorm + " " + e.getKey(), e.getValue());
            }
        }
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

    /** Нормализация + выкидывание [unk] токенов распознавателя. */
    public static String clean(String text) {
        String norm = PhraseMatcher.normalize(text);
        if (norm.isEmpty()) return norm;
        StringBuilder sb = new StringBuilder();
        for (String token : norm.split(" ")) {
            if (token.equals("[unk]")) continue;
            if (sb.length() > 0) sb.append(' ');
            sb.append(token);
        }
        return sb.toString();
    }

    private static boolean containsPhrase(String text, String phrase) {
        return text.equals(phrase)
                || text.startsWith(phrase + " ")
                || text.endsWith(" " + phrase)
                || text.contains(" " + phrase + " ");
    }

    /**
     * Самое длинное совпадение: сначала фраза+команда целиком, потом
     * только фраза, потом голая команда.
     */
    public static Match match(String text) {
        String norm = clean(text);
        if (norm.isEmpty()) return new Match(Kind.NONE, null, "");
        String bestPhrase = null;
        String bestPkg = null;
        for (Map.Entry<String, String> e : UNIFIED.entrySet()) {
            if (containsPhrase(norm, e.getKey())
                    && (bestPhrase == null
                        || e.getKey().length() > bestPhrase.length())) {
                bestPhrase = e.getKey();
                bestPkg = e.getValue();
            }
        }
        if (bestPhrase != null) {
            return new Match(Kind.WAKE_COMMAND, bestPkg, bestPhrase);
        }
        for (String wake : PhraseMatcher.WAKE_VARIANTS) {
            String wakeNorm = PhraseMatcher.normalize(wake);
            if (containsPhrase(norm, wakeNorm)) {
                return new Match(Kind.WAKE_ONLY, null, wakeNorm);
            }
        }
        for (Map.Entry<String, String> e : COMMANDS.entrySet()) {
            if (containsPhrase(norm, e.getKey())
                    && (bestPhrase == null
                        || e.getKey().length() > bestPhrase.length())) {
                bestPhrase = e.getKey();
                bestPkg = e.getValue();
            }
        }
        if (bestPhrase != null) {
            return new Match(Kind.BARE_COMMAND, bestPkg, bestPhrase);
        }
        return new Match(Kind.NONE, null, "");
    }

    /**
     * Текст — начало фразы+команды, но команда ещё не договорилась
     * (например «эй мус приём вруби»). Тогда ждём продолжения, а не
     * открываем окно команд сразу.
     */
    public static boolean isPartialWakeCommand(String text) {
        String norm = clean(text);
        if (norm.isEmpty()) return false;
        for (String phrase : UNIFIED.keySet()) {
            if (phrase.startsWith(norm + " ")) return true;
        }
        return false;
    }

    /** Пакет по команде или null (совместимость/тесты). */
    public static String matchPackage(String text) {
        Match m = match(text);
        return (m.kind == Kind.BARE_COMMAND || m.kind == Kind.WAKE_COMMAND)
                ? m.pkg : null;
    }

    public static String nameForPackage(String pkg) {
        String name = NAMES.get(pkg);
        return name != null ? name : pkg;
    }

    /**
     * Все фразы единой грамматики (без [unk]) — для проверки на модели.
     * ВАЖНО: в грамматику идут формы С ё («приём»): в словаре модели есть
     * «приём», а нормализованного «прием» нет — с ним фраза не распознается.
     * Матчинг при этом нормализует ё->е с обеих сторон.
     */
    public static List<String> grammarPhrases() {
        Set<String> phrases = new LinkedHashSet<>();
        for (String wake : PhraseMatcher.WAKE_VARIANTS) {
            phrases.add(wake);
            for (String command : COMMANDS.keySet()) {
                phrases.add(wake + " " + command);
            }
        }
        phrases.addAll(COMMANDS.keySet());
        return new ArrayList<>(phrases);
    }

    /** Единая грамматика одного распознавателя: фраза, фраза+команда, команды. */
    public static String unifiedGrammarJson() {
        StringBuilder sb = new StringBuilder("[");
        for (String phrase : grammarPhrases()) {
            sb.append('"').append(phrase).append("\", ");
        }
        sb.append("\"[unk]\"]");
        return sb.toString();
    }

    /** Старая грамматика окна команд (оставлена для совместимости). */
    public static String grammarJson() {
        StringBuilder sb = new StringBuilder("[");
        for (String phrase : COMMANDS.keySet()) {
            sb.append('"').append(phrase).append("\", ");
        }
        sb.append("\"[unk]\"]");
        return sb.toString();
    }
}
