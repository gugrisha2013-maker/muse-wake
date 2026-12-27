package com.musewake;

import android.content.Context;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.net.URL;
import java.util.zip.ZipEntry;
import java.util.zip.ZipInputStream;

/** Модель Vosk: скачивается при первом запуске с официального источника. */
public final class ModelStore {
    public static final String MODEL_NAME = "vosk-model-small-ru-0.22";
    public static final String MODEL_URL =
            "https://alphacephei.com/vosk/models/vosk-model-small-ru-0.22.zip";

    private ModelStore() {}

    public static File modelDir(Context ctx) {
        return new File(ctx.getFilesDir(), MODEL_NAME);
    }

    public static boolean isReady(Context ctx) {
        return new File(modelDir(ctx), "am").isDirectory();
    }

    public interface Progress {
        void onProgress(String text);
    }

    /** Блокирующая загрузка+распаковка (~45 МБ). Вызывать из фонового потока. */
    public static void download(Context ctx, Progress progress) throws Exception {
        File zip = new File(ctx.getFilesDir(), MODEL_NAME + ".zip");
        progress.onProgress("Скачиваю модель распознавания (~45 МБ)…");
        try (InputStream in = new URL(MODEL_URL).openStream();
             FileOutputStream out = new FileOutputStream(zip)) {
            byte[] buf = new byte[64 * 1024];
            long total = 0;
            int n;
            while ((n = in.read(buf)) > 0) {
                out.write(buf, 0, n);
                total += n;
                if (total % (5 * 1024 * 1024) < buf.length) {
                    progress.onProgress("Скачано " + (total / 1024 / 1024) + " МБ…");
                }
            }
        }
        progress.onProgress("Распаковываю модель…");
        File base = ctx.getFilesDir();
        try (ZipInputStream zis = new ZipInputStream(new FileInputStream(zip))) {
            ZipEntry entry;
            byte[] buf = new byte[64 * 1024];
            while ((entry = zis.getNextEntry()) != null) {
                File outFile = new File(base, entry.getName());
                // Защита от zip-slip.
                if (!outFile.getCanonicalPath().startsWith(base.getCanonicalPath())) {
                    continue;
                }
                if (entry.isDirectory()) {
                    outFile.mkdirs();
                } else {
                    outFile.getParentFile().mkdirs();
                    try (FileOutputStream out = new FileOutputStream(outFile)) {
                        int n;
                        while ((n = zis.read(buf)) > 0) out.write(buf, 0, n);
                    }
                }
            }
        }
        zip.delete();
    }
}
