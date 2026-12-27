// Copyright 2026 The Drystone Authors
// Use of this source code is governed by a BSD-style license that can be
// found in the LICENSE file.

package io.github.rdrc1.drystone.updater;

import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageInstaller;
import android.content.res.Configuration;
import android.graphics.Color;
import android.graphics.drawable.ColorDrawable;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.provider.Settings;
import android.text.format.DateUtils;
import android.text.format.Formatter;
import android.util.Log;
import android.view.View;
import android.view.WindowInsets;
import android.widget.Button;
import android.widget.ProgressBar;
import android.widget.Switch;
import android.widget.TextView;

import java.io.IOException;

/** Shows the state of the updates, and installs one at once if the user wants that. */
public final class UpdateActivity extends Activity {
    private static final String TAG = "DrystoneUpdater";

    /** Whether the browser is dark. It has a setting of its own for that. */
    static final String EXTRA_DARK = "dark";

    /** Whether the browser uses pitch black when it is dark. */
    static final String EXTRA_BLACK = "black";

    /** Whether the user has already said yes to the update. */
    static final String EXTRA_INSTALL = "install";

    private static final String PREF_BLACK = "black";

    /** The open page. Only used on the main thread. */
    private static UpdateActivity sPage;

    private enum State {
        IDLE,
        CHECKING,
        DOWNLOADING,
        INSTALLING
    }

    private Updater mUpdater;
    private State mState = State.IDLE;
    private int mProblem;
    private boolean mVisible;
    private volatile boolean mStopped;

    private TextView mStatus;
    private TextView mDetails;
    private ProgressBar mProgress;
    private Button mAction;
    private View mAllow;
    private View mOnClose;
    private View mReopen;
    private Switch mReopenSwitch;

