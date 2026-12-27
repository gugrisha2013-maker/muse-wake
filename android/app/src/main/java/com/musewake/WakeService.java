package com.musewake;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.media.AudioManager;
import android.media.ToneGenerator;
import android.os.Build;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.os.VibrationEffect;
import android.os.Vibrator;
import android.provider.Settings;
import android.util.Log;

import org.vosk.Model;
import org.vosk.Recognizer;
import org.vosk.android.RecognitionListener;
import org.vosk.android.SpeechService;

import java.io.IOException;

/**
 * Foreground-сервис слушателя. Распознавание полностью офлайн (Vosk),
 * аудио никуда не отправляется.
 *
 * v2: голый startActivity(ACTION_ASSIST) из фона Android/realme молча
 * блокирует (background activity launch), поэтому запуск идёт через
 * full-screen intent уведомление и/или разрешение «поверх других
 * приложений» (exemption от BAL). После фразы — окно команд ~6 секунд,
 * затем микрофон ставится на паузу, чтобы не мешать диктовке в Muse.
 */
public class WakeService extends Service implements RecognitionListener {
    private static final String TAG = "MuseWake";
    private static final String CHANNEL = "muse_wake";
    private static final String CHANNEL_ALERT = "muse_wake_alert";
    private static final long COOLDOWN_MS = 5000;
    private static final long COMMAND_WINDOW_MS = 6000;
    private static final long MIC_PAUSE_MS = 60000;
    private static final int NOTIF_FOREGROUND = 1;
    private static final int NOTIF_LAUNCH = 2;

    public static final String ACTION_RESUME = "com.musewake.RESUME";

    private enum State { WAKE, COMMAND, PAUSED }

    public static volatile boolean running = false;

    private final Handler handler = new Handler(Looper.getMainLooper());
    private SpeechService speechService;
    private Recognizer recognizer;
    private Model model;
    private State state = State.WAKE;
    private long lastTrigger = 0;

