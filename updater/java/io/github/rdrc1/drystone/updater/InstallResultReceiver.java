// Copyright 2026 The Drystone Authors
// Use of this source code is governed by a BSD-style license that can be
// found in the LICENSE file.

package io.github.rdrc1.drystone.updater;

import android.app.ActivityManager;
import android.app.ApplicationExitInfo;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageInstaller;
import android.os.Build;
import android.os.SystemClock;
import android.util.Log;

/** Hears from Android how an installation went, also after it replaced this app. */
public final class InstallResultReceiver extends BroadcastReceiver {
    static final String EXTRA_VERSION = "io.github.rdrc1.drystone.updater.VERSION";

    /** In Android's answer since version 16 QPR2. */
    private static final String EXTRA_DEVELOPER_REFUSED =
            "android.content.pm.extra.DEVELOPER_VERIFICATION_FAILURE_REASON";

    private static final long LOOK_AGAIN_MS = 3_000;

    private static final String TAG = "DrystoneUpdater";

    @Override
    public void onReceive(Context context, Intent intent) {
        if (Intent.ACTION_MY_PACKAGE_REPLACED.equals(intent.getAction())) {
            UpdateNotification.hide(context);
            UpdateJob.schedule(context);
            PendingResult result = goAsync();
            new Thread(
                            () -> {
                                Updater updated = new Updater(context);
                                updated.cleanUp();
                                boolean byHand = updated.wasByHand();
                                Boolean visible = wasVisible(context, updated.takeHandedOver());
                                if (visible == null) visible = byHand;
                                // Someone may have opened the browser in the last moment.
                                if (byHand || visible) {
                                    goBack(context, visible && updated.reopens());
                                }
                                result.finish();
                            },
                            "DrystoneUpdater")
                    .start();
            return;
        }

        int status = intent.getIntExtra(PackageInstaller.EXTRA_STATUS, Integer.MIN_VALUE);
        String message = intent.getStringExtra(PackageInstaller.EXTRA_STATUS_MESSAGE);
        Log.i(TAG, "Installation: " + status + " " + message);
        Updater updater = new Updater(context);
        switch (status) {
            case Integer.MIN_VALUE:
            case PackageInstaller.STATUS_SUCCESS:
                break;
            case PackageInstaller.STATUS_PENDING_USER_ACTION:
                Intent question = intent.getParcelableExtra(Intent.EXTRA_INTENT);
                if (!UpdateActivity.ask(question)) {
                    // In the background Android would not let us show the question.
                    updater.needsUser(intent.getLongExtra(EXTRA_VERSION, 0));
                    Release release = updater.pending();
                    if (release != null) UpdateNotification.showReady(context, release);
                }
                break;
            case PackageInstaller.STATUS_FAILURE_ABORTED:
                // Android uses this for a "no" of the user to its own question, for a developer
                // that it does not accept, and for Google Play Protect, which may ask about each
                // file that it has not seen yet.
                if (message != null
                        && message.contains("INSTALL_FAILED_VERIFICATION")
                        && !intent.hasExtra(EXTRA_DEVELOPER_REFUSED)) {
                    long version = intent.getLongExtra(EXTRA_VERSION, 0);
                    updater.installStopped(version);
                    Release stopped = updater.pending();
                    // A newer version may have been found in the meantime.
                    if (stopped != null
                            && stopped.versionCode == version
                            && !UpdateActivity.isVisible()) {
                        UpdateNotification.showStopped(context, stopped);
                    }
                }
                UpdateActivity.installationFailed(status);
                break;
            case PackageInstaller.STATUS_FAILURE_BLOCKED:
            case PackageInstaller.STATUS_FAILURE_STORAGE:
                // The update itself is fine, so it can be tried again.
                UpdateActivity.installationFailed(status);
                break;
            default:
                updater.installFailed(intent.getLongExtra(EXTRA_VERSION, 0));
                UpdateActivity.installationFailed(status);
                break;
        }
    }

    /**
     * Whether the user was looking at this app when Android ended it for the update. Null if that
     * is unknown.
     */
    private static Boolean wasVisible(Context context, long handedOver) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.R) return null;
        ActivityManager manager = context.getSystemService(ActivityManager.class);
        for (ApplicationExitInfo ended :
                manager.getHistoricalProcessExitReasons(context.getPackageName(), 0, 0)) {
            // Before that, the user may have swiped it away.
            if (handedOver != 0
                    && ended.getTimestamp() >= handedOver
                    && ended.getImportance()
                            <= ActivityManager.RunningAppProcessInfo.IMPORTANCE_VISIBLE) {
                return true;
            }
        }
        return false;
    }

    /**
     * Leads back to the browser, which Android ended for the update. Android 17 opens it again by
     * itself. Older versions only let an app do that which may display over other apps. Otherwise a
     * notification shows the way, which the browser removes again.
     *
     * <p>Android removes the notifications of an app that it replaces, and sometimes gets to that
     * only after this one is there. So this looks again a moment later.
     */
    private static void goBack(Context context, boolean reopen) {
        Intent browser =
                context.getPackageManager().getLaunchIntentForPackage(context.getPackageName());
        if (browser == null) return;
        boolean androidReopens = Build.VERSION.SDK_INT > Build.VERSION_CODES.BAKLAVA;
        if (reopen && !androidReopens) context.startActivity(browser);
        if (reopen || androidReopens) {
            SystemClock.sleep(LOOK_AGAIN_MS);
            if (UpdateJob.isInUse(context)) return;
        }
        UpdateNotification.showDone(context, browser);
        SystemClock.sleep(LOOK_AGAIN_MS);
        if (!UpdateNotification.isShown(context) && !UpdateJob.isInUse(context)) {
            UpdateNotification.showDone(context, browser);
        }
    }
}
