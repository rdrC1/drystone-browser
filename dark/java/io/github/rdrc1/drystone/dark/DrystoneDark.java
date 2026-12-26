// Copyright 2026 The Drystone Authors
// Use of this source code is governed by a BSD-style license that can be
// found in the LICENSE file.

package io.github.rdrc1.drystone.dark;

import android.app.Activity;
import android.app.UiModeManager;
import android.appwidget.AppWidgetManager;
import android.appwidget.AppWidgetProviderInfo;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.res.ColorStateList;
import android.content.res.Configuration;
import android.content.res.Resources;
import android.graphics.Color;
import android.graphics.PorterDuff;
import android.os.Build;
import android.view.View;
import android.widget.RemoteViews;
import androidx.annotation.ColorRes;
import androidx.annotation.IdRes;
import androidx.annotation.RequiresApi;
import androidx.annotation.StringRes;
import androidx.preference.PreferenceFragmentCompat;

import com.google.android.material.color.ColorResourcesOverride;

import org.chromium.base.CommandLine;
import org.chromium.base.ContextUtils;
import org.chromium.build.annotations.NullMarked;
import org.chromium.build.annotations.Nullable;
import org.chromium.components.browser_ui.settings.ChromeSwitchPreference;

import java.util.HashMap;
import java.util.Map;

/** The "Pitch black" theme option. */
@NullMarked
public class DrystoneDark {
    private static final String PREF = "drystone_pitch_black";

    private static final String PREF_LINES = "drystone_black_lines";

    /** Read by web page processes, see the patches of Blink. */
    private static final String SWITCH = "drystone-black";

    /** The browser's own theme setting, see ChromePreferenceKeys.UI_THEME_SETTING. */
    private static final String PREF_THEME = "ui_theme_setting";

    private static final int THEME_DARK = 2;

    // The preferences only keep a weak reference to their listeners.
    private static SharedPreferences.@Nullable OnSharedPreferenceChangeListener sThemeListener;

    /** Whether the browser itself is set to dark, whatever the phone says. */
    public static boolean isDarkThemeChosen() {
        return ContextUtils.getAppSharedPreferences().getInt(PREF_THEME, 0) == THEME_DARK;
    }

