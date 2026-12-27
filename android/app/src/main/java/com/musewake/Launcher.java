package com.musewake;

import android.Manifest;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.media.AudioManager;
import android.media.ToneGenerator;
import android.os.Build;
import android.os.PowerManager;
import android.os.VibrationEffect;
import android.os.Vibrator;
import android.provider.Settings;

/**
 * Надёжный запуск из фона + диагностика разрешений + сигналы отклика.
 * Общий код для WakeService и тест-кнопок MainActivity, чтобы тест
 * проверял ровно тот же механизм, что и голосовая команда.
 */
public final class Launcher {
    public static final String CHANNEL_ALERT = "muse_wake_alert";
    public static final int NOTIF_LAUNCH = 2;
    public static final int NOTIF_HEARD = 3;

    private Launcher() {}

    // --- Разрешения ---

    public static boolean hasMic(Context ctx) {
        return ctx.checkSelfPermission(Manifest.permission.RECORD_AUDIO)
                == PackageManager.PERMISSION_GRANTED;
    }

    public static boolean hasOverlay(Context ctx) {
        return Settings.canDrawOverlays(ctx);
    }

    public static boolean hasFullScreen(Context ctx) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
            return true;
        }
        NotificationManager nm = ctx.getSystemService(NotificationManager.class);
        return nm != null && nm.canUseFullScreenIntent();
    }

    public static boolean hasBatteryExemption(Context ctx) {
        PowerManager pm = ctx.getSystemService(PowerManager.class);
        return pm != null && pm.isIgnoringBatteryOptimizations(ctx.getPackageName());
    }

    public static boolean hasNotifications(Context ctx) {
        if (Build.VERSION.SDK_INT < 33) return true;
        return ctx.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS)
                == PackageManager.PERMISSION_GRANTED;
    }

    /** Ключевые разрешения для открытия из фона: хоть одно из двух. */
    public static boolean canLaunchFromBackground(Context ctx) {
        return hasOverlay(ctx) || hasFullScreen(ctx);
    }

    public static String permissionSnapshot(Context ctx) {
        return "микрофон=" + yn(hasMic(ctx))
                + " поверх=" + yn(hasOverlay(ctx))
                + " полноэкран=" + yn(hasFullScreen(ctx))
                + " батарея=" + yn(hasBatteryExemption(ctx))
                + " уведомления=" + yn(hasNotifications(ctx));
    }

    private static String yn(boolean v) {
        return v ? "да" : "НЕТ";
    }

    public static void createAlertChannel(Context ctx) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            NotificationManager nm = ctx.getSystemService(NotificationManager.class);
            NotificationChannel alert = new NotificationChannel(
                    CHANNEL_ALERT, "Muse Wake: открытие",
                    NotificationManager.IMPORTANCE_HIGH);
            alert.setDescription("Открытие Muse и приложений по голосовой команде");
            nm.createNotificationChannel(alert);
        }
    }

    // --- Запуск ---

    public static Intent assistIntent() {
        Intent assist = new Intent(Intent.ACTION_ASSIST);
        assist.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        return assist;
    }

    /**
     * Прямой startActivity из фона Android 10+ молча блокирует, если нет
     * exemption. Exemption дают «поверх других приложений» и full-screen
     * intent уведомление. Комбинируем оба пути и пишем в журнал, какой
     * способ использован и какие разрешения были в этот момент.
     *
     * @return описание способа запуска для журнала
     */
    public static String launchReliably(Context ctx, Intent target, String label) {
        createAlertChannel(ctx);
        boolean overlay = hasOverlay(ctx);
        boolean fullScreen = hasFullScreen(ctx);
        DiagLog.log(ctx, "Запуск «" + label + "»: " + permissionSnapshot(ctx));
        boolean directOk = false;
        String directError = null;
        try {
            ctx.startActivity(target);
            directOk = true;
        } catch (Exception e) {
            directError = e.getClass().getSimpleName() + ": " + e.getMessage();
        }
        if (overlay && directOk) {
            DiagLog.log(ctx, "Способ: прямой startActivity + поверх=да (exemption)");
            return "прямой+поверх";
        }
        if (!directOk) {
            DiagLog.log(ctx, "Прямой startActivity упал: " + directError);
        }
        // Full-screen intent: система сама открывает activity поверх всего.
        NotificationManager nm = ctx.getSystemService(NotificationManager.class);
        PendingIntent fullScreenPi = PendingIntent.getActivity(
                ctx, NOTIF_LAUNCH, target,
                PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
        Notification notification = new Notification.Builder(ctx, CHANNEL_ALERT)
                .setContentTitle("Muse Wake")
                .setContentText("Открываю: " + label)
                .setSmallIcon(android.R.drawable.ic_btn_speak_now)
                .setCategory(Notification.CATEGORY_CALL)
                .setPriority(Notification.PRIORITY_HIGH)
                .setFullScreenIntent(fullScreenPi, true)
                .setContentIntent(fullScreenPi)
                .setAutoCancel(true)
                .setTimeoutAfter(10000)
                .build();
        try {
            nm.notify(NOTIF_LAUNCH, notification);
            String method = "прямой + full-screen уведомление (полноэкран="
                    + yn(fullScreen) + ")";
            DiagLog.log(ctx, "Способ: " + method);
            if (!overlay && !fullScreen) {
                DiagLog.log(ctx, "ВНИМАНИЕ: нет ни «поверх», ни полноэкранных — "
                        + "realme может молча заблокировать открытие!");
            }
            return method;
        } catch (Exception e) {
            DiagLog.log(ctx, "Full-screen уведомление упало: "
                    + e.getClass().getSimpleName() + ": " + e.getMessage());
            return "ошибка: " + e.getMessage();
        }
    }

    /** Открыть приложение по пакету; false, если не установлено. */
    public static boolean launchPackage(Context ctx, String pkg) {
        Intent launch = ctx.getPackageManager().getLaunchIntentForPackage(pkg);
        if (launch == null) {
            DiagLog.log(ctx, "Приложение не установлено: " + pkg);
            return false;
        }
        launch.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        launchReliably(ctx, launch, CommandMatcher.nameForPackage(pkg));
        return true;
    }

    public static void launchAssistant(Context ctx) {
        launchReliably(ctx, assistIntent(), "Muse");
    }

    // --- Сигналы отклика: разные на каждое состояние ---

    /** Фраза услышана, жду команду: один короткий сигнал. */
    public static void feedbackHeard(Context ctx) {
        tone(ToneGenerator.TONE_PROP_BEEP, 150);
        vibrate(ctx, new long[]{0, 90});
    }

    /** Команда понята, открываю: двойной сигнал. */
    public static void feedbackUnderstood(Context ctx) {
        tone(ToneGenerator.TONE_PROP_ACK, 200);
        vibrate(ctx, new long[]{0, 90, 70, 90});
    }

    /** Не понял / тишина, открываю Muse: длинный сигнал. */
    public static void feedbackNotUnderstood(Context ctx) {
        tone(ToneGenerator.TONE_PROP_NACK, 250);
        vibrate(ctx, new long[]{0, 300});
    }

    private static void tone(int type, int ms) {
        try {
            ToneGenerator tone = new ToneGenerator(
                    AudioManager.STREAM_NOTIFICATION, 80);
            tone.startTone(type, ms);
        } catch (Exception ignored) {
        }
    }

    private static void vibrate(Context ctx, long[] pattern) {
        try {
            Vibrator vibrator = ctx.getSystemService(Vibrator.class);
            if (vibrator != null) {
                vibrator.vibrate(VibrationEffect.createWaveform(pattern, -1));
            }
        } catch (Exception ignored) {
        }
    }
}
