// Copyright 2026 The Drystone Authors
// Use of this source code is governed by a BSD-style license that can be
// found in the LICENSE file.

package io.github.rdrc1.drystone.safebrowsing;

import android.content.Context;
import android.content.SharedPreferences;

import org.chromium.base.Log;
import org.chromium.build.annotations.NullMarked;
import org.chromium.build.annotations.Nullable;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;

/**
 * Downloads the two files with dangerous sites and keeps the last good ones: a large one with
 * everything, and a small one with what was added in the last days. Everybody gets the same files,
 * so nobody learns from this which sites someone visits.
 *
 * <p>Must not be used on the main thread.
 */
@NullMarked
final class DangerListStore {
    private static final String TAG = "DangerList";

    /** The large file. */
    static final String SITES = "sites";

    /** The small file. */
    static final String NEW = "new";

    private static final String ADDRESS =
            "https://raw.githubusercontent.com/rdrC1/drystone-browser/";
    private static final int TIMEOUT_MS = 30_000;

    private static final String PREFS = "drystone_danger_list";
    private static final String PREF_ENABLED = "enabled";
    private static final String PREF_CHECKED = "checked_";
    private static final String PREF_ETAG = "etag_";
    private static final String PREF_REFUSED = "refused_";

    /** Held while files are written, because two jobs could run at once. */
    private static final Object sLock = new Object();

    private final Context mContext;
    private final SharedPreferences mPrefs;

    DangerListStore(Context context) {
        mContext = context.getApplicationContext();
        mPrefs = mContext.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }

    boolean isEnabled() {
        return mPrefs.getBoolean(PREF_ENABLED, true);
    }

    void setEnabled(boolean enabled) {
        mPrefs.edit().putBoolean(PREF_ENABLED, enabled).apply();
    }

    /** Time of the last successful check for a newer file, or 0. */
    long lastChecked(String name) {
        return mPrefs.getLong(PREF_CHECKED + name, 0);
    }

    private File file(String name) {
        return new File(mContext.getNoBackupFilesDir(), "danger_list/" + name + ".bin");
    }

    private static String address(String name) {
        String branch = name.equals(SITES) ? "dangerous-sites" : "dangerous-sites-new";
        return ADDRESS + branch + "/" + name + ".bin.z";
    }

    /** The file on the phone, or null if there is none that works. */
    @Nullable DangerList load(String name) {
        File file = file(name);
        if (!file.isFile()) return null;
        try {
            return new DangerList(file);
        } catch (IOException | RuntimeException e) {
            Log.w(TAG, "The list on the phone cannot be used", e);
            return null;
        }
    }

    /** Fetches a newer file if there is one. Without success, the old one stays. */
    void update(String name) throws IOException {
        synchronized (sLock) {
            // Room for the packed and the unpacked file. Without it, each try would download in vain.
            if (mContext.getNoBackupFilesDir().getUsableSpace() < 2L * DangerList.MAX_BYTES) {
                throw new IOException("Not enough free space");
            }
            DangerList old = load(name);
            HttpURLConnection connection =
                    (HttpURLConnection) new URL(address(name)).openConnection();
            connection.setConnectTimeout(TIMEOUT_MS);
            connection.setReadTimeout(TIMEOUT_MS);
            connection.setUseCaches(false);
            // The default names the model and Android version of the phone.
            connection.setRequestProperty("User-Agent", "Drystone");
            connection.setRequestProperty("Accept-Encoding", "identity");
            // Neither the file that we have again, nor one that we refused.
            String known = old == null ? null : mPrefs.getString(PREF_ETAG + name, null);
            String refused = mPrefs.getString(PREF_REFUSED + name, null);
            if (known != null && refused != null) {
                connection.setRequestProperty("If-None-Match", known + ", " + refused);
            } else if (known != null || refused != null) {
                connection.setRequestProperty("If-None-Match", known != null ? known : refused);
            }
            try {
                int answer = connection.getResponseCode();
                if (answer == HttpURLConnection.HTTP_OK) {
                    replace(name, old, connection);
                } else if (answer != HttpURLConnection.HTTP_NOT_MODIFIED) {
                    throw new IOException("Answer " + answer);
                }
            } finally {
                connection.disconnect();
            }
            mPrefs.edit().putLong(PREF_CHECKED + name, System.currentTimeMillis()).apply();
        }
    }

    private void replace(String name, @Nullable DangerList old, HttpURLConnection connection)
            throws IOException {
        File file = file(name);
        File folder = file.getParentFile();
        if (folder == null || (!folder.isDirectory() && !folder.mkdirs())) {
            throw new IOException("Cannot create the folder");
        }
        File packed = new File(folder, name + ".packed");
        File part = new File(folder, name + ".part");
        try {
            try (InputStream in = connection.getInputStream();
                    FileOutputStream out = new FileOutputStream(packed)) {
                DangerList.copy(in, out);
            }
            String etag = connection.getHeaderField("ETag");
            DangerList list;
            try {
                DangerList.unpack(packed, part);
                list = new DangerList(part);
                list.verify();
                checkTime(list, old);
            } catch (IOException e) {
                // The file may be good, but there was no room to unpack it.
                if (folder.getUsableSpace() < DangerList.MAX_BYTES) throw e;
                // It would be the same file the next time.
                mPrefs.edit()
                        .putString(PREF_REFUSED + name, etag)
                        .putLong(PREF_CHECKED + name, System.currentTimeMillis())
                        .apply();
                throw e;
            }
            // The old file stays readable for those who have it open.
            if (!part.renameTo(file)) throw new IOException("Cannot rename");
            mPrefs.edit().putString(PREF_ETAG + name, etag).remove(PREF_REFUSED + name).apply();
            Log.i(TAG, "%s.bin made at %d", name, list.made);
        } finally {
            packed.delete();
            part.delete();
        }
    }

    private static void checkTime(DangerList list, @Nullable DangerList old) throws IOException {
        long now = System.currentTimeMillis();
        if (list.isFromTheFuture(now)) throw new IOException("Made in the future");
        if (old != null && !old.isFromTheFuture(now) && list.made < old.made) {
            throw new IOException("Older than ours");
        }
    }
}
