package com.musewake;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.graphics.Color;
import android.graphics.PixelFormat;
import android.graphics.drawable.GradientDrawable;
import android.os.Build;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.provider.Settings;
import android.view.Gravity;
import android.view.WindowManager;
import android.widget.TextView;

import org.vosk.Model;
import org.vosk.Recognizer;
import org.vosk.android.RecognitionListener;
import org.vosk.android.SpeechService;

import java.io.IOException;

/**
 * Foreground-сервис слушателя. Распознавание полностью офлайн (Vosk),
 * аудио никуда не отправляется.
 *
 * v3: один распознаватель с единой грамматикой «фраза / фраза+команда /
 * команда» — команда одной связкой больше не теряется при переключении
 * грамматик. После фразы без команды — окно команд ~6 секунд с видимым
 * откликом: overlay-пузырь «Слушаю команду…» (если дано «поверх других
 * приложений») или уведомление высокой важности. Разные сигналы на
 * «услышал / понял / не понял». Все события — в DiagLog для скрина.
 * После открытия микрофон на паузе 60 секунд, чтобы не мешать диктовке.
 */
public class WakeService extends Service implements RecognitionListener {
    private static final String CHANNEL = "muse_wake";
    private static final long COMMAND_WINDOW_MS = 6000;
    private static final long PENDING_WAKE_MS = 1400;
    private static final long MIC_PAUSE_MS = 60000;
    private static final int NOTIF_FOREGROUND = 1;

    public static final String ACTION_RESUME = "com.musewake.RESUME";

    private enum State { WAKE, PENDING_WAKE, COMMAND, PAUSED }

    public static volatile boolean running = false;

    private final Handler handler = new Handler(Looper.getMainLooper());
    private SpeechService speechService;
    private Recognizer recognizer;
    private Model model;
    private State state = State.WAKE;
    private String lastPartialLogged = "";
    private TextView bubble;

