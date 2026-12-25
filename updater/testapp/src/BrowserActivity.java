package io.github.rdrc1.drystone.updatertest;

import android.app.Activity;
import android.os.Bundle;
import android.view.WindowManager;
import android.widget.Button;

import io.github.rdrc1.drystone.updater.DrystoneUpdater;

/** Stands in for the browser. */
public final class BrowserActivity extends Activity {
    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        // Android 17 saves a picture of every closed app, and crashes in the graphics driver of
        // the emulator while doing so. It saves none of apps with this flag.
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
        Button button = new Button(this);
        button.setText("Open updates");
        button.setOnClickListener(view -> DrystoneUpdater.open(this));
        setContentView(button);
        DrystoneUpdater.onBrowserStarted(this);
    }
}