    private final Runnable commandTimeout = () -> {
        if (state == State.COMMAND) {
            Log.i(TAG, "Окно команд: тишина/таймаут, открываю Muse");
            openAssistant();
        }
    };
    private final Runnable resumeRunnable = this::resumeListening;

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        startForegroundWithNotification("Скажи: «Эй, Мус, приём»", false);
        if (intent != null && ACTION_RESUME.equals(intent.getAction())) {
            resumeListening();
            return START_STICKY;
        }
        if (!ModelStore.isReady(this)) {
            Log.w(TAG, "Модель ещё не скачана, сервис остановлен");
            stopSelf();
            return START_NOT_STICKY;
        }
        if (speechService == null) {
            new Thread(this::initRecognizer, "muse-wake-init").start();
        }
        running = true;
        return START_STICKY;
    }

    private void createChannels() {
        NotificationManager nm = getSystemService(NotificationManager.class);
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            nm.createNotificationChannel(new NotificationChannel(
                    CHANNEL, "Muse Wake", NotificationManager.IMPORTANCE_LOW));
            NotificationChannel alert = new NotificationChannel(
                    CHANNEL_ALERT, "Muse Wake: открытие",
                    NotificationManager.IMPORTANCE_HIGH);
            alert.setDescription("Открытие Muse и приложений по голосовой команде");
            nm.createNotificationChannel(alert);
        }
    }

    private void startForegroundWithNotification(String text, boolean paused) {
        createChannels();
        Intent openApp = new Intent(this, MainActivity.class);
        PendingIntent pi = PendingIntent.getActivity(this, 0, openApp,
                PendingIntent.FLAG_IMMUTABLE);
        Notification.Builder builder = new Notification.Builder(this, CHANNEL)
                .setContentTitle(paused ? "Muse Wake на паузе" : "Muse Wake слушает")
                .setContentText(text)
                .setSmallIcon(android.R.drawable.ic_btn_speak_now)
                .setContentIntent(pi)
                .setOngoing(true);
        if (paused) {
            Intent resume = new Intent(this, WakeService.class);
            resume.setAction(ACTION_RESUME);
            PendingIntent resumePi = PendingIntent.getService(this, 3, resume,
                    PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
            builder.addAction(new Notification.Action.Builder(
                    null, "Слушать снова", resumePi).build());
        }
        Notification notification = builder.build();
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
            startForeground(NOTIF_FOREGROUND, notification,
                    ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE);
        } else {
            startForeground(NOTIF_FOREGROUND, notification);
        }
    }

    private void updateNotification(String text, boolean paused) {
        // startForeground с тем же id обновляет уведомление сервиса.
        startForegroundWithNotification(text, paused);
    }

    private void initRecognizer() {
        try {
            model = new Model(ModelStore.modelDir(this).getAbsolutePath());
            recognizer = new Recognizer(model, 16000f,
                    PhraseMatcher.grammarJson());
            speechService = new SpeechService(recognizer, 16000f);
            handler.post(() -> {
                if (state != State.PAUSED) speechService.startListening(this);
            });
            Log.i(TAG, "Слушатель запущен");
        } catch (IOException e) {
            Log.e(TAG, "Не удалось запустить распознавание", e);
            stopSelf();
        }
    }

    // --- Срабатывание и окно команд ---

    private void onWakePhrase() {
        long now = System.currentTimeMillis();
        if (state != State.WAKE || now - lastTrigger < COOLDOWN_MS) return;
        lastTrigger = now;
        Log.i(TAG, "Срабатывание: эй мус приём, окно команд");
        confirmFeedback();
        state = State.COMMAND;
        if (recognizer != null) {
            recognizer.setGrammar(CommandMatcher.grammarJson());
            recognizer.reset();
        }
        updateNotification("Слушаю команду: «открой ютюб»…", false);
        handler.removeCallbacks(commandTimeout);
        handler.postDelayed(commandTimeout, COMMAND_WINDOW_MS);
    }

    private void onCommandText(String text, boolean isFinal) {
        String pkg = CommandMatcher.matchPackage(text);
        if (pkg != null) {
            Log.i(TAG, "Команда: " + text + " -> " + pkg);
            handler.removeCallbacks(commandTimeout);
            openPackage(pkg);
        } else if (isFinal) {
            String norm = PhraseMatcher.normalize(text);
            if (!norm.isEmpty() && !norm.equals("[unk]")) {
                Log.i(TAG, "Неизвестная команда «" + text + "», открываю Muse");
                handler.removeCallbacks(commandTimeout);
                openAssistant();
            }
            // [unk]/пусто: ждём дальше до таймаута окна.
        }
    }

    // --- Запуск приложений надёжно из фона ---

    private void openAssistant() {
        Intent assist = new Intent(Intent.ACTION_ASSIST);
        assist.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        launchReliably(assist, "Muse");
        pauseMicrophone();
    }

    private void openPackage(String pkg) {
        Intent launch = getPackageManager().getLaunchIntentForPackage(pkg);
        if (launch == null) {
            Log.w(TAG, "Приложение не установлено: " + pkg + ", открываю Muse");
            openAssistant();
            return;
        }
        launch.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        launchReliably(launch, CommandMatcher.nameForPackage(pkg));
        pauseMicrophone();
    }

    /**
     * Прямой startActivity из фона Android 10+ блокирует, если нет
     * exemption. Exemption дают: разрешение «поверх других приложений»
     * и full-screen intent уведомление. Комбинируем оба пути.
     */
    private void launchReliably(Intent target, String label) {
        boolean overlay = Settings.canDrawOverlays(this);
        boolean directOk = false;
        try {
            startActivity(target);
            directOk = true;
            Log.i(TAG, "startActivity(" + label + ") вызван, overlay=" + overlay);
        } catch (Exception e) {
            Log.e(TAG, "startActivity(" + label + ") упал", e);
        }
        if (overlay && directOk) return; // exemption есть, этого достаточно

        // Full-screen intent: система сама открывает activity поверх всего.
        NotificationManager nm = getSystemService(NotificationManager.class);
        boolean canFullScreen = true;
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
            canFullScreen = nm.canUseFullScreenIntent();
        }
        PendingIntent fullScreenPi = PendingIntent.getActivity(
                this, NOTIF_LAUNCH, target,
                PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
        Notification notification = new Notification.Builder(this, CHANNEL_ALERT)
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
            Log.i(TAG, "Full-screen intent уведомление показано, canUse="
                    + canFullScreen);
        } catch (Exception e) {
            Log.e(TAG, "Не удалось показать full-screen уведомление", e);
        }
    }

    // --- Пауза микрофона ---

    private void pauseMicrophone() {
        state = State.PAUSED;
        handler.removeCallbacks(commandTimeout);
        if (speechService != null) {
            // stop() останавливает поток захвата — микрофон освобождается
            // для диктовки в Muse/другом приложении.
            speechService.stop();
        }
        updateNotification("Пауза микрофона на минуту, чтобы не мешать диктовке", true);
        handler.removeCallbacks(resumeRunnable);
        handler.postDelayed(resumeRunnable, MIC_PAUSE_MS);
        Log.i(TAG, "Микрофон на паузе " + (MIC_PAUSE_MS / 1000) + " c");
    }

    private void resumeListening() {
        handler.removeCallbacks(resumeRunnable);
        if (speechService == null) return;
        state = State.WAKE;
        if (recognizer != null) {
            recognizer.setGrammar(PhraseMatcher.grammarJson());
            recognizer.reset();
        }
        speechService.startListening(this);
        updateNotification("Скажи: «Эй, Мус, приём»", false);
        Log.i(TAG, "Слушатель возобновлён");
    }

    private void confirmFeedback() {
        try {
            ToneGenerator tone = new ToneGenerator(
                    AudioManager.STREAM_NOTIFICATION, 80);
            tone.startTone(ToneGenerator.TONE_PROP_BEEP, 150);
        } catch (Exception ignored) {
        }
        try {
            Vibrator vibrator = getSystemService(Vibrator.class);
            if (vibrator != null) {
                vibrator.vibrate(VibrationEffect.createOneShot(
                        120, VibrationEffect.DEFAULT_AMPLITUDE));
            }
        } catch (Exception ignored) {
        }
    }

    // --- RecognitionListener ---

    @Override
    public void onPartialResult(String hypothesis) {
        String text = PhraseMatcher.extractText(hypothesis, "partial");
        if (state == State.WAKE) {
            if (PhraseMatcher.isWakePhrase(text)) onWakePhrase();
        } else if (state == State.COMMAND) {
            onCommandText(text, false);
        }
    }

    @Override
    public void onResult(String hypothesis) {
        String text = PhraseMatcher.extractText(hypothesis, "text");
        if (state == State.WAKE) {
            if (PhraseMatcher.isWakePhrase(text)) onWakePhrase();
        } else if (state == State.COMMAND) {
            onCommandText(text, true);
        }
    }

    @Override
    public void onFinalResult(String hypothesis) {
        onResult(hypothesis);
    }

    @Override
    public void onError(Exception exception) {
        Log.e(TAG, "Ошибка распознавания", exception);
    }

    @Override
    public void onTimeout() {
        // Vosk SpeechService сам перезапускает прослушивание.
    }

    @Override
    public void onDestroy() {
        running = false;
        handler.removeCallbacks(commandTimeout);
        handler.removeCallbacks(resumeRunnable);
        if (speechService != null) {
            speechService.stop();
            speechService.shutdown();
            speechService = null;
        }
        if (model != null) {
            model.close();
            model = null;
        }
        super.onDestroy();
    }
}
