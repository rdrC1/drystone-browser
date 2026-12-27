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

    /** Version that is downloaded and only has to be installed, or null. */
    final String downloaded;

    private UpdateStatus(
            State state, String title, String summary, String overdue, String downloaded) {
        this.state = state;
        this.title = title;
        this.summary = summary;
        this.overdue = overdue;
        this.downloaded = downloaded;
    }

    private static File file(Context context) {
        return new File(context.getNoBackupFilesDir(), "update_status");
    }

    /**
     * Remembers the result of the last check that worked. Two jobs can get here at the same time,
     * and both use the same unfinished file.
     */
    static synchronized void write(
            Context context,
            Release newest,
            boolean gaveUp,
            boolean stopped,
            boolean downloaded,
            boolean onClose,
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
                            .put("downloaded", downloaded)
                            .put("onClose", onClose)
                            .put("checked", checked)
                            .put("waitingSince", waitingSince)
                            .toString();
            Files.write(unfinished.toPath(), text.getBytes(StandardCharsets.UTF_8));
            if (!unfinished.renameTo(file)) throw new IOException("Cannot rename");
        } catch (IOException | JSONException e) {
            Log.w(TAG, "Cannot save the status", e);
        }
    }

    /** What the updater wrote last, or null. */
    private static JSONObject known(Context context) {
        try {
            if (!file(context).isFile()) return null;
            byte[] text = Files.readAllBytes(file(context).toPath());
            return new JSONObject(new String(text, StandardCharsets.UTF_8));
        } catch (IOException | JSONException e) {
            Log.w(TAG, "Cannot read the status", e);
            return null;
        }
    }

    /** Whether the regular checks do not run as they should, for example after a forced stop. */
    static boolean isCheckDue(Context context) {
        JSONObject known = known(context);
        if (known == null) return true;
        long age = System.currentTimeMillis() - known.optLong("checked");
        // Negative after the clock was set back.
        return age > UpdateJob.CHECK_EVERY_MS || age < 0;
    }

    private static boolean isOnClose(Context context, JSONObject known) {
        return known != null && known.optBoolean("onClose") && UpdateJob.installsAlone(context);
    }

    /** Whether an update is there that will be installed when the browser is closed. */
    static boolean installsOnClose(Context context) {
        return isOnClose(context, known(context)) && read(context).downloaded != null;
    }

    /** Reads the current status. */
    static UpdateStatus read(Context context) {
        JSONObject known = known(context);
        long now = System.currentTimeMillis();
        long installed = Updater.installed(context).getLongVersionCode();
        String version = known == null ? null : known.optString("versionName");
        boolean newer = known != null && known.optLong("versionCode") > installed;
        boolean gaveUp = newer && known.optBoolean("gaveUp");
        boolean waiting = newer && !gaveUp;
        String downloaded = waiting && known.optBoolean("downloaded") ? version : null;
        String overdue =
                waiting && now - known.optLong("waitingSince") > REMIND_AFTER_MS ? version : null;

        // First of all, because it does not depend on anything the releases page says.
        if (UpdateJob.isOutdated(context)) {
            return new UpdateStatus(
                    State.OUTDATED,
                    context.getString(R.string.drystone_update_outdated_title),
                    context.getString(R.string.drystone_update_outdated_dialog),
                    overdue,
                    downloaded);
        }
        if (gaveUp) {
            return new UpdateStatus(
                    State.FAILED,
                    context.getString(R.string.drystone_update_gave_up, version),
                    context.getString(R.string.drystone_update_gave_up_text),
                    null,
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
                                    : isOnClose(context, known)
                                            ? R.string.drystone_update_found_on_close
                                            : UpdateJob.installsAlone(context)
                                                    ? R.string.drystone_update_found_text
                                                    : R.string.drystone_update_found_by_hand),
                    overdue,
                    downloaded);
        }
        if (known == null) {
            return new UpdateStatus(
                    State.UNKNOWN,
                    context.getString(R.string.drystone_update_never_checked),
                    context.getString(R.string.drystone_update_unknown_text),
                    null,
                    null);
        }
        long age = now - known.optLong("checked");
        // Negative after the clock was set back.
        if (age > CHECK_IS_OLD_AFTER_MS || age < 0) {
            return new UpdateStatus(
                    State.UNKNOWN,
                    context.getString(R.string.drystone_update_old_check),
                    context.getString(R.string.drystone_update_unknown_text),
                    null,
                    null);
        }
        return new UpdateStatus(
                State.CURRENT,
                context.getString(R.string.drystone_update_newest),
                context.getString(
                        R.string.drystone_update_installed_version,
                        Updater.installed(context).versionName),
                null,
                null);
    }
}
