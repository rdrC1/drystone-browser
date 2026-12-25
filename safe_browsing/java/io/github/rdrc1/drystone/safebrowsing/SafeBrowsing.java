// Copyright 2026 The Drystone Authors
// Use of this source code is governed by a BSD-style license that can be
// found in the LICENSE file.

package io.github.rdrc1.drystone.safebrowsing;

import android.content.Context;
import android.net.Uri;
import android.os.SystemClock;
import android.text.format.DateUtils;

import org.chromium.base.ContextUtils;
import org.chromium.base.Log;
import org.chromium.build.annotations.NullMarked;
import org.chromium.build.annotations.Nullable;
import org.chromium.components.safe_browsing.SafeBrowsingApiBridge;
import org.chromium.components.safe_browsing.SafeBrowsingApiHandler;

import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;

/**
 * Answers Chromium's question whether a page is dangerous from a list on the phone. In Google's
 * Chrome this is the connection to Google Play services.
 */
@NullMarked
public final class SafeBrowsing implements SafeBrowsingApiHandler {
    private static final String TAG = "DangerList";

    /** Chromium's number for a site that tries to trick people, see SafeBrowsingJavaThreatType. */
    private static final int THREAT_SOCIAL_ENGINEERING = 2;

    /** New dangerous sites appear every day, so after this time the list is not much use. */
    private static final long OLD_AFTER_MS = TimeUnit.DAYS.toMillis(14);

    /** One thread for everything that touches the lists, so that questions wait for them. */
    private static final ExecutorService sThread =
            Executors.newSingleThreadExecutor(task -> new Thread(task, "DangerList"));

    /** Everything, but up to a week old on a connection with a data limit. */
    private static volatile @Nullable DangerList sList;

    /** What was added in the last days. */
    private static volatile @Nullable DangerList sNewList;

    private @Nullable Observer mObserver;

    private SafeBrowsing() {}

    /**
     * Connects the list to Chromium. Call it before the first page loads: Chromium stops asking
     * for good if nobody answers its first question.
     */
    public static void start() {
        SafeBrowsingApiBridge.setSafeBrowsingApiHandler(new SafeBrowsing());
        Context context = ContextUtils.getApplicationContext();
        sThread.execute(
                () -> {
                    DangerListStore store = new DangerListStore(context);
                    sList = store.load(DangerListStore.SITES);
                    sNewList = store.load(DangerListStore.NEW);
                    DangerListJob.schedule(context);
                });
    }

    /** Tells the download whether the user wants warnings. Chromium keeps the setting itself. */
    public static void setEnabled(boolean enabled) {
        Context context = ContextUtils.getApplicationContext();
        sThread.execute(
                () -> {
                    new DangerListStore(context).setEnabled(enabled);
                    DangerListJob.schedule(context);
                });
    }

    static void useNewList(DangerListStore store, String name) {
        sThread.execute(
                () -> {
                    DangerList list = store.load(name);
                    if (list == null) return;
                    if (name.equals(DangerListStore.SITES)) {
                        sList = list;
                    } else {
                        sNewList = list;
                    }
                });
    }

    /** Whether there is a list that is new enough to be useful. */
    public static boolean isWorking() {
        DangerList list = sList;
        long now = System.currentTimeMillis();
        return list != null && !list.isFromTheFuture(now) && now - list.made * 1000 < OLD_AFTER_MS;
    }

    /** A sentence about the list on the phone and its age. */
    public static String describe(Context context) {
        DangerList list = sList;
        if (list == null) return context.getString(R.string.drystone_danger_list_missing);
        String date =
                DateUtils.formatDateTime(
                        context,
                        list.made * 1000,
                        DateUtils.FORMAT_SHOW_DATE | DateUtils.FORMAT_SHOW_YEAR);
        return context.getString(
                isWorking()
                        ? R.string.drystone_danger_list_good
                        : R.string.drystone_danger_list_old,
                date);
    }

    @Override
    public void setObserver(Observer observer) {
        mObserver = observer;
    }

    @Override
    public void startUriLookup(long callbackId, String uri, int[] threatTypes, int protocol) {
        long start = SystemClock.elapsedRealtimeNanos();
        sThread.execute(
                () -> {
                    boolean dangerous = asksForTricks(threatTypes) && isListed(uri);
                    assert mObserver != null;
                    mObserver.onUrlCheckDone(
                            callbackId,
                            LookupResult.SUCCESS,
                            dangerous ? THREAT_SOCIAL_ENGINEERING : 0,
                            /* threatAttributes= */ new int[0],
                            /* responseStatus= */ 0,
                            TimeUnit.NANOSECONDS.toMicros(
                                    SystemClock.elapsedRealtimeNanos() - start));
                });
    }

    private static boolean asksForTricks(int[] threatTypes) {
        for (int type : threatTypes) {
            if (type == THREAT_SOCIAL_ENGINEERING) return true;
        }
        return false;
    }

    private static boolean isListed(String uri) {
        try {
            String host = Uri.parse(uri).getHost();
            return host != null && (contains(sList, host) || contains(sNewList, host));
        } catch (RuntimeException e) {
            // Without the address, which is private.
            Log.w(TAG, "A lookup failed: %s", e.getClass().getName());
            return false;
        }
    }

    private static boolean contains(@Nullable DangerList list, String host) {
        return list != null && list.contains(host);
    }
}
