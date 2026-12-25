// Copyright 2026 The Drystone Authors
// Use of this source code is governed by a BSD-style license that can be
// found in the LICENSE file.

package io.github.rdrc1.drystone.updater;

import android.content.Context;
import android.util.Log;

import java.io.File;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;

/**
 * Tells the browser which update has been waiting for too long. It is a file, because shared
 * preferences do not work between processes.
 */
final class Reminder {
    private static final String TAG = "DrystoneUpdater";

    private Reminder() {}

    private static File file(Context context) {
        return new File(context.getNoBackupFilesDir(), "waiting_update");
    }

    /** Remembers the version that is waiting, or null for none. */
    static void write(Context context, String versionName) {
        File file = file(context);
        if (versionName == null) {
            file.delete();
            return;
        }
        try {
            Files.write(file.toPath(), versionName.getBytes(StandardCharsets.UTF_8));
        } catch (IOException e) {
            Log.w(TAG, "Cannot remember the update", e);
        }
    }

    /** Returns the version that is waiting, or null. */
    static String read(Context context) {
        File file = file(context);
        if (!file.isFile()) return null;
        try {
            return new String(Files.readAllBytes(file.toPath()), StandardCharsets.UTF_8);
        } catch (IOException e) {
            return null;
        }
    }
}