    @Override
    protected void onCreate(Bundle state) {
        boolean dark = getIntent().getBooleanExtra(EXTRA_DARK, isDark(this));
        boolean black = isBrowserBlack() && dark;
        setTheme(
                black
                        ? R.style.DrystoneUpdatesBlack
                        : dark ? R.style.DrystoneUpdatesDark : R.style.DrystoneUpdatesLight);
        super.onCreate(state);
        sPage = this;
        mUpdater = new Updater(this);
        setTitle(R.string.drystone_updates);
        setContentView(R.layout.drystone_updates);
        if (getActionBar() != null) {
            getActionBar().setDisplayHomeAsUpEnabled(true);
            getActionBar().setElevation(0);
            // Shows the background of the page.
            getActionBar().setBackgroundDrawable(new ColorDrawable(Color.TRANSPARENT));
        }
        View page = findViewById(R.id.drystone_updates_page);
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            page.setOnApplyWindowInsetsListener(
                    (view, insets) -> {
                        android.graphics.Insets bars =
                                insets.getInsets(
                                        WindowInsets.Type.systemBars()
                                                | WindowInsets.Type.displayCutout());
                        view.setPadding(bars.left, bars.top, bars.right, bars.bottom);
                        return WindowInsets.CONSUMED;
                    });
        }
        mStatus = findViewById(R.id.drystone_updates_status);
        mDetails = findViewById(R.id.drystone_updates_details);
        mProgress = findViewById(R.id.drystone_updates_progress);
        mAction = findViewById(R.id.drystone_updates_action);
        mAllow = findViewById(R.id.drystone_updates_allow);
        mAction.setOnClickListener(view -> act());
        findViewById(R.id.drystone_updates_allow_button)
                .setOnClickListener(view -> DrystoneUpdater.askAndroid(this));
        mOnClose = findViewById(R.id.drystone_updates_on_close);
        mReopen = findViewById(R.id.drystone_updates_reopen);
        mReopenSwitch = findViewById(R.id.drystone_updates_reopen_switch);
        mReopenSwitch.setOnCheckedChangeListener((view, chosen) -> chooseReopen(chosen));
        Switch onClose = findViewById(R.id.drystone_updates_on_close_switch);
        onClose.setChecked(mUpdater.isOnCloseChosen());
        onClose.setOnCheckedChangeListener(
                (view, chosen) -> {
                    mUpdater.chooseOnClose(chosen);
                    UpdateJob.scheduleNextStep(this, mUpdater);
                });
        UpdateJob.schedule(this);
        UpdateNotification.hide(this);
        if (getIntent().getBooleanExtra(EXTRA_INSTALL, false)) {
            if (mUpdater.newer() == null) {
                // Android opens this page again after the update, on top of the browser.
                finish();
            } else if (state == null && isPendingDownloaded()) {
                act();
            }
        }
    }

    private void chooseReopen(boolean chosen) {
        // Also called when this page itself moves the switch.
        if (chosen == mUpdater.reopens()) return;
        mUpdater.chooseReopen(chosen);
        // Android's page is the only place to give the permission, and to take it back.
        if (chosen == Settings.canDrawOverlays(this)) {
            show();
            return;
        }
        try {
            startActivity(
                    new Intent(
                            Settings.ACTION_MANAGE_OVERLAY_PERMISSION,
                            Uri.fromParts("package", getPackageName(), null)));
        } catch (ActivityNotFoundException e) {
            Log.w(TAG, "No such setting", e);
            show();
        }
    }

    /** A newer version may have been found since the browser made its offer. */
    private boolean isPendingDownloaded() {
        Release release = mUpdater.pending();
        return release != null && mUpdater.isDownloaded(release);
    }

    static boolean isDark(Context context) {
        int mode = context.getResources().getConfiguration().uiMode;
        return (mode & Configuration.UI_MODE_NIGHT_MASK) == Configuration.UI_MODE_NIGHT_YES;
    }

    /** Whether the browser was pitch black when it last opened this page. */
    private boolean isBrowserBlack() {
        SharedPreferences prefs = getSharedPreferences("drystone_updater", Context.MODE_PRIVATE);
        if (getIntent().hasExtra(EXTRA_BLACK)) {
            boolean black = getIntent().getBooleanExtra(EXTRA_BLACK, false);
            prefs.edit().putBoolean(PREF_BLACK, black).apply();
            return black;
        }
        // Opened from a notification. The browser's own settings must not be read here: opening
        // them in a second process can undo a change that the browser is just saving.
        return prefs.getBoolean(PREF_BLACK, false);
    }

    @Override
    protected void onResume() {
        super.onResume();
        mVisible = true;
        // This page says the same and more.
        UpdateNotification.hide(this);
        // Back from Android's settings or its question.
        if (mState == State.INSTALLING) mState = State.IDLE;
        show();
    }

    @Override
    protected void onPause() {
        mVisible = false;
        CloseService.startIfNeeded(this);
        super.onPause();
    }

    @Override
    protected void onDestroy() {
        mStopped = true;
        if (sPage == this) sPage = null;
        super.onDestroy();
    }

    @Override
    public boolean onNavigateUp() {
        finish();
        return true;
    }

    /** Shows Android's question whether to install. Returns false if no page is visible. */
    static boolean ask(Intent question) {
        if (!isVisible() || question == null) return false;
        sPage.startActivity(question);
        return true;
    }

    static boolean isVisible() {
        return sPage != null && sPage.mVisible;
    }

    static void installationFailed(int status) {
        if (sPage == null) return;
        sPage.mState = State.IDLE;
        sPage.mProblem =
                status == PackageInstaller.STATUS_FAILURE_ABORTED
                        ? 0
                        : status == PackageInstaller.STATUS_FAILURE_STORAGE
                                ? R.string.drystone_update_no_space
                                : R.string.drystone_update_not_installed;
        sPage.show();
    }

    private void act() {
        mProblem = 0;
        if (mUpdater.pending() == null && mUpdater.newer() != null) mUpdater.forgetFailures();
        Release release = mUpdater.pending();
        if (release == null) {
            work(State.CHECKING, R.string.drystone_update_no_answer, mUpdater::check);
        } else {
            work(
                    State.DOWNLOADING,
                    R.string.drystone_update_not_downloaded,
                    () -> {
                        mUpdater.download(release, () -> mStopped, bytes -> progress(release, bytes));
                        runOnUiThread(
                                () ->
                                        work(
                                                State.INSTALLING,
                                                R.string.drystone_update_not_installed,
                                                () ->
                                                        mUpdater.install(
                                                                release, true, () -> false)));
                    });
        }
    }

    private interface Work {
        void run() throws IOException;
    }

    private void work(State state, int problem, Work work) {
        if (mStopped) return;
        mState = state;
        mProgress.setProgress(0);
        show();
        new Thread(
                        () -> {
                            boolean failed = false;
                            try {
                                work.run();
                            } catch (IOException | RuntimeException e) {
                                Log.w(TAG, state + " failed", e);
                                failed = true;
                            }
                            if (failed) {
                                runOnUiThread(() -> finished(state, problem));
                            } else if (state == State.CHECKING) {
                                runOnUiThread(() -> finished(state, 0));
                            }
                        },
                        "DrystoneUpdater")
                .start();
    }

    private void finished(State state, int problem) {
        if (mStopped || mState != state) return;
        mState = State.IDLE;
        mProblem = problem;
        UpdateJob.scheduleNextStep(this, mUpdater);
        show();
    }

    private void progress(Release release, long bytes) {
        int percent = (int) (100 * bytes / release.size);
        if (percent != mProgress.getProgress()) {
            runOnUiThread(() -> mProgress.setProgress(percent));
        }
    }

    private void show() {
        Release release = mUpdater.pending();
        Release newer = mUpdater.newer();
        mProgress.setVisibility(mState == State.IDLE ? View.INVISIBLE : View.VISIBLE);
        mProgress.setIndeterminate(mState != State.DOWNLOADING);
        mAction.setEnabled(mState == State.IDLE);
        mAction.setAlpha(mState == State.IDLE ? 1 : 0.4f);
        mAction.setText(
                release != null
                        ? R.string.drystone_update_install
                        : newer != null
                                ? R.string.drystone_update_try_again
                                : R.string.drystone_update_check);
        switch (mState) {
            case CHECKING:
                mStatus.setText(R.string.drystone_update_checking);
                break;
            case DOWNLOADING:
                mStatus.setText(R.string.drystone_update_downloading);
                break;
            case INSTALLING:
                mStatus.setText(R.string.drystone_update_installing);
                break;
            case IDLE:
                if (mProblem != 0) {
                    mStatus.setText(mProblem);
                } else if (release != null) {
                    mStatus.setText(getString(R.string.drystone_update_found, release.versionName));
                } else if (newer != null) {
                    mStatus.setText(getString(R.string.drystone_update_gave_up, newer.versionName));
                } else {
                    mStatus.setText(UpdateStatus.read(this).title);
                }
                break;
        }

        StringBuilder details =
                new StringBuilder(
                        getString(
                                R.string.drystone_update_installed_version,
                                mUpdater.installed().versionName));
        if (release != null && !mUpdater.isDownloaded(release)) {
            details.append('\n')
                    .append(
                            getString(
                                    R.string.drystone_update_size,
                                    Formatter.formatShortFileSize(this, release.size)));
        }
        if (mUpdater.lastChecked() != 0) {
            details.append('\n')
                    .append(
                            getString(
                                    R.string.drystone_update_last_check,
                                    DateUtils.formatDateTime(
                                            this,
                                            mUpdater.lastChecked(),
                                            DateUtils.FORMAT_SHOW_DATE
                                                    | DateUtils.FORMAT_SHOW_TIME)));
        }
        if (mState == State.IDLE && release != null && mUpdater.wasStopped(release)) {
            details.append("\n\n").append(getString(R.string.drystone_update_stopped_details));
        }
        mDetails.setText(details);
        mAllow.setVisibility(
                Build.VERSION.SDK_INT >= Build.VERSION_CODES.S && !UpdateJob.installsAlone(this)
                        ? View.VISIBLE
                        : View.GONE);
        // Newer versions of Android do it themselves.
        mReopen.setVisibility(
                Build.VERSION.SDK_INT <= Build.VERSION_CODES.BAKLAVA ? View.VISIBLE : View.GONE);
        mReopenSwitch.setChecked(mUpdater.reopens());
        boolean allowed = Settings.canDrawOverlays(this);
        boolean restricts = Build.VERSION.SDK_INT >= Build.VERSION_CODES.VANILLA_ICE_CREAM;
        TextView note = findViewById(R.id.drystone_updates_reopen_note);
        note.setText(
                allowed
                        ? R.string.drystone_update_reopen_allowed
                        : R.string.drystone_update_reopen_restricted);
        note.setVisibility(
                (allowed ? !mUpdater.reopens() : restricts) ? View.VISIBLE : View.GONE);
        // Android asks each time otherwise.
        mOnClose.setVisibility(UpdateJob.installsAlone(this) ? View.VISIBLE : View.GONE);
    }
}
