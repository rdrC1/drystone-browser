// Copyright 2026 The Drystone Authors
// Use of this source code is governed by a BSD-style license that can be
// found in the LICENSE file.

package io.github.rdrc1.drystone.updater;

import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.ApplicationInfo;
import android.content.pm.PackageInfo;
import android.content.pm.PackageInstaller;
import android.content.pm.PackageManager;
import android.os.Build;
import android.util.Log;

import org.json.JSONException;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.function.BooleanSupplier;
import java.util.function.LongConsumer;
import java.util.zip.GZIPInputStream;
import java.util.zip.ZipException;

/**
 * Finds, downloads and installs new versions of this app from its releases on GitHub.
 *
 * <p>What keeps updates safe is Android itself: it only installs an update that is signed with the
 * same key as the installed app and does not have a lower version code. The checksum here only
 * finds broken downloads early.
 *
 * <p>All of this runs in a process of its own and uses nothing from the browser. If a version of
 * the browser crashes at the start, it can still be replaced by a repaired one.
 *
 * <p>The methods that use the network or the disk must not be called on the main thread.
 */
final class Updater {
    private static final String TAG = "DrystoneUpdater";

    /** The releases page. Only in apps with the final signing key, others cannot be updated. */
    private static final String RELEASES = "io.github.rdrc1.drystone.updater.RELEASES";

    private static final int TIMEOUT_MS = 30_000;
    private static final int MAX_MANIFEST_BYTES = 64 * 1024;
    private static final int MAX_FAILURES = 3;

    private static final String PREF_RELEASE = "release";
    private static final String PREF_FOUND = "found";
    private static final String PREF_CHECKED = "checked";
    private static final String PREF_FAILURES = "failures";
    private static final String PREF_FAILED_VERSION = "failed_version";

    /** Held while files are written or installed, because a job and the screen could both do it. */
    private static final Object sLock = new Object();

    private final Context mContext;
    private final SharedPreferences mPrefs;

    Updater(Context context) {
        mContext = context.getApplicationContext();
        mPrefs = mContext.getSharedPreferences("drystone_updater", Context.MODE_PRIVATE);
    }

    /** Address of the releases page, or null if this app does not update itself. */
    static String releasesUrl(Context context) {
        try {
            ApplicationInfo info =
                    context.getPackageManager()
                            .getApplicationInfo(
                                    context.getPackageName(), PackageManager.GET_META_DATA);
            return info.metaData == null ? null : info.metaData.getString(RELEASES);
        } catch (PackageManager.NameNotFoundException e) {
            throw new IllegalStateException(e);
        }
    }

    PackageInfo installed() {
        try {
            return mContext.getPackageManager().getPackageInfo(mContext.getPackageName(), 0);
        } catch (PackageManager.NameNotFoundException e) {
            throw new IllegalStateException(e);
        }
    }

    /** The update found by the last check, or null if there is none or it does not install. */
    Release pending() {
        String json = mPrefs.getString(PREF_RELEASE, null);
        if (json == null) return null;
        try {
            Release release = new Release(json);
            if (release.versionCode <= installed().getLongVersionCode()) return null;
            return failures(release) >= MAX_FAILURES ? null : release;
        } catch (JSONException e) {
            return null;
        }
    }

    /** When {@link #pending} was found. */
    long pendingSince() {
        return mPrefs.getLong(PREF_FOUND, 0);
    }

    /** Time of the last check that worked, or 0. */
    long lastChecked() {
        return mPrefs.getLong(PREF_CHECKED, 0);
    }

    /** Asks GitHub for the newest release and remembers it. */
    void check() throws IOException {
        Release release;
        try {
            release = new Release(fetchManifest());
        } catch (JSONException e) {
            throw new IOException("Cannot read update.json", e);
        }
        SharedPreferences.Editor editor = mPrefs.edit();
        editor.putLong(PREF_CHECKED, System.currentTimeMillis());
        Release known = pending();
        if (known == null || known.versionCode != release.versionCode) {
            editor.putLong(PREF_FOUND, System.currentTimeMillis());
        }
        editor.putString(PREF_RELEASE, release.toString()).commit();
    }