    /**
     * Android draws the start window before the app runs. From Android 12 it can be told that the
     * app is dark. Older versions follow the phone.
     */
    private static void followThemeSetting(Context context) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.S) return;
        UiModeManager manager = context.getSystemService(UiModeManager.class);
        if (manager == null) return;
        if (sThemeListener == null) {
            sThemeListener =
                    (preferences, key) -> {
                        if (PREF_THEME.equals(key)) setNightMode(manager);
                    };
            ContextUtils.getAppSharedPreferences()
                    .registerOnSharedPreferenceChangeListener(sThemeListener);
        }
        setNightMode(manager);
    }

    @RequiresApi(Build.VERSION_CODES.S)
    private static void setNightMode(UiModeManager manager) {
        // "Auto" means that the app follows the phone.
        manager.setApplicationNightMode(
                isDarkThemeChosen() ? UiModeManager.MODE_NIGHT_YES : UiModeManager.MODE_NIGHT_AUTO);
    }

    private static boolean hasLines() {
        return ContextUtils.getAppSharedPreferences().getBoolean(PREF_LINES, true);
    }

    public static boolean isChosen() {
        return ContextUtils.getAppSharedPreferences().getBoolean(PREF, false);
    }

    /** Whether this context should be black now: the option is on and the context is dark. */
    public static boolean isWanted(Context context) {
        int night =
                context.getResources().getConfiguration().uiMode
                        & Configuration.UI_MODE_NIGHT_MASK;
        return night == Configuration.UI_MODE_NIGHT_YES && isChosen();
    }

    /**
     * Makes the theme of a context black if wanted. Call after all other theme overlays.
     *
     * @return Whether the context is black.
     */
    public static boolean apply(Context context) {
        followThemeSetting(context);
        // Web page processes started from now on follow the setting.
        CommandLine commandLine = CommandLine.getInstance();
        if (isChosen()) {
            if (!commandLine.hasSwitch(SWITCH)) commandLine.appendSwitch(SWITCH);
        } else if (commandLine.hasSwitch(SWITCH)) {
            commandLine.removeSwitch(SWITCH);
        }
        if (!isWanted(context)) return false;
        context.getTheme().applyStyle(R.style.ThemeOverlay_Drystone_Black, true);
        if (hasLines()) {
            context.getTheme().applyStyle(R.style.ThemeOverlay_Drystone_Black_Lines, true);
        }
        if (context.getClass().getName().endsWith("SettingsActivity")) {
            context.getTheme().applyStyle(R.style.ThemeOverlay_Drystone_Black_Settings, true);
            if (hasLines()) {
                context.getTheme()
                        .applyStyle(R.style.ThemeOverlay_Drystone_Black_Settings_Lines, true);
            }
        }
        overrideFixedColors(context);
        return true;
    }

    /**
     * Some colors, for example of Incognito, do not come from the theme. They can be replaced on
     * Android 11 and later.
     */
    private static void overrideFixedColors(Context context) {
        ColorResourcesOverride override = ColorResourcesOverride.getInstance();
        if (override == null) return;
        Map<Integer, Integer> colors = new HashMap<>();
        colors.put(R.color.gm3_baseline_surface_dark, Color.BLACK);
        colors.put(R.color.gm3_baseline_surface_container_low_dark, Color.BLACK);
        colors.put(R.color.gm3_baseline_surface_container_dark, 0xFF111111);
        colors.put(R.color.gm3_baseline_surface_container_high_dark, 0xFF171717);
        colors.put(R.color.gm3_baseline_surface_container_highest_dark, 0xFF222222);
        colors.put(R.color.gm3_baseline_surface_bright_dark, 0xFF1A1A1A);
        if (hasLines()) {
            colors.put(R.color.gm3_baseline_surface_container_dark, Color.BLACK);
            colors.put(R.color.gm3_baseline_surface_container_high_dark, 0xFF0A0A0A);
            colors.put(R.color.gm3_baseline_surface_container_highest_dark, 0xFF101010);
            colors.put(R.color.gm3_baseline_surface_bright_dark, Color.BLACK);
            colors.put(R.color.drystone_edge, 0xFF333333);
        }
        // This also lays Material's own overlay over the theme, whose colors are all white until an
        // app replaces every one of them. Only the replaced colors above may stay.
        Resources.Theme before = context.getResources().newTheme();
        before.setTo(context.getTheme());
        override.applyIfPossible(context, colors);
        context.getTheme().setTo(before);
    }

    /** The search field of the new tab page has its own colors, so it is colored here. */
    public static void blackenSearchBox(View field) {
        if (!isWanted(field.getContext())) return;
        // The field is drawn half transparent, so its transparency has to be replaced too.
        field.setBackgroundTintMode(PorterDuff.Mode.SRC);
        field.setBackgroundTintList(ColorStateList.valueOf(0xFF101010));
    }

    /** Adds the switches to the theme settings. */
    public static void addSwitch(PreferenceFragmentCompat fragment) {
        addSwitch(
                fragment,
                PREF,
                isChosen(),
                R.string.drystone_pitch_black,
                R.string.drystone_pitch_black_summary);
        // Temporary, to compare the two looks.
        addSwitch(
                fragment,
                PREF_LINES,
                hasLines(),
                R.string.drystone_black_lines,
                R.string.drystone_black_lines_summary)
                .setEnabled(isChosen());
    }

    private static ChromeSwitchPreference addSwitch(
            PreferenceFragmentCompat fragment,
            String key,
            boolean checked,
            @StringRes int title,
            @StringRes int summary) {
        ChromeSwitchPreference preference =
                new ChromeSwitchPreference(fragment.getPreferenceManager().getContext(), null);
        preference.setKey(key);
        preference.setPersistent(false);
        preference.setTitle(title);
        preference.setSummary(summary);
        preference.setChecked(checked);
        preference.setOnPreferenceChangeListener(
                (changed, value) -> {
                    ContextUtils.getAppSharedPreferences()
                            .edit()
                            .putBoolean(key, (boolean) value)
                            .apply();
                    Activity activity = fragment.getActivity();
                    if (activity != null) {
                        setSplash(activity, isChosen());
                        updateWidgets(activity);
                        activity.recreate();
                    }
                    return true;
                });
        fragment.getPreferenceScreen().addPreference(preference);
        return preference;
    }

    /** Colors a large area of a home screen widget. Android 12 and later. */
    public static void blackenWidgetSurface(RemoteViews views, @IdRes int id) {
        tintWidget(views, id, R.color.drystone_widget_bg);
    }

    /** Colors a text field of a home screen widget. Android 12 and later. */
    public static void blackenWidgetField(RemoteViews views, @IdRes int id) {
        tintWidget(views, id, R.color.drystone_widget_field);
    }

    private static void tintWidget(RemoteViews views, @IdRes int id, @ColorRes int color) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.S || !isChosen()) return;
        views.setColorStateList(id, "setBackgroundTintList", color);
    }

    /** Asks all widgets of this app to draw themselves again. */
    private static void updateWidgets(Context context) {
        AppWidgetManager manager = AppWidgetManager.getInstance(context);
        if (manager == null) return;
        for (AppWidgetProviderInfo info : manager.getInstalledProviders()) {
            if (!info.provider.getPackageName().equals(context.getPackageName())) continue;
            int[] ids = manager.getAppWidgetIds(info.provider);
            if (ids.length == 0) continue;
            context.sendBroadcast(
                    new Intent(AppWidgetManager.ACTION_APPWIDGET_UPDATE)
                            .setComponent(info.provider)
                            .putExtra(AppWidgetManager.EXTRA_APPWIDGET_IDS, ids));
        }
    }

    /** The start screen is drawn before the app runs, so Android has to remember the color. */
    private static void setSplash(Activity activity, boolean black) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU) return;
        activity.getSplashScreen()
                .setSplashScreenTheme(
                        black ? R.style.Theme_Drystone_BlackSplash : Resources.ID_NULL);
    }
}
