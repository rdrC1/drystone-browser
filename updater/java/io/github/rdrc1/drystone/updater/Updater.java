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
import java.util.concurrent.TimeUnit;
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
 * <p>All of this runs in a process of its own and does not use the browser's native code. If a
 * version of the browser crashes at the start, it can usually still be replaced by a repaired one.
 * Only Chromium's Application class also runs in this process, so every release is tested for
 * whether its updater works, see scripts/check_updater.sh.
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
    /** Less than a day, so that the phone can try again every night. */
    private static final long STOPPED_PAUSE_MS = TimeUnit.HOURS.toMillis(20);

    private static final String PREF_RELEASE = "release";
    private static final String PREF_WAITING_SINCE = "waiting_since";
    private static final String PREF_CHECKED = "checked";
    private static final String PREF_FAILURES = "failures";
    private static final String PREF_FAILED_VERSION = "failed_version";
    private static final String PREF_STOPPED_VERSION = "stopped_version";
    private static final String PREF_STOPPED_AT = "stopped_at";
    private static final String PREF_BY_HAND = "by_hand";
    private static final String PREF_ON_CLOSE = "on_close";
    private static final String PREF_HANDED_OVER = "handed_over";
    private static final String PREF_USER_VERSION = "user_version";
    private static final String PREF_USER_AT = "user_at";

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
        return installed(mContext);
    }

    /**
     * The installed version. The browser may only use static methods of this class, because the
     * constructor opens settings that belong to the updater's process.
     */
    static PackageInfo installed(Context context) {
        try {
            return context.getPackageManager().getPackageInfo(context.getPackageName(), 0);
        } catch (PackageManager.NameNotFoundException e) {
            throw new IllegalStateException(e);
        }
    }

    /**
     * The installed version as the releases name it. Android's version name is Chromium's alone, and
     * the last two digits of the version code count our releases of the same Chromium.
     */
    static String installedVersion(Context context) {
        PackageInfo installed = installed(context);
        String name = installed.versionName;
        long code = installed.getLongVersionCode();
        long revision = code % 100;
        if (revision == 0 || !name.matches("\\d+\\.\\d+\\.\\d+\\.\\d+")) return name;
        String[] parts = name.split("\\.");
        // Only if the version code follows Chromium's scheme for this version name.
        boolean release = code / 100 == Long.parseLong(parts[2]) * 1000 + Long.parseLong(parts[3]);
        return release ? name + "-" + revision : name;
    }

    /** The release found by the last check if it is newer than the installed one, or null. */
    Release newer() {
        String json = mPrefs.getString(PREF_RELEASE, null);
        if (json == null) return null;
        try {
            Release release = new Release(json);
            return release.versionCode > installed().getLongVersionCode() ? release : null;
        } catch (JSONException e) {
            return null;
        }
    }

    /** Like {@link #newer}, but null if we gave up on that release. */
    Release pending() {
        Release release = newer();
        return release == null || failures(release) >= MAX_FAILURES ? null : release;
    }

    /** Tries a release again that we gave up on. */
    void forgetFailures() {
        mPrefs.edit().remove(PREF_FAILED_VERSION).remove(PREF_FAILURES).commit();
        tellBrowser();
    }

    /** Whether the user wants waiting updates to be installed when the browser is closed. */
    boolean isOnCloseChosen() {
        return mPrefs.getBoolean(PREF_ON_CLOSE, false);
    }

    void chooseOnClose(boolean chosen) {
        mPrefs.edit().putBoolean(PREF_ON_CLOSE, chosen).commit();
        tellBrowser();
    }

    /** When Android got the update that was just installed, or 0 if it is not ours. Only once. */
    long takeHandedOver() {
        long time = mPrefs.getLong(PREF_HANDED_OVER, 0);
        mPrefs.edit().remove(PREF_HANDED_OVER).commit();
        return isRecent(time) ? time : 0;
    }

    /** Whether something happened so lately that someone may still wait for the result. */
    private static boolean isRecent(long time) {
        long since = System.currentTimeMillis() - time;
        // Negative after the clock was set back.
        return since >= 0 && since < TimeUnit.MINUTES.toMillis(10);
    }

    /** Remembers that Android wanted to ask the user, although nobody was there to answer. */
    void needsUser(long versionCode) {
        mPrefs.edit()
                .putLong(PREF_USER_VERSION, versionCode)
                .putLong(PREF_USER_AT, System.currentTimeMillis())
                .commit();
    }

    /** Whether trying again now would only lead to the same question. */
    boolean neededUserLately(Release release) {
        long since = System.currentTimeMillis() - mPrefs.getLong(PREF_USER_AT, 0);
        return mPrefs.getLong(PREF_USER_VERSION, 0) == release.versionCode
                && since >= 0
                && since < STOPPED_PAUSE_MS;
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
        // Not for every new release, or frequent releases would keep the reminder away.
        if (newer() == null) editor.putLong(PREF_WAITING_SINCE, System.currentTimeMillis());
        editor.putString(PREF_RELEASE, release.toString()).commit();
        tellBrowser();
        // scripts/check_updater.sh waits for this line.
        Log.i(TAG, "Newest release: " + release.versionCode);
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
            tellBrowser();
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
                // 416: the file on GitHub ends before the announced size.
                if (answer == 416) throw wrongSize(release, part);
                throw new IOException("Answer " + answer);
            }
            long rest = connection.getContentLengthLong();
            if (rest != -1 && have + rest != release.size) throw wrongSize(release, part);
            try (InputStream in = connection.getInputStream();
                    FileOutputStream out = new FileOutputStream(part, have > 0)) {
                byte[] buffer = new byte[64 * 1024];
                for (int n; (n = in.read(buffer)) != -1; ) {
                    if (stop.getAsBoolean()) throw new IOException("Stopped");
                    have += n;
                    if (have > release.size) throw wrongSize(release, part);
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

    private IOException wrongSize(Release release, File part) {
        part.delete();
        countFailure(release);
        return new IOException("The download does not have the announced size");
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
     *
     * @param byHand whether someone is waiting for it and wants to go on afterwards.
     * @param stop is asked now and then whether to give up, until Android has everything.
     */
    void install(Release release, boolean byHand, BooleanSupplier stop) throws IOException {
        synchronized (sLock) {
            mPrefs.edit()
                    .putLong(PREF_BY_HAND, byHand ? System.currentTimeMillis() : 0)
                    .commit();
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
                    unpack(release, out, stop);
                    session.fsync(out);
                }
                if (stop.getAsBoolean()) throw new IOException("Stopped");
                mPrefs.edit().putLong(PREF_HANDED_OVER, System.currentTimeMillis()).commit();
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

    private void unpack(Release release, OutputStream out, BooleanSupplier stop)
            throws IOException {
        long total = 0;
        int reads = 0;
        try (InputStream in =
                new GZIPInputStream(new FileInputStream(downloaded(release)), 64 * 1024)) {
            byte[] buffer = new byte[64 * 1024];
            for (int n; (n = in.read(buffer)) != -1; ) {
                total += n;
                if (total > release.apkSize) break;
                if (++reads % 100 == 0 && stop.getAsBoolean()) throw new IOException("Stopped");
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

    /** Whether the update that was just installed was started by hand. Only true once. */
    boolean wasByHand() {
        long time = mPrefs.getLong(PREF_BY_HAND, 0);
        mPrefs.edit().remove(PREF_BY_HAND).commit();
        return isRecent(time);
    }

    /** Remembers that Google Play Protect did not let a version through, or got no answer. */
    void installStopped(long versionCode) {
        mPrefs.edit()
                .putLong(PREF_STOPPED_VERSION, versionCode)
                .putLong(PREF_STOPPED_AT, System.currentTimeMillis())
                .commit();
        tellBrowser();
    }

    boolean wasStopped(Release release) {
        return mPrefs.getLong(PREF_STOPPED_VERSION, 0) == release.versionCode;
    }

    /** Whether to wait before the same question comes up again without anyone asking for it. */
    boolean wasStoppedLately(Release release) {
        long since = System.currentTimeMillis() - mPrefs.getLong(PREF_STOPPED_AT, 0);
        // Negative after the clock was set back.
        return wasStopped(release) && since >= 0 && since < STOPPED_PAUSE_MS;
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
        tellBrowser();
        Log.w(TAG, "Version " + release.versionCode + " failed " + failures + " times");
    }

    private void tellBrowser() {
        String json = mPrefs.getString(PREF_RELEASE, null);
        if (json == null) return;
        try {
            Release newest = new Release(json);
            UpdateStatus.write(
                    mContext,
                    newest,
                    failures(newest) >= MAX_FAILURES,
                    wasStopped(newest),
                    isDownloaded(newest),
                    isOnCloseChosen(),
                    lastChecked(),
                    mPrefs.getLong(PREF_WAITING_SINCE, 0));
        } catch (JSONException e) {
            Log.w(TAG, "Cannot read the last answer", e);
        }
    }

    private void deleteFilesExcept(File keep) {
        File[] files = folder().listFiles();
        if (files == null) return;
        for (File file : files) {
            if (!file.equals(keep)) file.delete();
        }
    }
}