    private String fetchManifest() throws IOException {
        HttpURLConnection connection = open("/latest/download/update.json");
        try {
            if (connection.getResponseCode() != HttpURLConnection.HTTP_OK) {
                throw new IOException("Answer " + connection.getResponseCode());
            }
            ByteArrayOutputStream content = new ByteArrayOutputStream();
            try (InputStream in = connection.getInputStream()) {
                byte[] buffer = new byte[8192];
                for (int n; (n = in.read(buffer)) != -1; ) {
                    content.write(buffer, 0, n);
                    if (content.size() > MAX_MANIFEST_BYTES) throw new IOException("Too long");
                }
            }
            return new String(content.toByteArray(), StandardCharsets.UTF_8);
        } finally {
            connection.disconnect();
        }
    }

    private HttpURLConnection open(String path) throws IOException {
        HttpURLConnection connection =
                (HttpURLConnection) new URL(releasesUrl(mContext) + path).openConnection();
        connection.setConnectTimeout(TIMEOUT_MS);
        connection.setReadTimeout(TIMEOUT_MS);
        connection.setUseCaches(false);
        // The default names the model and Android version of the phone.
        connection.setRequestProperty("User-Agent", "Drystone");
        // Keeps the size of the download predictable, so that it can be continued.
        connection.setRequestProperty("Accept-Encoding", "identity");
        return connection;
    }

    private File folder() {
        return new File(mContext.getNoBackupFilesDir(), "updates");
    }

    private File downloaded(Release release) {
        return new File(folder(), release.sha256 + ".gz");
    }

    private File unfinished(Release release) {
        return new File(folder(), release.sha256 + ".part");
    }

    boolean isDownloaded(Release release) {
        return downloaded(release).isFile();
    }

    /**
     * Downloads an update, or the rest of it if an earlier download was interrupted.
     *
     * @param stop is asked regularly whether to give up.
     * @param progress gets the number of bytes that are there.
     */
    void download(Release release, BooleanSupplier stop, LongConsumer progress)
            throws IOException {
        synchronized (sLock) {
            if (isDownloaded(release)) return;
            File part = unfinished(release);
            deleteFilesExcept(part);
            if (!folder().isDirectory() && !folder().mkdirs()) {
                throw new IOException("Cannot create " + folder());
            }
            if (part.length() > release.size) part.delete();
            if (part.length() < release.size) receive(release, part, stop, progress);

            if (!release.sha256.equals(sha256(part))) {
                part.delete();
                countFailure(release);
                throw new IOException("The download is damaged");
            }
            if (!part.renameTo(downloaded(release))) throw new IOException("Cannot rename");
        }
    }

    private void receive(
            Release release, File part, BooleanSupplier stop, LongConsumer progress)
            throws IOException {
        long have = part.length();
        HttpURLConnection connection = open("/download/" + release.tag + "/" + release.file);
        if (have > 0) connection.setRequestProperty("Range", "bytes=" + have + "-");
        try {
            int answer = connection.getResponseCode();
            if (answer == HttpURLConnection.HTTP_OK) {
                have = 0;
            } else if (answer != HttpURLConnection.HTTP_PARTIAL) {
                // 416: what we have does not fit the file on GitHub.
                if (answer == 416) part.delete();
                throw new IOException("Answer " + answer);
            }
            try (InputStream in = connection.getInputStream();
                    FileOutputStream out = new FileOutputStream(part, have > 0)) {
                byte[] buffer = new byte[64 * 1024];
                for (int n; (n = in.read(buffer)) != -1; ) {
                    if (stop.getAsBoolean()) throw new IOException("Stopped");
                    have += n;
                    if (have > release.size) throw new IOException("Longer than announced");
                    out.write(buffer, 0, n);
                    progress.accept(have);
                }
                out.getFD().sync();
            }
            if (have < release.size) throw new IOException("The connection was cut");
        } finally {
            connection.disconnect();
        }
    }

    private static String sha256(File file) throws IOException {
        MessageDigest digest;
        try {
            digest = MessageDigest.getInstance("SHA-256");
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException(e);
        }
        try (InputStream in = new FileInputStream(file)) {
            byte[] buffer = new byte[64 * 1024];
            for (int n; (n = in.read(buffer)) != -1; ) digest.update(buffer, 0, n);
        }
        StringBuilder hex = new StringBuilder();
        for (byte b : digest.digest()) hex.append(String.format("%02x", b));
        return hex.toString();
    }

