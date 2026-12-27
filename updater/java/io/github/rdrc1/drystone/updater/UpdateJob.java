// Copyright 2026 The Drystone Authors
// Use of this source code is governed by a BSD-style license that can be
// found in the LICENSE file.

package io.github.rdrc1.drystone.updater;

import android.app.ActivityManager;
import android.app.job.JobInfo;
import android.app.job.JobParameters;
import android.app.job.JobScheduler;
import android.app.job.JobService;
import android.content.ComponentName;
import android.content.Context;
import android.os.Build;
import android.os.Process;
import android.os.SystemClock;
import android.util.Log;

import java.io.IOException;
import java.util.concurrent.TimeUnit;

/**
 * Keeps the app up to date in the background, in three steps that wait for different things:
 * a check needs a network, the download one without a data limit, and the installation a phone
 * that nobody is using. The check runs all the time and starts the other two again if needed.
 */
public final class UpdateJob extends JobService {
    private static final String TAG = "DrystoneUpdater";

    // Chromium numbers its jobs from 0 to about 110000.
    static final int CHECK = 1_900_000_001;
    static final int DOWNLOAD = 1_900_000_002;
    static final int INSTALL = 1_900_000_003;
    static final int CHECK_NOW = 1_900_000_004;
    static final int INSTALL_ONCE_CLOSED = 1_900_000_005;

    static final long CHECK_EVERY_MS = TimeUnit.HOURS.toMillis(6);
    /** Chromium has a new version at least every two weeks. */
    private static final long OUTDATED_AFTER_MS = TimeUnit.DAYS.toMillis(35);

    /** How often to look whether the browser was closed, if Android did not say so. */
    private static final long LOOK_EVERY_MS = TimeUnit.MINUTES.toMillis(15);

    private volatile boolean mDownloadStopped;

