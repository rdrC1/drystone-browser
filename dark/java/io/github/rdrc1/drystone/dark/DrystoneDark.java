// Copyright 2026 The Drystone Authors
// Use of this source code is governed by a BSD-style license that can be
// found in the LICENSE file.

package io.github.rdrc1.drystone.dark;

import android.app.Activity;
import android.content.Context;
import android.content.res.Configuration;
import android.content.res.Resources;
import android.graphics.Color;
import android.os.Build;

import androidx.preference.PreferenceFragmentCompat;

import com.google.android.material.color.ColorResourcesOverride;

import org.chromium.base.ContextUtils;
import org.chromium.build.annotations.NullMarked;
import org.chromium.components.browser_ui.settings.ChromeSwitchPreference;

import java.util.HashMap;
import java.util.Map;

/** The "Pitch black" theme option. */
@NullMarked
public class DrystoneDark {
    private static final String PREF = "drystone_pitch_black";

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
        if (!isWanted(context)) return false;
        context.getTheme().applyStyle(R.style.ThemeOverlay_Drystone_Black, true);
        if (context.getClass().getName().endsWith("SettingsActivity")) {
            context.getTheme().applyStyle(R.style.ThemeOverlay_Drystone_Black_Settings, true);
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
        override.applyIfPossible(context, colors);
    }

    /** Adds the switch to the theme settings. */
    public static void addSwitch(PreferenceFragmentCompat fragment) {
        ChromeSwitchPreference preference =
                new ChromeSwitchPreference(fragment.getPreferenceManager().getContext(), null);
        preference.setKey(PREF);
        preference.setPersistent(false);
        preference.setTitle(R.string.drystone_pitch_black);
        preference.setSummary(R.string.drystone_pitch_black_summary);
        preference.setChecked(isChosen());
        preference.setOnPreferenceChangeListener(
                (changed, value) -> {
                    boolean on = (boolean) value;
                    ContextUtils.getAppSharedPreferences().edit().putBoolean(PREF, on).apply();
                    Activity activity = fragment.getActivity();
                    if (activity != null) {
                        setSplash(activity, on);
                        activity.recreate();
                    }
                    return true;
                });
        fragment.getPreferenceScreen().addPreference(preference);
    }

    /** The start screen is drawn before the app runs, so Android has to remember the color. */
    private static void setSplash(Activity activity, boolean black) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU) return;
        activity.getSplashScreen()
                .setSplashScreenTheme(
                        black ? R.style.Theme_Drystone_BlackSplash : Resources.ID_NULL);
    }
}
