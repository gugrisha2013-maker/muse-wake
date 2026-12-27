package com.musewake;

import android.content.Context;
import android.util.Log;

import java.io.BufferedReader;
import java.io.File;
import java.io.FileReader;
import java.io.FileWriter;
import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Date;
import java.util.List;
import java.util.Locale;

/**
 * Диагностический журнал: последние события слушателя в файле,
 * чтобы Григорий мог прислать скрин из MainActivity, а не гадать.
 * Переживает перезапуск сервиса. Никаких личных данных — только
 * распознанные фразы команд, разрешения и способы запуска.
 */
public final class DiagLog {
    private static final String TAG = "MuseWake";
    private static final String FILE_NAME = "diag.log";
    private static final int MAX_LINES = 200;
    private static final SimpleDateFormat TIME =
            new SimpleDateFormat("HH:mm:ss", Locale.US);

    private DiagLog() {}

    public static synchronized void log(Context ctx, String message) {
        Log.i(TAG, message);
        try {
            File file = new File(ctx.getFilesDir(), FILE_NAME);
            try (FileWriter writer = new FileWriter(file, true)) {
                writer.write(TIME.format(new Date()) + " " + message + "\n");
            }
            if (file.length() > 64 * 1024) {
                List<String> lines = readLines(ctx);
                if (lines.size() > MAX_LINES) {
                    lines = lines.subList(lines.size() - MAX_LINES, lines.size());
                    try (FileWriter writer = new FileWriter(file, false)) {
                        for (String line : lines) writer.write(line + "\n");
                    }
                }
            }
        } catch (Exception ignored) {
            // Диагностика не должна ронять слушатель.
        }
    }

    public static synchronized List<String> readLines(Context ctx) {
        List<String> lines = new ArrayList<>();
        File file = new File(ctx.getFilesDir(), FILE_NAME);
        if (!file.exists()) return lines;
        try (BufferedReader reader = new BufferedReader(new FileReader(file))) {
            String line;
            while ((line = reader.readLine()) != null) lines.add(line);
        } catch (Exception ignored) {
        }
        return lines;
    }

    /** Последние строки журнала одним текстом (новые внизу). */
    public static synchronized String readTail(Context ctx, int maxLines) {
        List<String> lines = readLines(ctx);
        if (lines.isEmpty()) return "(журнал пуст)";
        int from = Math.max(0, lines.size() - maxLines);
        StringBuilder sb = new StringBuilder();
        for (int i = from; i < lines.size(); i++) {
            sb.append(lines.get(i)).append('\n');
        }
        return sb.toString().trim();
    }

    public static synchronized void clear(Context ctx) {
        try {
            new File(ctx.getFilesDir(), FILE_NAME).delete();
        } catch (Exception ignored) {
        }
    }
}
