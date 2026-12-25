// Copyright 2026 The Drystone Authors
// Use of this source code is governed by a BSD-style license that can be
// found in the LICENSE file.

package io.github.rdrc1.drystone.safebrowsing;

import android.app.job.JobInfo;
import android.app.job.JobParameters;
import android.app.job.JobScheduler;
import android.app.job.JobService;
import android.content.ComponentName;
import android.content.Context;
import android.net.ConnectivityManager;

import org.chromium.base.Log;
import org.chromium.build.annotations.NullMarked;

import java.io.IOException;
import java.util.concurrent.TimeUnit;

/**
 * Fetches the lists of dangerous sites. Most dangerous sites are only used for hours, so it looks
 * for new files every few hours. If nothing changed, the answer is empty. On a connection with a
 * data limit, it fetches the large file only once a week.
 */
@NullMarked
public final class DangerListJob extends JobService {
    private static final String TAG = "DangerList";

    // Chromium numbers its jobs from 0 to about 110000, and our updater from 1900000001.
    private static final int REGULAR = 1_900_000_101;
    private static final int NOW = 1_900_000_102;

    private static final long WAKE_EVERY_MS = TimeUnit.HOURS.toMillis(3);
    // Android can wake us a little early.
    private static final long CHECK_EVERY_MS = TimeUnit.MINUTES.toMillis(150);
    // The large file has about 5 MB and changes once a day, the small one has a few KB.
    private static final long LARGE_LIMITED_EVERY_MS = TimeUnit.DAYS.toMillis(7);

    /** Plans the downloads, or stops them if the user switched the warnings off. */
    static void schedule(Context context) {
        DangerListStore store = new DangerListStore(context);
        JobScheduler scheduler = context.getSystemService(JobScheduler.class);
        if (!store.isEnabled()) {
            scheduler.cancel(REGULAR);
            scheduler.cancel(NOW);
            return;
        }
        // Android delays the regular job of an app that is not used much.
        if (isDue(context, store, DangerListStore.SITES)
                || isDue(context, store, DangerListStore.NEW)) {
            scheduler.schedule(
                    job(context, NOW).setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY).build());
        }
        JobInfo planned = scheduler.getPendingJob(REGULAR);
        if (planned != null && planned.getIntervalMillis() == WAKE_EVERY_MS) return;
        scheduler.schedule(
                job(context, REGULAR)
                        .setPeriodic(WAKE_EVERY_MS)
                        .setPersisted(true)
                        .setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY)
                        .setRequiresBatteryNotLow(true)
                        .build());
    }

    private static JobInfo.Builder job(Context context, int id) {
        return new JobInfo.Builder(id, new ComponentName(context, DangerListJob.class));
    }

    @Override
    public boolean onStartJob(JobParameters parameters) {
        new Thread(
                        () -> {
                            boolean failed = false;
                            try {
                                updateIfNeeded();
                            } catch (IOException | RuntimeException e) {
                                Log.w(TAG, "No new list: %s", e.toString());
                                failed = true;
                            }
                            // The regular job comes again by itself.
                            jobFinished(parameters, failed && parameters.getJobId() == NOW);
                        },
                        "DangerList")
                .start();
        return true;
    }

    private void updateIfNeeded() throws IOException {
        DangerListStore store = new DangerListStore(this);
        if (!store.isEnabled()) return;
        try {
            updateIfDue(store, DangerListStore.NEW);
        } finally {
            updateIfDue(store, DangerListStore.SITES);
        }
    }

    private void updateIfDue(DangerListStore store, String name) throws IOException {
        if (!isDue(this, store, name)) return;
        store.update(name);
        SafeBrowsing.useNewList(store, name);
    }

    private static boolean isDue(Context context, DangerListStore store, String name) {
        boolean wait =
                name.equals(DangerListStore.SITES)
                        && store.load(name) != null
                        && context.getSystemService(ConnectivityManager.class)
                                .isActiveNetworkMetered();
        long every = wait ? LARGE_LIMITED_EVERY_MS : CHECK_EVERY_MS;
        // The clock may have been wrong at the last check.
        return Math.abs(System.currentTimeMillis() - store.lastChecked(name)) >= every;
    }

    @Override
    public boolean onStopJob(JobParameters parameters) {
        return parameters.getJobId() == NOW;
    }
}