    /** Checks once, soon. Not at once, because the browser is just starting. */
    static void checkSoon(Context context) {
        context.getSystemService(JobScheduler.class)
                .schedule(
                        job(context, CHECK_NOW)
                                .setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY)
                                .setMinimumLatency(TimeUnit.SECONDS.toMillis(10))
                                .build());
    }

    /** Starts the regular checks. Does nothing if they are already planned. */
    static void schedule(Context context) {
        JobScheduler scheduler = context.getSystemService(JobScheduler.class);
        if (Updater.releasesUrl(context) == null) return;
        JobInfo planned = scheduler.getPendingJob(CHECK);
        if (planned != null && planned.getIntervalMillis() == CHECK_EVERY_MS) return;
        scheduler.schedule(
                job(context, CHECK)
                        .setPeriodic(CHECK_EVERY_MS)
                        .setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY)
                        .build());
    }

    /** Plans the next step for an update that was found. */
    static void scheduleNextStep(Context context, Updater updater) {
        JobScheduler scheduler = context.getSystemService(JobScheduler.class);
        Release release = updater.pending();
        if (release == null) {
            scheduler.cancel(DOWNLOAD);
            scheduler.cancel(INSTALL);
            scheduler.cancel(INSTALL_ONCE_CLOSED);
        } else if (!updater.isDownloaded(release)) {
            scheduler.schedule(
                    job(context, DOWNLOAD)
                            .setRequiredNetworkType(JobInfo.NETWORK_TYPE_UNMETERED)
                            .setRequiresStorageNotLow(true)
                            .build());
        } else if (installsAlone(context)) {
            scheduler.schedule(job(context, INSTALL).setRequiresDeviceIdle(true).build());
            if (updater.isOnCloseChosen()) installOnceClosed(context, 0);
        }
    }

    /** Installs a waiting update as soon as nothing of the browser is open, if that is chosen. */
    static void installOnceClosed(Context context, long delay) {
        // A moment later, because Android ends all processes of an app one second after it was swiped
        // away. A job that is starting at that moment is ended too and only tried again much later.
        // It can take half a minute anyway: Android looks for delayed jobs at most every 30 seconds.
        context.getSystemService(JobScheduler.class)
                .schedule(
                        job(context, INSTALL_ONCE_CLOSED)
                                .setMinimumLatency(delay + TimeUnit.SECONDS.toMillis(3))
                                .build());
    }

    /** Whether Android lets this app update itself without asking each time. */
    static boolean installsAlone(Context context) {
        return Build.VERSION.SDK_INT >= Build.VERSION_CODES.S
                && context.getPackageManager().canRequestPackageInstalls();
    }

    private static JobInfo.Builder job(Context context, int id) {
        return new JobInfo.Builder(id, new ComponentName(context, UpdateJob.class))
                .setPersisted(true);
    }

    @Override
    public boolean onStartJob(JobParameters parameters) {
        if (parameters.getJobId() == DOWNLOAD) mDownloadStopped = false;
        new Thread(
                        () -> {
                            boolean again = false;
                            try {
                                run(parameters.getJobId());
                            } catch (IOException | RuntimeException e) {
                                Log.w(TAG, "Job " + parameters.getJobId() + " failed", e);
                                // Android refuses to repeat jobs that wait for an unused phone.
                                // The next check plans those again.
                                again = parameters.getJobId() == DOWNLOAD;
                            }
                            jobFinished(parameters, again);
                        },
                        "DrystoneUpdater")
                .start();
        return true;
    }

    @Override
    public boolean onStopJob(JobParameters parameters) {
        if (parameters.getJobId() != DOWNLOAD) return false;
        mDownloadStopped = true;
        return true;
    }

    private void run(int id) throws IOException {
        Updater updater = new Updater(this);
        switch (id) {
            case CHECK:
            case CHECK_NOW:
                try {
                    updater.check();
                } finally {
                    updater.cleanUp();
                    scheduleNextStep(this, updater);
                    remind(updater);
                }
                break;
            case DOWNLOAD:
                Release found = updater.pending();
                if (found == null) return;
                updater.download(found, () -> mDownloadStopped, bytes -> {});
                if (installsAlone(this)) {
                    scheduleNextStep(this, updater);
                } else {
                    UpdateNotification.showReady(this, found);
                }
                break;
            case INSTALL:
                Release release = updater.pending();
                if (release == null || !updater.isDownloaded(release)) return;
                // Installing ends the app, and someone may be listening to music in it.
                if (isInUse(this) || updater.wasStoppedLately(release)) return;
                updater.install(release, false, () -> false);
                break;
            case INSTALL_ONCE_CLOSED:
                Release waiting = updater.pending();
                if (waiting == null
                        || !updater.isDownloaded(waiting)
                        || !updater.isOnCloseChosen()
                        || !installsAlone(this)
                        || updater.wasStoppedLately(waiting)
                        || updater.neededUserLately(waiting)) {
                    return;
                }
                boolean handedOver = false;
                try {
                    if (isClosed(this)) {
                        updater.install(waiting, false, () -> hasTask(this));
                        handedOver = true;
                    }
                } finally {
                    if (!handedOver) installOnceClosed(this, LOOK_EVERY_MS);
                }
                break;
            default:
                break;
        }
    }

    /** Whether the browser is in the list of recent apps, visible or not. */
    static boolean hasTask(Context context) {
        return !context.getSystemService(ActivityManager.class).getAppTasks().isEmpty();
    }

    /** Whether nothing of the browser is open or at work. Gives it a few seconds to end. */
    private static boolean isClosed(Context context) {
        for (int i = 0; i < 20; i++) {
            if (hasTask(context)) return false;
            if (!isInUse(context)) return true;
            SystemClock.sleep(500);
        }
        return false;
    }

    /** Whether another process of this app is visible, plays something or downloads. */
    static boolean isInUse(Context context) {
        ActivityManager manager = context.getSystemService(ActivityManager.class);
        for (ActivityManager.RunningAppProcessInfo process : manager.getRunningAppProcesses()) {
            if (process.uid == Process.myUid()
                    && process.pid != Process.myPid()
                    && process.importance
                            < ActivityManager.RunningAppProcessInfo.IMPORTANCE_SERVICE) {
                return true;
            }
        }
        return false;
    }

    private void remind(Updater updater) {
        // The browser shows both as well, because notifications may be switched off.
        Release release = updater.pending();
        if (isOutdated(this)) {
            UpdateNotification.showOutdated(this);
        } else if (release != null && UpdateStatus.read(this).overdue != null) {
            UpdateNotification.showReady(this, release);
        }
    }

    /**
     * Whether the last update was too long ago. It does not matter why, or whether a newer release
     * is known, because someone who controls the releases could announce ones that never install.
     */
    static boolean isOutdated(Context context) {
        long updated = Updater.installed(context).lastUpdateTime;
        return System.currentTimeMillis() - updated > OUTDATED_AFTER_MS;
    }
}
