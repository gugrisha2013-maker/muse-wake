package com.musewake;

import android.Manifest;
import android.app.Activity;
import android.app.NotificationManager;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.PowerManager;
import android.provider.Settings;
import android.widget.Button;
import android.widget.CheckBox;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;

public class MainActivity extends Activity {
    public static final String PREFS = "muse_wake";
    public static final String PREF_ENABLED = "enabled";
    public static final String PREF_AUTOSTART = "autostart";

    private TextView status;
    private Button toggleButton;
    private Button overlayButton;
    private Button fullScreenButton;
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
        title.setText("Muse Wake");
        title.setTextSize(26);
        layout.addView(title);

        TextView hint = new TextView(this);
        hint.setText("Скажи «Эй, Мус, приём», а следом команду: «открой ютюб», "
                + "«вруби дискорд», «открой телеграм» и т.п. Без команды "
                + "откроется Muse (ассистент по умолчанию) для диктовки. "
                + "Распознавание офлайн, аудио никуда не уходит.");
        layout.addView(hint);

        status = new TextView(this);
        layout.addView(status);

        toggleButton = new Button(this);
        toggleButton.setOnClickListener(v -> onToggle());
        layout.addView(toggleButton);

        Button batteryButton = new Button(this);
        batteryButton.setText("Отключить оптимизацию батареи для Muse Wake");
        batteryButton.setOnClickListener(v -> requestBatteryExemption());
        layout.addView(batteryButton);

        overlayButton = new Button(this);
        overlayButton.setOnClickListener(v -> requestOverlayPermission());
        layout.addView(overlayButton);

        fullScreenButton = new Button(this);
        fullScreenButton.setOnClickListener(v -> requestFullScreenPermission());
        layout.addView(fullScreenButton);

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

        setContentView(layout);
        requestPermissionsIfNeeded();
        refresh();
    }

    @Override
    protected void onResume() {
        super.onResume();
        refresh();
    }

    private void refresh() {
        boolean overlay = Settings.canDrawOverlays(this);
        overlayButton.setText(overlay
                ? "Поверх других приложений: разрешено ✓"
                : "Разрешить «поверх других приложений» (нужно, чтобы Muse открывался)");
        boolean fullScreen = true;
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
            NotificationManager nm = getSystemService(NotificationManager.class);
            fullScreen = nm != null && nm.canUseFullScreenIntent();
        }
        fullScreenButton.setText(fullScreen
                ? "Полноэкранные уведомления: разрешено ✓"
                : "Разрешить полноэкранные уведомления (запасной путь открытия)");
        boolean enabled = prefs.getBoolean(PREF_ENABLED, false);
        if (!ModelStore.isReady(this)) {
            status.setText("Модель распознавания ещё не скачана (~45 МБ, "
                    + "нужен интернет один раз).");
            toggleButton.setText("Скачать модель и включить");
        } else if (enabled && WakeService.running) {
            status.setText("Слушатель включён. Скажи: «Эй, Мус, приём».");
            toggleButton.setText("Выключить слушатель");
        } else {
            status.setText("Слушатель выключен.");
            toggleButton.setText("Включить слушатель");
        }
    }

    private void onToggle() {
        boolean enabled = prefs.getBoolean(PREF_ENABLED, false);
        if (enabled && WakeService.running) {
            prefs.edit().putBoolean(PREF_ENABLED, false).apply();
            stopService(new Intent(this, WakeService.class));
            refresh();
            return;
        }
        if (!hasMicPermission()) {
            requestPermissionsIfNeeded();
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

    private boolean hasMicPermission() {
        return checkSelfPermission(Manifest.permission.RECORD_AUDIO)
                == PackageManager.PERMISSION_GRANTED;
    }

    private void requestPermissionsIfNeeded() {
        if (!hasMicPermission()) {
            requestPermissions(new String[]{
                    Manifest.permission.RECORD_AUDIO,
                    Manifest.permission.POST_NOTIFICATIONS}, 1);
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
        PowerManager pm = getSystemService(PowerManager.class);
        if (pm != null && pm.isIgnoringBatteryOptimizations(getPackageName())) {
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
