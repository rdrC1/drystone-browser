// Copyright 2026 The Drystone Authors
// Use of this source code is governed by a BSD-style license that can be
// found in the LICENSE file.

package io.github.rdrc1.drystone.updater;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.net.Uri;
import android.os.Build;
import android.provider.Settings;

import java.util.concurrent.TimeUnit;

/** What the browser needs to know about the updater. Everything else runs without the browser. */
public final class DrystoneUpdater {
    private static final String PREF_ASKED = "asked";
    private static final String PREF_WARNED = "warned";
    private static final long WARN_EVERY_MS = TimeUnit.DAYS.toMillis(7);

    private DrystoneUpdater() {}

    /** Whether this app updates itself. Test builds do not. */
    public static boolean isAvailable(Context context) {
        return Updater.releasesUrl(context) != null;
    }

    /** Title of the page with the state of the updates. */
    public static String getTitle(Context context) {
        return context.getString(R.string.drystone_updates);
    }

    /** The state of the updates. Only for apps that update themselves. */
    public static UpdateStatus getStatus(Context context) {
        return UpdateStatus.read(context);
    }

    /** Title of a button that opens the page with the state of the updates. */
    public static String getButtonText(Context context) {
        return context.getString(R.string.drystone_update_show);
    }

    /** Opens the page with the state of the updates. */
    public static void open(Context context) {
        context.startActivity(
                new Intent(context, UpdateActivity.class)
                        .putExtra(UpdateActivity.EXTRA_DARK, UpdateActivity.isDark(context))
                        .putExtra(UpdateActivity.EXTRA_BLACK, isBlackChosen(context)));
    }

    /**
     * The setting of DrystoneDark, which needs Chromium. Only for the browser's process, because
     * shared preferences do not work between processes.
     */
    private static boolean isBlackChosen(Context context) {
        return context.getSharedPreferences(
                        context.getPackageName() + "_preferences", Context.MODE_PRIVATE)
                .getBoolean("drystone_pitch_black", false);
    }

    /**
     * Starts the regular checks. Asks once for the permission to install updates alone, and warns
     * if updates do not arrive. The updater also sends notifications, but on Android 13 and newer
     * nobody sees those without another permission.
     */
    public static void onBrowserStarted(Activity activity) {
        if (!isAvailable(activity)) return;
        UpdateJob.schedule(activity);
        // Not the file the updater writes to, because it runs in another process.
        SharedPreferences prefs =
                activity.getSharedPreferences("drystone_updater_browser", Context.MODE_PRIVATE);
        long now = System.currentTimeMillis();
        long sinceWarning = now - prefs.getLong(PREF_WARNED, 0);
        UpdateStatus status = UpdateStatus.read(activity);
        String waiting = status.overdue;
        // Negative after the clock was set back.
        if (sinceWarning > WARN_EVERY_MS || sinceWarning < 0) {
            if (UpdateJob.isOutdated(activity)) {
                prefs.edit().putLong(PREF_WARNED, now).apply();
                warn(
                        activity,
                        activity.getString(R.string.drystone_update_outdated_title),
                        activity.getString(R.string.drystone_update_outdated_dialog));
                return;
            }
            if (status.stopped) {
                prefs.edit().putLong(PREF_WARNED, now).apply();
                warn(
                        activity,
                        activity.getString(R.string.drystone_update_stopped_title),
                        status.summary);
                return;
            }
            if (waiting != null) {
                prefs.edit().putLong(PREF_WARNED, now).apply();
                warn(
                        activity,
                        activity.getString(R.string.drystone_update_ready_title),
                        activity.getString(R.string.drystone_update_ready_dialog, waiting));
                return;
            }
        }
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.S
                || UpdateJob.installsAlone(activity)
                || prefs.getBoolean(PREF_ASKED, false)) {
            return;
        }
        prefs.edit().putBoolean(PREF_ASKED, true).apply();
        new AlertDialog.Builder(activity)
                .setTitle(R.string.drystone_update_allow_title)
                .setMessage(R.string.drystone_update_allow_text)
                .setPositiveButton(
                        R.string.drystone_update_allow, (dialog, which) -> askAndroid(activity))
                .setNegativeButton(R.string.drystone_update_not_now, null)
                .show();
    }

    private static void warn(Activity activity, String title, String text) {
        new AlertDialog.Builder(activity)
                .setTitle(title)
                .setMessage(text)
                .setPositiveButton(
                        R.string.drystone_update_show, (dialog, which) -> open(activity))
                .setNegativeButton(R.string.drystone_update_not_now, null)
                .show();
    }

    static void askAndroid(Activity activity) {
        activity.startActivity(
                new Intent(
                        Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                        Uri.fromParts("package", activity.getPackageName(), null)));
    }
}
