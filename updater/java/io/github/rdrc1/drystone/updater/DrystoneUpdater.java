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

/** What the browser needs to know about the updater. Everything else runs without the browser. */
public final class DrystoneUpdater {
    private static final String PREF_ASKED = "asked";

    private DrystoneUpdater() {}

    /** Whether this app updates itself. Test builds do not. */
    public static boolean isAvailable(Context context) {
        return Updater.releasesUrl(context) != null;
    }

    /** Title of the page with the state of the updates. */
    public static String getTitle(Context context) {
        return context.getString(R.string.drystone_updates);
    }

    /** Opens the page with the state of the updates. */
    public static void open(Context context) {
        context.startActivity(new Intent(context, UpdateActivity.class));
    }

    /** Starts the regular checks, and asks once for the permission to install updates alone. */
    public static void onBrowserStarted(Activity activity) {
        if (!isAvailable(activity)) return;
        UpdateJob.schedule(activity);
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.S || UpdateJob.installsAlone(activity)) {
            return;
        }
        // Not the file the updater writes to, because it runs in another process.
        SharedPreferences prefs =
                activity.getSharedPreferences("drystone_updater_browser", Context.MODE_PRIVATE);
        if (prefs.getBoolean(PREF_ASKED, false)) return;
        prefs.edit().putBoolean(PREF_ASKED, true).apply();
        new AlertDialog.Builder(activity)
                .setTitle(R.string.drystone_update_allow_title)
                .setMessage(R.string.drystone_update_allow_text)
                .setPositiveButton(
                        R.string.drystone_update_allow, (dialog, which) -> askAndroid(activity))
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
