// Copyright 2026 The Drystone Authors
// Use of this source code is governed by a BSD-style license that can be
// found in the LICENSE file.

package io.github.rdrc1.drystone.updater;

import android.content.Context;
import android.util.Log;

import org.json.JSONException;
import org.json.JSONObject;

import java.io.File;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.concurrent.TimeUnit;

/**
 * What the browser may say about the updates. The updater writes what it knows into a file,
 * because shared preferences do not work between processes. How old that knowledge is, and which
 * version is installed, only counts when somebody reads it.
 */
public final class UpdateStatus {
    /** Only {@link #CURRENT} means that everything is fine. */
    public enum State {
        /** The last check worked, was not long ago, and found nothing newer. */
        CURRENT,
        /** A newer version is known and will be installed. */
        WAITING,
        /** The updater gave up on the newest version. */
        FAILED,
        /** Nothing was installed for so long that something must be wrong. */
        OUTDATED,
        /** There was no check that worked, or not lately. */
        UNKNOWN
    }

    private static final String TAG = "DrystoneUpdater";
    private static final long REMIND_AFTER_MS = TimeUnit.DAYS.toMillis(3);
    /** Checks run every six hours, but phones can be offline or switched off for a while. */
    private static final long CHECK_IS_OLD_AFTER_MS = TimeUnit.DAYS.toMillis(3);

    public final State state;
    public final String title;
    public final String summary;

    /** Version that has been waiting for so long that the user should know, or null. */
    final String overdue;

    /** Whether Google Play Protect stopped the version that is waiting. */
    final boolean stopped;

    private UpdateStatus(State state, String title, String summary, String overdue) {
        this(state, title, summary, overdue, false);
    }

    private UpdateStatus(
            State state, String title, String summary, String overdue, boolean stopped) {
        this.state = state;
        this.title = title;
        this.summary = summary;
        this.overdue = overdue;
        this.stopped = stopped;
    }

    private static File file(Context context) {
        return new File(context.getNoBackupFilesDir(), "update_status");
    }

    /** Remembers the result of the last check that worked. */
    static void write(
            Context context,
            Release newest,
            boolean gaveUp,
            boolean stopped,
            long checked,
            long waitingSince) {
        File file = file(context);
        File unfinished = new File(file.getPath() + ".new");
        try {
            String text =
                    new JSONObject()
                            .put("versionCode", newest.versionCode)
                            .put("versionName", newest.versionName)
                            .put("gaveUp", gaveUp)
                            .put("stopped", stopped)
                            .put("checked", checked)
                            .put("waitingSince", waitingSince)
                            .toString();
            Files.write(unfinished.toPath(), text.getBytes(StandardCharsets.UTF_8));
            if (!unfinished.renameTo(file)) throw new IOException("Cannot rename");
        } catch (IOException | JSONException e) {
            Log.w(TAG, "Cannot save the status", e);
        }
    }

    /** Reads the current status. */
    static UpdateStatus read(Context context) {
        JSONObject known = null;
        try {
            if (file(context).isFile()) {
                byte[] text = Files.readAllBytes(file(context).toPath());
                known = new JSONObject(new String(text, StandardCharsets.UTF_8));
            }
        } catch (IOException | JSONException e) {
            Log.w(TAG, "Cannot read the status", e);
        }

        long now = System.currentTimeMillis();
        long installed = new Updater(context).installed().getLongVersionCode();
        String version = known == null ? null : known.optString("versionName");
        boolean newer = known != null && known.optLong("versionCode") > installed;
        boolean gaveUp = newer && known.optBoolean("gaveUp");
        boolean waiting = newer && !gaveUp;
        String overdue =
                waiting && now - known.optLong("waitingSince") > REMIND_AFTER_MS ? version : null;

        // First of all, because it does not depend on anything the releases page says.
        if (UpdateJob.isOutdated(context)) {
            return new UpdateStatus(
                    State.OUTDATED,
                    context.getString(R.string.drystone_update_outdated_title),
                    context.getString(R.string.drystone_update_outdated_dialog),
                    overdue);
        }
        if (gaveUp) {
            return new UpdateStatus(
                    State.FAILED,
                    context.getString(R.string.drystone_update_gave_up, version),
                    context.getString(R.string.drystone_update_gave_up_text),
                    null);
        }
        if (waiting) {
            boolean stopped = known.optBoolean("stopped");
            return new UpdateStatus(
                    State.WAITING,
                    context.getString(R.string.drystone_update_found, version),
                    context.getString(
                            stopped
                                    ? R.string.drystone_update_stopped_details
                                    : UpdateJob.installsAlone(context)
                                            ? R.string.drystone_update_found_text
                                            : R.string.drystone_update_found_by_hand),
                    overdue,
                    stopped);
        }
        if (known == null) {
            return new UpdateStatus(
                    State.UNKNOWN,
                    context.getString(R.string.drystone_update_never_checked),
                    context.getString(R.string.drystone_update_unknown_text),
                    null);
        }
        long age = now - known.optLong("checked");
        // Negative after the clock was set back.
        if (age > CHECK_IS_OLD_AFTER_MS || age < 0) {
            return new UpdateStatus(
                    State.UNKNOWN,
                    context.getString(R.string.drystone_update_old_check),
                    context.getString(R.string.drystone_update_unknown_text),
                    null);
        }
        return new UpdateStatus(
                State.CURRENT,
                context.getString(R.string.drystone_update_newest),
                context.getString(
                        R.string.drystone_update_installed_version,
                        new Updater(context).installed().versionName),
                null);
    }
}