    /**
     * Hands a downloaded update to Android. Android then ends this app and replaces it, or tells
     * {@link InstallResultReceiver} why not. An update is replaced completely or not at all.
     */
    void install(Release release) throws IOException {
        synchronized (sLock) {
            PackageInstaller installer = mContext.getPackageManager().getPackageInstaller();
            abandonSessions(installer);

            PackageInstaller.SessionParams params =
                    new PackageInstaller.SessionParams(
                            PackageInstaller.SessionParams.MODE_FULL_INSTALL);
            // Android refuses an APK of any other app.
            params.setAppPackageName(mContext.getPackageName());
            params.setSize(release.apkSize);
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                params.setRequireUserAction(
                        PackageInstaller.SessionParams.USER_ACTION_NOT_REQUIRED);
            }
            int id = installer.createSession(params);
            boolean committed = false;
            try (PackageInstaller.Session session = installer.openSession(id)) {
                try (OutputStream out = session.openWrite("base.apk", 0, release.apkSize)) {
                    unpack(release, out);
                    session.fsync(out);
                }
                Intent result =
                        new Intent(mContext, InstallResultReceiver.class)
                                .putExtra(
                                        InstallResultReceiver.EXTRA_VERSION, release.versionCode);
                // Android adds the result to the intent, so it has to be mutable.
                int mutable =
                        Build.VERSION.SDK_INT >= Build.VERSION_CODES.S
                                ? PendingIntent.FLAG_MUTABLE
                                : 0;
                session.commit(
                        PendingIntent.getBroadcast(
                                        mContext,
                                        0,
                                        result,
                                        PendingIntent.FLAG_UPDATE_CURRENT | mutable)
                                .getIntentSender());
                committed = true;
            } finally {
                if (!committed) installer.abandonSession(id);
            }
        }
    }

    private void unpack(Release release, OutputStream out) throws IOException {
        long total = 0;
        try (InputStream in =
                new GZIPInputStream(new FileInputStream(downloaded(release)), 64 * 1024)) {
            byte[] buffer = new byte[64 * 1024];
            for (int n; (n = in.read(buffer)) != -1; ) {
                total += n;
                if (total > release.apkSize) break;
                out.write(buffer, 0, n);
            }
        } catch (ZipException e) {
            total = -1;
        }
        if (total != release.apkSize) {
            deleteFilesExcept(null);
            countFailure(release);
            throw new IOException("The APK does not have the announced size");
        }
    }

    /** Removes what an interrupted installation left behind. */
    private static void abandonSessions(PackageInstaller installer) {
        for (PackageInstaller.SessionInfo session : installer.getMySessions()) {
            try {
                installer.abandonSession(session.getSessionId());
            } catch (SecurityException e) {
                Log.w(TAG, "Cannot remove an old installation", e);
            }
        }
    }

    /** Removes everything that is no longer needed once an update is installed. */
    void cleanUp() {
        synchronized (sLock) {
            if (pending() == null) deleteFilesExcept(null);
        }
    }

    /** Remembers that Android refused a version, and gives up on it after a few attempts. */
    void installFailed(long versionCode) {
        Release release = pending();
        if (release != null && release.versionCode == versionCode) countFailure(release);
        cleanUp();
    }

    private int failures(Release release) {
        return mPrefs.getLong(PREF_FAILED_VERSION, 0) == release.versionCode
                ? mPrefs.getInt(PREF_FAILURES, 0)
                : 0;
    }

    private void countFailure(Release release) {
        int failures = failures(release) + 1;
        mPrefs.edit()
                .putLong(PREF_FAILED_VERSION, release.versionCode)
                .putInt(PREF_FAILURES, failures)
                .commit();
        Log.w(TAG, "Version " + release.versionCode + " failed " + failures + " times");
    }

    private void deleteFilesExcept(File keep) {
        File[] files = folder().listFiles();
        if (files == null) return;
        for (File file : files) {
            if (!file.equals(keep)) file.delete();
        }
    }
}
