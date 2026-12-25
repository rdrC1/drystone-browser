// Copyright 2026 The Drystone Authors
// Use of this source code is governed by a BSD-style license that can be
// found in the LICENSE file.

package io.github.rdrc1.drystone.updater;

import org.json.JSONException;
import org.json.JSONObject;

import java.util.regex.Pattern;

/**
 * What update.json of the newest release says. Everything in it is checked, because someone who
 * got hold of the GitHub account, but not of the signing key, could write anything into it.
 */
final class Release {
    private static final long MAX_BYTES = 1L << 30;
    private static final Pattern NAME = Pattern.compile("[A-Za-z0-9][A-Za-z0-9._-]{0,99}");
    private static final Pattern SHA256 = Pattern.compile("[0-9a-f]{64}");

    final long versionCode;
    final String versionName;
    final String tag;
    final String file;
    /** Size of the compressed file. */
    final long size;
    final String sha256;
    /** Size of the APK in it. */
    final long apkSize;

    private final String mJson;

    Release(String json) throws JSONException {
        JSONObject release = new JSONObject(json);
        versionCode = release.getLong("versionCode");
        versionName = name(release, "versionName");
        tag = name(release, "tag");
        file = name(release, "file");
        size = bytes(release, "size");
        sha256 = release.getString("sha256");
        apkSize = bytes(release, "apkSize");
        if (versionCode <= 0 || !SHA256.matcher(sha256).matches()) {
            throw new JSONException("Bad version code or checksum");
        }
        mJson = json;
    }

    private static String name(JSONObject release, String key) throws JSONException {
        String value = release.getString(key);
        if (!NAME.matcher(value).matches()) throw new JSONException("Bad " + key);
        return value;
    }

    private static long bytes(JSONObject release, String key) throws JSONException {
        long value = release.getLong(key);
        if (value <= 0 || value > MAX_BYTES) throw new JSONException("Bad " + key);
        return value;
    }

    @Override
    public String toString() {
        return mJson;
    }
}
