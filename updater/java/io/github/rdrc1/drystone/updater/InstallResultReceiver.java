// Copyright 2026 The Drystone Authors
// Use of this source code is governed by a BSD-style license that can be
// found in the LICENSE file.

package io.github.rdrc1.drystone.updater;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageInstaller;
import android.util.Log;

/** Hears from Android how an installation went, also after it replaced this app. */
public final class InstallResultReceiver extends BroadcastReceiver {
    static final String EXTRA_VERSION = "io.github.rdrc1.drystone.updater.VERSION";

    private static final String TAG = "DrystoneUpdater";

    @Override
    public void onReceive(Context context, Intent intent) {
        if (Intent.ACTION_MY_PACKAGE_REPLACED.equals(intent.getAction())) {
            UpdateNotification.hide(context);
            UpdateJob.schedule(context);
            PendingResult result = goAsync();
            new Thread(
                            () -> {
                                new Updater(context).cleanUp();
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
                    Release release = updater.pending();
                    if (release != null) UpdateNotification.showReady(context, release);
                }
                break;
            case PackageInstaller.STATUS_FAILURE_ABORTED:
                // Android uses this both for a "no" of the user to Android's own question and for
                // Google Play Protect, which may ask about each file that it has not seen yet.
                if (message != null && message.contains("INSTALL_FAILED_VERIFICATION")) {
                    updater.installStopped(intent.getLongExtra(EXTRA_VERSION, 0));
                    Release stopped = updater.pending();
                    if (stopped != null && !UpdateActivity.isVisible()) {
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
}
