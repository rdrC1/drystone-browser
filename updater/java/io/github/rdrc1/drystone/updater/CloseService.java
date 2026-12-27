// Copyright 2026 The Drystone Authors
// Use of this source code is governed by a BSD-style license that can be
// found in the LICENSE file.

package io.github.rdrc1.drystone.updater;

import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.os.IBinder;
import android.util.Log;

/**
 * Hears from Android that the user swiped the browser away, and then has a waiting update
 * installed. Only runs while such an update is there and the user has chosen this.
 *
 * <p>Android ends this service about a minute after the browser was last in front. For an app that
 * is swiped away later, {@link UpdateJob} looks from time to time.
 */
public final class CloseService extends Service {
    private static final String TAG = "DrystoneUpdater";

    /** Starts to listen if there is a reason. For the moment at which something is still open. */
    static void startIfNeeded(Context context) {
        if (!UpdateStatus.installsOnClose(context)) return;
        try {
            context.startService(new Intent(context, CloseService.class));
        } catch (IllegalStateException e) {
            // Android does not allow it in the background.
            Log.w(TAG, "Cannot wait for the end of the browser", e);
        }
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        // Without an intent, Android ended this process and starts the service again. That also
        // happens when the app is swiped away, sometimes before onTaskRemoved was called. If nothing
        // is open, the app was swiped away before this service had started.
        if (intent != null && UpdateJob.hasTask(this)) return START_STICKY;
        UpdateJob.installOnceClosed(this, 0);
        stopSelf();
        return START_NOT_STICKY;
    }

    @Override
    public void onTaskRemoved(Intent task) {
        UpdateJob.installOnceClosed(this, 0);
        stopSelf();
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }
}
