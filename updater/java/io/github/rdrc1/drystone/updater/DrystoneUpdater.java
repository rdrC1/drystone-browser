// Copyright 2026 The Drystone Authors
// Use of this source code is governed by a BSD-style license that can be
// found in the LICENSE file.

package io.github.rdrc1.drystone.updater;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.Application;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.provider.Settings;
import android.view.View;

import java.util.concurrent.TimeUnit;

/** What the browser needs to know about the updater. Everything else runs without the browser. */
public final class DrystoneUpdater {
    private static final String PREF_ASKED = "asked";
    private static final String PREF_WARNED = "warned";
    private static final long WARN_EVERY_MS = TimeUnit.DAYS.toMillis(7);
    private static final String PREF_OFFERED = "offered";
    private static final String PREF_OFFERED_VERSION = "offered_version";
    private static final long OFFER_EVERY_MS = TimeUnit.DAYS.toMillis(1);

    private static boolean sListening;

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
        open(context, false);
    }

    private static void open(Context context, boolean install) {
        context.startActivity(
                new Intent(context, UpdateActivity.class)
                        .putExtra(UpdateActivity.EXTRA_INSTALL, install)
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
     * Starts the checks, offers an update that is waiting, and asks once for the permission to
     * install updates alone. The updater also sends notifications, but on Android 13 and newer
     * nobody sees those without another permission.
     */
    public static void onBrowserStarted(Activity activity) {
        if (!isAvailable(activity)) return;
        UpdateNotification.hide(activity);
        listen(activity.getApplication());
        // Some phones end the regular checks when the app is swiped away.
        UpdateJob.schedule(activity);
        if (UpdateStatus.isCheckDue(activity)) UpdateJob.checkSoon(activity);
        // Not the file the updater writes to, because it runs in another process.
        SharedPreferences prefs =
                activity.getSharedPreferences("drystone_updater_browser", Context.MODE_PRIVATE);
        UpdateStatus status = UpdateStatus.read(activity);
        if (UpdateJob.isOutdated(activity) && isTime(prefs, PREF_WARNED, WARN_EVERY_MS)) {
            new AlertDialog.Builder(activity)
                    .setTitle(R.string.drystone_update_outdated_title)
                    .setMessage(R.string.drystone_update_outdated_dialog)
                    .setPositiveButton(
                            R.string.drystone_update_show, (dialog, which) -> open(activity))
                    .setNegativeButton(R.string.drystone_update_not_now, null)
                    .show();
            return;
        }
        if (offer(activity, prefs, status)) return;
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.S
                || UpdateJob.installsAlone(activity)
                || prefs.getBoolean(PREF_ASKED, false)) {
            return;
        }
        whenNothingCoversIt(activity, () -> askForPermission(activity, prefs));
    }

    private static void askForPermission(Activity activity, SharedPreferences prefs) {
        prefs.edit().putBoolean(PREF_ASKED, true).apply();
        new AlertDialog.Builder(activity)
                .setTitle(R.string.drystone_update_allow_title)
                .setMessage(R.string.drystone_update_allow_text)
                .setPositiveButton(
                        R.string.drystone_update_allow, (dialog, which) -> askAndroid(activity))
                .setNegativeButton(R.string.drystone_update_not_now, null)
                .show();
    }

    /**
     * Waits until the browser has been in front for a moment, because Chromium has questions of its
     * own at the first start. Gives up after a few minutes, until the next start.
     */
    private static void whenNothingCoversIt(Activity activity, Runnable question) {
        View window = activity.getWindow().getDecorView();
        window.postDelayed(
                new Runnable() {
                    private int mLooks;
                    private int mFree;

                    @Override
                    public void run() {
                        if (activity.isFinishing() || activity.isDestroyed()) return;
                        mFree = activity.hasWindowFocus() ? mFree + 1 : 0;
                        if (mFree == 3) {
                            question.run();
                        } else if (++mLooks < 300) {
                            window.postDelayed(this, 1000);
                        }
                    }
                },
                1000);
    }

    /** Offers an update, but not to someone who only wants to open a link. */
    private static boolean offer(Activity activity, SharedPreferences prefs, UpdateStatus status) {
        boolean opened = Intent.ACTION_MAIN.equals(activity.getIntent().getAction());
        // Someone who chose to update on closing does not want to be asked, unless it never works.
        boolean ask = opened && !UpdateStatus.installsOnClose(activity);
        String version = ask && status.downloaded != null ? status.downloaded : status.overdue;
        if (version == null) return false;
        // Once a day at most, but at once for the next version.
        if (!isTime(prefs, PREF_OFFERED, OFFER_EVERY_MS)
                && version.equals(prefs.getString(PREF_OFFERED_VERSION, null))) {
            return false;
        }
        prefs.edit()
                .putString(PREF_OFFERED_VERSION, version)
                .putLong(PREF_OFFERED, System.currentTimeMillis())
                .apply();
        boolean install = status.downloaded != null;
        new AlertDialog.Builder(activity)
                .setTitle(R.string.drystone_update_ready_title)
                .setMessage(
                        activity.getString(
                                install
                                        ? R.string.drystone_update_offer
                                        : R.string.drystone_update_ready_dialog,
                                version))
                .setPositiveButton(
                        install ? R.string.drystone_update_install : R.string.drystone_update_show,
                        (dialog, which) -> open(activity, install))
                .setNegativeButton(R.string.drystone_update_not_now, null)
                .show();
        return true;
    }

    /** Gets ready for the end of the browser. */
    private static void listen(Application application) {
        if (sListening) return;
        sListening = true;
        application.registerActivityLifecycleCallbacks(
                new Application.ActivityLifecycleCallbacks() {
                    @Override
                    public void onActivityResumed(Activity activity) {
                        CloseService.startIfNeeded(activity);
                    }

                    // Again, because an update may have been downloaded in the meantime.
                    @Override
                    public void onActivityPaused(Activity activity) {
                        CloseService.startIfNeeded(activity);
                    }

                    @Override
                    public void onActivityCreated(Activity activity, Bundle state) {}

                    @Override
                    public void onActivityStarted(Activity activity) {}

                    @Override
                    public void onActivityStopped(Activity activity) {}

                    @Override
                    public void onActivitySaveInstanceState(Activity activity, Bundle state) {}

                    @Override
                    public void onActivityDestroyed(Activity activity) {}
                });
    }

    /** Whether something was last done so long ago that it may be done again, and notes it. */
    private static boolean isTime(SharedPreferences prefs, String key, long every) {
        long now = System.currentTimeMillis();
        long since = now - prefs.getLong(key, 0);
        // Negative after the clock was set back.
        if (since >= 0 && since < every) return false;
        prefs.edit().putLong(key, now).apply();
        return true;
    }

    static void askAndroid(Activity activity) {
        activity.startActivity(
                new Intent(
                        Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                        Uri.fromParts("package", activity.getPackageName(), null)));
    }
}
