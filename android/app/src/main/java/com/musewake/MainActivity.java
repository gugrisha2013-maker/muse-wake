package com.musewake;

import android.Manifest;
import android.app.Activity;
import android.app.NotificationManager;
import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.graphics.Typeface;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.provider.Settings;
import android.widget.Button;
import android.widget.CheckBox;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

public class MainActivity extends Activity {
    public static final String PREFS = "muse_wake";
    public static final String PREF_ENABLED = "enabled";
    public static final String PREF_AUTOSTART = "autostart";

    private final Handler handler = new Handler(Looper.getMainLooper());
    private TextView status;
    private TextView warning;
    private TextView journal;
    private Button toggleButton;
    private Button micButton;
    private Button overlayButton;
    private Button fullScreenButton;
    private Button batteryButton;
    private Button notificationsButton;
    private SharedPreferences prefs;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        prefs = getSharedPreferences(PREFS, MODE_PRIVATE);

        LinearLayout layout = new LinearLayout(this);
        layout.setOrientation(LinearLayout.VERTICAL);
        int pad = (int) (20 * getResources().getDisplayMetrics().density);
        layout.setPadding(pad, pad, pad, pad);

        TextView title = new TextView(this);
        title.setText("Muse Wake v0.3");
        title.setTextSize(26);
        layout.addView(title);

        TextView hint = new TextView(this);
        hint.setText("Скажи одной связкой: «Эй, Мус, приём, вруби ютюб» — или "
                + "сначала «Эй, Мус, приём», а следом команду: «открой ютюб», "
                + "«вруби дискорд», «открой телеграм» и т.п. Без команды "
                + "откроется Muse (ассистент по умолчанию) для диктовки. "
                + "Сигналы: один короткий — услышал, двойной — понял и открываю, "
                + "длинный — не понял, открываю Muse. "
                + "Распознавание офлайн, аудио никуда не уходит.");
        layout.addView(hint);

        status = new TextView(this);
        status.setTextSize(17);
        layout.addView(status);

        warning = new TextView(this);
        warning.setTextColor(Color.rgb(190, 30, 30));
        warning.setTextSize(16);
        layout.addView(warning);

        toggleButton = new Button(this);
        toggleButton.setOnClickListener(v -> onToggle());
        layout.addView(toggleButton);

        TextView permTitle = new TextView(this);
        permTitle.setText("Разрешения (нужны все, особенно «поверх»):");
        permTitle.setTextSize(17);
        layout.addView(permTitle);

        micButton = new Button(this);
        micButton.setOnClickListener(v -> requestMic());
        layout.addView(micButton);

        overlayButton = new Button(this);
        overlayButton.setOnClickListener(v -> requestOverlayPermission());
        layout.addView(overlayButton);

        fullScreenButton = new Button(this);
        fullScreenButton.setOnClickListener(v -> requestFullScreenPermission());
        layout.addView(fullScreenButton);

        batteryButton = new Button(this);
        batteryButton.setOnClickListener(v -> requestBatteryExemption());
        layout.addView(batteryButton);

        notificationsButton = new Button(this);
        notificationsButton.setOnClickListener(v -> requestNotifications());
        layout.addView(notificationsButton);

        TextView testTitle = new TextView(this);
        testTitle.setText("Тест открытия из фона (без голоса):");
        testTitle.setTextSize(17);
        layout.addView(testTitle);

        Button testYoutube = new Button(this);
        testYoutube.setText("Тест: открыть YouTube из фона (через 5 сек)");
        testYoutube.setOnClickListener(v -> scheduleTest(
                "com.google.android.youtube", "YouTube"));
        layout.addView(testYoutube);

        Button testClaude = new Button(this);
        testClaude.setText("Тест: открыть Muse из фона (через 5 сек)");
        testClaude.setOnClickListener(v -> scheduleTest(null, "Muse"));
        layout.addView(testClaude);

        TextView testHint = new TextView(this);
        testHint.setText("Нажми тест и сразу сверни приложение (кнопка «домой»). "
                + "Через 5 секунд должно открыться приложение. Если не открылось — "
                + "пришли скрин журнала ниже и статусов разрешений выше.");
        layout.addView(testHint);

        CheckBox autostart = new CheckBox(this);
        autostart.setText("Запускать слушатель после перезагрузки телефона");
        autostart.setChecked(prefs.getBoolean(PREF_AUTOSTART, false));
        autostart.setOnCheckedChangeListener((v, checked) ->
                prefs.edit().putBoolean(PREF_AUTOSTART, checked).apply());
        layout.addView(autostart);

