// Copyright 2026 The Drystone Authors
// Use of this source code is governed by a BSD-style license that can be
// found in the LICENSE file.

package io.github.rdrc1.drystone.updater;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.service.notification.StatusBarNotification;

/** The one notification of the updater, for when it cannot go on without the user. */
final class UpdateNotification {
    private static final String CHANNEL = "drystone_updates";
    private static final String TAG = "drystone_updater";

    private UpdateNotification() {}

    static void showReady(Context context, Release release) {
        show(
                context,
                context.getString(R.string.drystone_update_ready_title),
                context.getString(R.string.drystone_update_ready_text, release.versionName));
    }

    static void showStopped(Context context, Release release) {
        show(
                context,
                context.getString(R.string.drystone_update_stopped_title),
                context.getString(R.string.drystone_update_stopped_text, release.versionName));
    }

    static void showDone(Context context, Intent browser) {
        show(
                context,
                context.getString(R.string.drystone_update_newest),
                context.getString(R.string.drystone_update_done_text),
                browser);
    }

    static void showOutdated(Context context) {
        show(
                context,
                context.getString(R.string.drystone_update_outdated_title),
                context.getString(R.string.drystone_update_outdated_text));
    }

    static void hide(Context context) {
        context.getSystemService(NotificationManager.class).cancel(TAG, 0);
    }

    static boolean isShown(Context context) {
        NotificationManager manager = context.getSystemService(NotificationManager.class);
        for (StatusBarNotification shown : manager.getActiveNotifications()) {
            if (TAG.equals(shown.getTag())) return true;
        }
        return false;
    }

    private static void show(Context context, String title, String text) {
        show(context, title, text, new Intent(context, UpdateActivity.class));
    }

    private static void show(Context context, String title, String text, Intent page) {
        NotificationManager manager = context.getSystemService(NotificationManager.class);
        manager.createNotificationChannel(
                new NotificationChannel(
                        CHANNEL,
                        context.getString(R.string.drystone_updates),
                        NotificationManager.IMPORTANCE_LOW));
        Notification notification =
                new Notification.Builder(context, CHANNEL)
                        .setSmallIcon(R.drawable.drystone_update)
                        .setContentTitle(title)
                        .setContentText(text)
                        .setStyle(new Notification.BigTextStyle().bigText(text))
                        .setContentIntent(
                                PendingIntent.getActivity(
                                        context,
                                        0,
                                        page,
                                        PendingIntent.FLAG_IMMUTABLE
                                                | PendingIntent.FLAG_UPDATE_CURRENT))
                        .setAutoCancel(true)
                        .setOnlyAlertOnce(true)
                        .build();
        manager.notify(TAG, 0, notification);
    }
}
