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
import android.os.IBinder;
import android.os.VibrationEffect;
import android.os.Vibrator;
import android.util.Log;

import org.vosk.Model;
import org.vosk.Recognizer;
import org.vosk.android.RecognitionListener;
import org.vosk.android.SpeechService;

import java.io.IOException;

/**
 * Foreground-сервис слушателя. Распознавание полностью офлайн (Vosk),
 * аудио никуда не отправляется. Микрофон берётся обычным AudioRecord
 * через Vosk SpeechService: Android может приглушить/отключить захват
 * во время звонка — это ограничение системы, см. README.
 */
public class WakeService extends Service implements RecognitionListener {
    private static final String TAG = "MuseWake";
    private static final String CHANNEL = "muse_wake";
    private static final long COOLDOWN_MS = 5000;

    public static volatile boolean running = false;

    private SpeechService speechService;
    private Model model;
    private long lastTrigger = 0;

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        startForegroundWithNotification();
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

    private void startForegroundWithNotification() {
        NotificationManager nm = getSystemService(NotificationManager.class);
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            nm.createNotificationChannel(new NotificationChannel(
                    CHANNEL, "Muse Wake", NotificationManager.IMPORTANCE_LOW));
        }
        Intent openApp = new Intent(this, MainActivity.class);
        PendingIntent pi = PendingIntent.getActivity(this, 0, openApp,
                PendingIntent.FLAG_IMMUTABLE);
        Notification notification = new Notification.Builder(this, CHANNEL)
                .setContentTitle("Muse Wake слушает")
                .setContentText("Скажи: «Эй, Мус, приём»")
                .setSmallIcon(android.R.drawable.ic_btn_speak_now)
                .setContentIntent(pi)
                .setOngoing(true)
                .build();
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
            startForeground(1, notification,
                    ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE);
        } else {
            startForeground(1, notification);
        }
    }

    private void initRecognizer() {
        try {
            model = new Model(ModelStore.modelDir(this).getAbsolutePath());
            Recognizer recognizer = new Recognizer(model, 16000f,
                    PhraseMatcher.grammarJson());
            speechService = new SpeechService(recognizer, 16000f);
            speechService.startListening(this);
            Log.i(TAG, "Слушатель запущен");
        } catch (IOException e) {
            Log.e(TAG, "Не удалось запустить распознавание", e);
            stopSelf();
        }
    }

    private void onWakePhrase() {
        long now = System.currentTimeMillis();
        if (now - lastTrigger < COOLDOWN_MS) return;
        lastTrigger = now;
        Log.i(TAG, "Срабатывание: эй мус приём");
        confirmFeedback();
        // Системный вызов ассистента по умолчанию (у пользователя это Muse).
        Intent assist = new Intent(Intent.ACTION_ASSIST);
        assist.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        try {
            startActivity(assist);
        } catch (Exception e) {
            Log.e(TAG, "ACTION_ASSIST не сработал", e);
            Intent fallback = new Intent(this, MainActivity.class);
            fallback.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            startActivity(fallback);
        }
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

    @Override
    public void onPartialResult(String hypothesis) {
        if (PhraseMatcher.isWakePhrase(
                PhraseMatcher.extractText(hypothesis, "partial"))) {
            onWakePhrase();
        }
    }

    @Override
    public void onResult(String hypothesis) {
        if (PhraseMatcher.isWakePhrase(
                PhraseMatcher.extractText(hypothesis, "text"))) {
            onWakePhrase();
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