    private final Runnable pendingTimeout = () -> {
        if (state == State.PENDING_WAKE) {
            DiagLog.log(this, "Фраза без команды одной связкой — окно команд");
            enterCommandWindow();
        }
    };
    private final Runnable commandTimeout = () -> {
        if (state == State.COMMAND) {
            DiagLog.log(this, "Окно команд: тишина/таймаут — открываю Muse");
            openAssistantNotUnderstood();
        }
    };
    private final Runnable resumeRunnable = this::resumeListening;

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        startForegroundWithNotification(listeningText(), false);
        if (intent != null && ACTION_RESUME.equals(intent.getAction())) {
            resumeListening();
            return START_STICKY;
        }
        if (!ModelStore.isReady(this)) {
            DiagLog.log(this, "Модель ещё не скачана, сервис остановлен");
            stopSelf();
            return START_NOT_STICKY;
        }
        if (speechService == null) {
            DiagLog.log(this, "Сервис запущен. " + Launcher.permissionSnapshot(this));
            if (!Launcher.canLaunchFromBackground(this)) {
                DiagLog.log(this, "ВНИМАНИЕ: нет разрешений для открытия из фона "
                        + "(поверх/полноэкранные) — открытие может молча блокироваться");
            }
            new Thread(this::initRecognizer, "muse-wake-init").start();
        }
        running = true;
        return START_STICKY;
    }

    private String listeningText() {
        if (!Launcher.canLaunchFromBackground(this)) {
            return "⚠ Нет разрешений для открытия из фона — открой приложение";
        }
        return "Скажи: «Эй, Мус, приём»";
    }

    private void createChannels() {
        NotificationManager nm = getSystemService(NotificationManager.class);
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            nm.createNotificationChannel(new NotificationChannel(
                    CHANNEL, "Muse Wake", NotificationManager.IMPORTANCE_LOW));
        }
        Launcher.createAlertChannel(this);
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
        startForegroundWithNotification(text, paused);
    }

    private void initRecognizer() {
        try {
            model = new Model(ModelStore.modelDir(this).getAbsolutePath());
            // Одна грамматика на всё: фраза, фраза+команда, голые команды.
            recognizer = new Recognizer(model, 16000f,
                    CommandMatcher.unifiedGrammarJson());
            speechService = new SpeechService(recognizer, 16000f);
            handler.post(() -> {
                if (state != State.PAUSED) speechService.startListening(this);
            });
            DiagLog.log(this, "Слушатель запущен, единая грамматика ("
                    + CommandMatcher.grammarPhrases().size() + " фраз)");
        } catch (IOException e) {
            DiagLog.log(this, "Не удалось запустить распознавание: " + e);
            stopSelf();
        }
    }

    // --- Распознавание и состояния ---

    private void handleText(String text, boolean isFinal) {
        String clean = CommandMatcher.clean(text);
        if (clean.isEmpty()) return;
        if (isFinal) {
            DiagLog.log(this, "Распознано (final): «" + text + "»");
            lastPartialLogged = "";
        } else if (!clean.equals(lastPartialLogged)) {
            DiagLog.log(this, "Распознано (partial): «" + text + "»");
            lastPartialLogged = clean;
        }
        CommandMatcher.Match match = CommandMatcher.match(text);
        switch (state) {
            case WAKE:
            case PENDING_WAKE:
                handleWakeState(text, isFinal, match);
                break;
            case COMMAND:
                handleCommandState(text, isFinal, match);
                break;
            default:
                break;
        }
    }

    private void handleWakeState(String text, boolean isFinal,
                                 CommandMatcher.Match match) {
        if (match.kind == CommandMatcher.Kind.WAKE_COMMAND) {
            handler.removeCallbacks(pendingTimeout);
            DiagLog.log(this, "Понял одной связкой: «" + match.matchedPhrase
                    + "» -> " + match.pkg);
            Launcher.feedbackUnderstood(this);
            openPackage(match.pkg);
            return;
        }
        if (match.kind == CommandMatcher.Kind.WAKE_ONLY) {
            if (isFinal) {
                // Высказывание закончилось только фразой — окно команд.
                handler.removeCallbacks(pendingTimeout);
                if (state == State.WAKE) Launcher.feedbackHeard(this);
                DiagLog.log(this, "Фраза услышана, команды в той же фразе нет");
                enterCommandWindow();
            } else {
                // Partial: команда может ещё договориться одной связкой.
                if (state == State.WAKE) {
                    state = State.PENDING_WAKE;
                    Launcher.feedbackHeard(this);
                    DiagLog.log(this, "Фраза услышана (partial), жду возможную "
                            + "команду одной связкой…");
                }
                handler.removeCallbacks(pendingTimeout);
                handler.postDelayed(pendingTimeout, PENDING_WAKE_MS);
            }
            return;
        }
        if (match.kind == CommandMatcher.Kind.BARE_COMMAND && isFinal) {
            DiagLog.log(this, "Команда без фразы активации — игнор: «"
                    + match.matchedPhrase + "»");
        }
    }

    private void handleCommandState(String text, boolean isFinal,
                                    CommandMatcher.Match match) {
        if (match.kind == CommandMatcher.Kind.WAKE_COMMAND
                || match.kind == CommandMatcher.Kind.BARE_COMMAND) {
            handler.removeCallbacks(commandTimeout);
            DiagLog.log(this, "Команда понята: «" + match.matchedPhrase
                    + "» -> " + match.pkg);
            Launcher.feedbackUnderstood(this);
            openPackage(match.pkg);
            return;
        }
        if (match.kind == CommandMatcher.Kind.WAKE_ONLY && isFinal) {
            DiagLog.log(this, "Снова фраза в окне команд — окно продлено");
            handler.removeCallbacks(commandTimeout);
            handler.postDelayed(commandTimeout, COMMAND_WINDOW_MS);
            return;
        }
        if (isFinal && match.kind == CommandMatcher.Kind.NONE) {
            handler.removeCallbacks(commandTimeout);
            DiagLog.log(this, "Не понял команду «" + text + "» — открываю Muse");
            openAssistantNotUnderstood();
        }
    }

    private void enterCommandWindow() {
        state = State.COMMAND;
        showHeardFeedback();
        updateNotification("Слушаю команду: «открой ютюб»…", false);
        handler.removeCallbacks(commandTimeout);
        handler.postDelayed(commandTimeout, COMMAND_WINDOW_MS);
    }

    // --- Открытие ---

    private void openPackage(String pkg) {
        showBubble("Открываю: " + CommandMatcher.nameForPackage(pkg));
        cancelHeardNotification();
        if (!Launcher.launchPackage(this, pkg)) {
            DiagLog.log(this, "Приложение не установлено, открываю Muse вместо него");
            Launcher.launchAssistant(this);
        }
        pauseMicrophone();
    }

    private void openAssistantNotUnderstood() {
        Launcher.feedbackNotUnderstood(this);
        showBubble("Не понял — открываю Muse");
        cancelHeardNotification();
        Launcher.launchAssistant(this);
        pauseMicrophone();
    }

    // --- Видимый отклик «услышал»: пузырь или уведомление ---

    private void showHeardFeedback() {
        if (Settings.canDrawOverlays(this)) {
            showBubble("Слушаю команду…");
        } else {
            // Без «поверх» — уведомление высокой важности с кнопкой Muse.
            NotificationManager nm = getSystemService(NotificationManager.class);
            PendingIntent assistPi = PendingIntent.getActivity(
                    this, Launcher.NOTIF_HEARD, Launcher.assistIntent(),
                    PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
            Notification notification =
                    new Notification.Builder(this, Launcher.CHANNEL_ALERT)
                            .setContentTitle("Muse Wake: услышал!")
                            .setContentText("Скажи команду: «открой ютюб»…")
                            .setSmallIcon(android.R.drawable.ic_btn_speak_now)
                            .setPriority(Notification.PRIORITY_HIGH)
                            .setContentIntent(assistPi)
                            .addAction(new Notification.Action.Builder(
                                    null, "Открыть Muse", assistPi).build())
                            .setAutoCancel(true)
                            .setTimeoutAfter(COMMAND_WINDOW_MS + 2000)
                            .build();
            try {
                nm.notify(Launcher.NOTIF_HEARD, notification);
                DiagLog.log(this, "Отклик: уведомление «Услышал!» (нет разрешения поверх)");
            } catch (Exception e) {
                DiagLog.log(this, "Уведомление «Услышал» упало: " + e);
            }
        }
    }

    private void cancelHeardNotification() {
        NotificationManager nm = getSystemService(NotificationManager.class);
        if (nm != null) nm.cancel(Launcher.NOTIF_HEARD);
    }

    private void showBubble(String text) {
        if (!Settings.canDrawOverlays(this)) return;
        handler.post(() -> {
            try {
                WindowManager wm = getSystemService(WindowManager.class);
                if (bubble == null) {
                    bubble = new TextView(this);
                    bubble.setTextColor(Color.WHITE);
                    bubble.setTextSize(17);
                    int padH = dp(18), padV = dp(10);
                    bubble.setPadding(padH, padV, padH, padV);
                    GradientDrawable bg = new GradientDrawable();
                    bg.setColor(0xE6222222);
                    bg.setCornerRadius(dp(24));
                    bubble.setBackground(bg);
                    WindowManager.LayoutParams params =
                            new WindowManager.LayoutParams(
                                    WindowManager.LayoutParams.WRAP_CONTENT,
                                    WindowManager.LayoutParams.WRAP_CONTENT,
                                    WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
                                    WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE
                                            | WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE,
                                    PixelFormat.TRANSLUCENT);
                    params.gravity = Gravity.TOP | Gravity.CENTER_HORIZONTAL;
                    params.y = dp(48);
                    wm.addView(bubble, params);
                    DiagLog.log(this, "Отклик: overlay-пузырь «" + text + "»");
                }
                bubble.setText(text);
            } catch (Exception e) {
                DiagLog.log(this, "Overlay-пузырь не показался: " + e);
                bubble = null;
            }
        });
    }

    private void hideBubble() {
        handler.post(() -> {
            if (bubble != null) {
                try {
                    getSystemService(WindowManager.class).removeView(bubble);
                } catch (Exception ignored) {
                }
                bubble = null;
            }
        });
    }

    private int dp(int value) {
        return (int) (value * getResources().getDisplayMetrics().density);
    }

    // --- Пауза микрофона ---

    private void pauseMicrophone() {
        state = State.PAUSED;
        handler.removeCallbacks(commandTimeout);
        handler.removeCallbacks(pendingTimeout);
        handler.postDelayed(this::hideBubble, 1500);
        if (speechService != null) {
            // stop() останавливает захват — микрофон свободен для диктовки.
            speechService.stop();
        }
        updateNotification("Пауза микрофона на минуту, чтобы не мешать диктовке", true);
        handler.removeCallbacks(resumeRunnable);
        handler.postDelayed(resumeRunnable, MIC_PAUSE_MS);
        DiagLog.log(this, "Микрофон на паузе " + (MIC_PAUSE_MS / 1000) + " c");
    }

    private void resumeListening() {
        handler.removeCallbacks(resumeRunnable);
        if (speechService == null) return;
        state = State.WAKE;
        lastPartialLogged = "";
        if (recognizer != null) recognizer.reset();
        speechService.startListening(this);
        updateNotification(listeningText(), false);
        DiagLog.log(this, "Слушатель возобновлён");
    }

    // --- RecognitionListener ---

    @Override
    public void onPartialResult(String hypothesis) {
        handleText(PhraseMatcher.extractText(hypothesis, "partial"), false);
    }

    @Override
    public void onResult(String hypothesis) {
        handleText(PhraseMatcher.extractText(hypothesis, "text"), true);
    }

    @Override
    public void onFinalResult(String hypothesis) {
        onResult(hypothesis);
    }

    @Override
    public void onError(Exception exception) {
        DiagLog.log(this, "Ошибка распознавания: " + exception);
    }

    @Override
    public void onTimeout() {
        // Vosk SpeechService сам перезапускает прослушивание.
    }

    @Override
    public void onDestroy() {
        running = false;
        handler.removeCallbacks(commandTimeout);
        handler.removeCallbacks(pendingTimeout);
        handler.removeCallbacks(resumeRunnable);
        hideBubble();
        cancelHeardNotification();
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
