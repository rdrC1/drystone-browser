package io.github.rdrc1.drystone.updatertest;

import android.app.Activity;
import android.app.AlertDialog;
import android.os.Bundle;
import android.widget.Button;

import io.github.rdrc1.drystone.updater.DrystoneUpdater;
import io.github.rdrc1.drystone.updater.UpdateStatus;

/** Stands in for the browser. */
public final class BrowserActivity extends Activity {
    private Button mButton;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        mButton = new Button(this);
        mButton.setAllCaps(false);
        mButton.setOnClickListener(view -> DrystoneUpdater.open(this));
        setContentView(mButton);
        DrystoneUpdater.onBrowserStarted(this);
        if (getIntent().getBooleanExtra("question", false)) {
            // Chromium asks something at its first start, too.
            new AlertDialog.Builder(this)
                    .setMessage("A question of the browser")
                    .setPositiveButton("Answer", null)
                    .show();
        }
    }

    @Override
    protected void onResume() {
        super.onResume();
        UpdateStatus status = DrystoneUpdater.getStatus(this);
        mButton.setText("Status " + status.state + ": " + status.title + ". " + status.summary);
    }
}