        TextView note = new TextView(this);
        note.setText("На realme ещё включи для приложения автозапуск и батарею "
                + "«без ограничений» в настройках телефона, иначе система "
                + "может убивать слушатель. Выключение: кнопка выше или "
                + "остановка приложения в настройках.");
        layout.addView(note);

        TextView journalTitle = new TextView(this);
        journalTitle.setText("Журнал диагностики (последние события):");
        journalTitle.setTextSize(17);
        layout.addView(journalTitle);

        Button refreshJournal = new Button(this);
        refreshJournal.setText("Обновить журнал");
        refreshJournal.setOnClickListener(v -> refresh());
        layout.addView(refreshJournal);

        Button clearJournal = new Button(this);
        clearJournal.setText("Очистить журнал");
        clearJournal.setOnClickListener(v -> {
            DiagLog.clear(this);
            DiagLog.log(this, "Журнал очищен вручную");
            refresh();
        });
        layout.addView(clearJournal);

        journal = new TextView(this);
        journal.setTypeface(Typeface.MONOSPACE);
        journal.setTextSize(12);
        journal.setTextIsSelectable(true);
        layout.addView(journal);

        ScrollView scroll = new ScrollView(this);
        scroll.addView(layout);
        setContentView(scroll);
        requestPermissionsIfNeeded();
        refresh();
    }

    @Override
    protected void onResume() {
        super.onResume();
        refresh();
    }

    private void refresh() {
        boolean mic = Launcher.hasMic(this);
        boolean overlay = Launcher.hasOverlay(this);
        boolean fullScreen = Launcher.hasFullScreen(this);
        boolean battery = Launcher.hasBatteryExemption(this);
        boolean notifications = Launcher.hasNotifications(this);

        micButton.setText(mark(mic) + " Микрофон: " + (mic ? "разрешён" : "НЕ разрешён — нажми"));
        overlayButton.setText(mark(overlay) + " Поверх других приложений: "
                + (overlay ? "разрешено" : "НЕ разрешено — нажми (главное для открытия!)"));
        fullScreenButton.setText(mark(fullScreen) + " Полноэкранные уведомления: "
                + (fullScreen ? "разрешено" : "НЕ разрешено — нажми (запасной путь)"));
        batteryButton.setText(mark(battery) + " Батарея без оптимизации: "
                + (battery ? "да" : "нет — нажми"));
        notificationsButton.setText(mark(notifications) + " Уведомления: "
                + (notifications ? "разрешены" : "НЕ разрешены — нажми"));

        boolean enabled = prefs.getBoolean(PREF_ENABLED, false);
        if (!ModelStore.isReady(this)) {
            status.setText("Модель распознавания ещё не скачана (~45 МБ, "
                    + "нужен интернет один раз).");
            toggleButton.setText("Скачать модель и включить");
        } else if (enabled && WakeService.running) {
            status.setText("Слушатель включён. Скажи: «Эй, Мус, приём, вруби ютюб».");
            toggleButton.setText("Выключить слушатель");
        } else {
            status.setText("Слушатель выключен.");
            toggleButton.setText("Включить слушатель");
        }

        StringBuilder warn = new StringBuilder();
        if (enabled && !mic) {
            warn.append("⚠ Слушатель включён, но нет разрешения микрофона!\n");
        }
        if (enabled && !overlay && !fullScreen) {
            warn.append("⚠ Слушатель включён, но нет ни «поверх других приложений», "
                    + "ни полноэкранных уведомлений — realme будет молча блокировать "
                    + "открытие Muse/приложений. Разреши хотя бы «поверх».\n");
        } else if (enabled && !overlay) {
            warn.append("⚠ Нет «поверх других приложений» — открытие пойдёт только "
                    + "через полноэкранное уведомление, на realme это может не сработать. "
                    + "Лучше разреши «поверх».\n");
        }
        warning.setText(warn.toString().trim());

        journal.setText(DiagLog.readTail(this, 60));
    }

    private String mark(boolean ok) {
        return ok ? "✓" : "✗";
    }

    // --- Тест открытия из фона ---

    private void scheduleTest(String pkg, String label) {
        DiagLog.log(this, "ТЕСТ: через 5 сек открываю " + label
                + " (тот же механизм, что голос). " + Launcher.permissionSnapshot(this));
        Toast.makeText(this, "Сверни приложение! Через 5 сек открою " + label,
                Toast.LENGTH_LONG).show();
        handler.postDelayed(() -> {
            DiagLog.log(this, "ТЕСТ: запускаю " + label + " сейчас");
            if (pkg == null) {
                Launcher.launchAssistant(this);
            } else if (!Launcher.launchPackage(this, pkg)) {
                DiagLog.log(this, "ТЕСТ: " + label + " не установлен");
            }
            refresh();
        }, 5000);
        refresh();
    }

    // --- Слушатель вкл/выкл ---

    private void onToggle() {
        boolean enabled = prefs.getBoolean(PREF_ENABLED, false);
        if (enabled && WakeService.running) {
            prefs.edit().putBoolean(PREF_ENABLED, false).apply();
            stopService(new Intent(this, WakeService.class));
            DiagLog.log(this, "Слушатель выключен вручную");
            refresh();
            return;
        }
        if (!Launcher.hasMic(this)) {
            requestMic();
            Toast.makeText(this, "Сначала разреши микрофон",
                    Toast.LENGTH_LONG).show();
            return;
        }
        prefs.edit().putBoolean(PREF_ENABLED, true).apply();
        if (!ModelStore.isReady(this)) {
            status.setText("Скачиваю модель…");
            toggleButton.setEnabled(false);
            new Thread(() -> {
                try {
                    ModelStore.download(this,
                            text -> runOnUiThread(() -> status.setText(text)));
                    runOnUiThread(() -> {
                        toggleButton.setEnabled(true);
                        startWakeService();
                        refresh();
                    });
                } catch (Exception e) {
                    runOnUiThread(() -> {
                        toggleButton.setEnabled(true);
                        status.setText("Не удалось скачать модель: "
                                + e.getMessage());
                    });
                }
            }, "muse-wake-download").start();
        } else {
            startWakeService();
            refresh();
        }
    }

    private void startWakeService() {
        Intent intent = new Intent(this, WakeService.class);
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            startForegroundService(intent);
        } else {
            startService(intent);
        }
    }

    // --- Запросы разрешений ---

    private void requestPermissionsIfNeeded() {
        if (!Launcher.hasMic(this)) requestMic();
    }

    private void requestMic() {
        if (Launcher.hasMic(this)) {
            Toast.makeText(this, "Микрофон уже разрешён", Toast.LENGTH_SHORT).show();
            return;
        }
        requestPermissions(new String[]{
                Manifest.permission.RECORD_AUDIO,
                Manifest.permission.POST_NOTIFICATIONS}, 1);
    }

    private void requestNotifications() {
        if (Launcher.hasNotifications(this)) {
            Toast.makeText(this, "Уведомления уже разрешены", Toast.LENGTH_SHORT).show();
            return;
        }
        if (Build.VERSION.SDK_INT >= 33) {
            requestPermissions(new String[]{
                    Manifest.permission.POST_NOTIFICATIONS}, 2);
        }
    }

    private void requestOverlayPermission() {
        if (Settings.canDrawOverlays(this)) {
            Toast.makeText(this, "Уже разрешено", Toast.LENGTH_SHORT).show();
            return;
        }
        // Без этого Android/realme молча блокирует открытие Muse из фона.
        Intent intent = new Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION,
                Uri.parse("package:" + getPackageName()));
        startActivity(intent);
    }

    private void requestFullScreenPermission() {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
            Toast.makeText(this, "На этом Android разрешение не требуется",
                    Toast.LENGTH_SHORT).show();
            return;
        }
        NotificationManager nm = getSystemService(NotificationManager.class);
        if (nm != null && nm.canUseFullScreenIntent()) {
            Toast.makeText(this, "Уже разрешено", Toast.LENGTH_SHORT).show();
            return;
        }
        Intent intent = new Intent(
                Settings.ACTION_MANAGE_APP_USE_FULL_SCREEN_INTENT,
                Uri.parse("package:" + getPackageName()));
        startActivity(intent);
    }

    private void requestBatteryExemption() {
        if (Launcher.hasBatteryExemption(this)) {
            Toast.makeText(this, "Оптимизация батареи уже отключена",
                    Toast.LENGTH_SHORT).show();
            return;
        }
        Intent intent = new Intent(
                Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS,
                Uri.parse("package:" + getPackageName()));
        startActivity(intent);
    }
}
