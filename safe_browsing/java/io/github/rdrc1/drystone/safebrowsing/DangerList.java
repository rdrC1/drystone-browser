// Copyright 2026 The Drystone Authors
// Use of this source code is governed by a BSD-style license that can be
// found in the LICENSE file.

package io.github.rdrc1.drystone.safebrowsing;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.RandomAccessFile;
import java.nio.ByteBuffer;
import java.nio.channels.FileChannel;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.zip.InflaterInputStream;

/**
 * The list of dangerous sites, read from the file that scripts/pack_danger_list.py makes and
 * describes. It uses nothing of Android, so that safe_browsing/test can run it anywhere.
 *
 * <p>The file comes from the network, so nothing in it is trusted: whatever it contains, a lookup
 * only reads inside the file and ends after a few steps.
 */
final class DangerList {
    /** About four times the size of today's list. */
    static final int MAX_BYTES = 16 * 1024 * 1024;

    /** No name in the internet is longer. */
    private static final int MAX_HOST_LENGTH = 253;

    /** Clocks differ, but no list is made after tomorrow. */
    private static final long MAX_AHEAD_SECONDS = 24 * 3600;

    private static final long MAGIC = 0x4452595349544531L; // "DRYSITE1"
    private static final int HEADER_BYTES = 20;
    private static final int BUCKETS = 65536;
    private static final int ENTRIES_START = HEADER_BYTES + (BUCKETS + 1) * 4;
    private static final int CHECKSUM_BYTES = 32;

    private final ByteBuffer mData;
    private final int mCount;

    /** When the list was made, in seconds since 1970. */
    final long made;

    /** Opens a list without reading all of it. Throws an exception if it cannot be used. */
    DangerList(File file) throws IOException {
        try (RandomAccessFile in = new RandomAccessFile(file, "r")) {
            long size = in.length();
            if (size < ENTRIES_START + CHECKSUM_BYTES || size > MAX_BYTES) {
                throw new IOException("Wrong size: " + size);
            }
            mData = in.getChannel().map(FileChannel.MapMode.READ_ONLY, 0, size);
        }
        made = mData.getLong(8);
        mCount = mData.getInt(16);
        if (mData.getLong(0) != MAGIC
                || mCount <= 0
                || mData.capacity() != ENTRIES_START + 4L * mCount + CHECKSUM_BYTES) {
            throw new IOException("Not a list, or cut off");
        }
    }

    /** Unpacks a file that was just downloaded. Throws an exception if it cannot. */
    static void unpack(File packed, File file) throws IOException {
        try (InputStream in = new InflaterInputStream(new FileInputStream(packed));
                FileOutputStream out = new FileOutputStream(file)) {
            copy(in, out);
        }
    }

    /** Copies everything, but no more than a list can have. */
    static void copy(InputStream in, FileOutputStream out) throws IOException {
        byte[] buffer = new byte[64 * 1024];
        int total = 0;
        for (int n; (n = in.read(buffer)) != -1; ) {
            total += n;
            if (total > MAX_BYTES) throw new IOException("Too long");
            out.write(buffer, 0, n);
        }
        out.getFD().sync();
    }

    /** Reads all of a list that was just downloaded. Throws an exception if anything is wrong. */
    void verify() throws IOException {
        ByteBuffer content = mData.duplicate();
        content.limit(mData.capacity() - CHECKSUM_BYTES);
        MessageDigest digest = sha256();
        digest.update(content);
        ByteBuffer checksum = mData.duplicate();
        checksum.position(mData.capacity() - CHECKSUM_BYTES);
        if (!ByteBuffer.wrap(digest.digest()).equals(checksum)) {
            throw new IOException("Damaged");
        }
        if (bucketStart(0) != 0 || bucketStart(BUCKETS) != mCount) {
            throw new IOException("Wrong index");
        }
        for (int bucket = 0; bucket < BUCKETS; bucket++) {
            int end = bucketStart(bucket + 1);
            if (bucketStart(bucket) > end) throw new IOException("Wrong index");
            for (int i = bucketStart(bucket) + 1; i < end; i++) {
                if (Integer.compareUnsigned(entry(i - 1), entry(i)) >= 0) {
                    throw new IOException("Wrong order");
                }
            }
        }
    }

    /** Whether the time of this list is wrong, or the clock of the phone. */
    boolean isFromTheFuture(long nowMs) {
        return made > nowMs / 1000 + MAX_AHEAD_SECONDS;
    }

    /** Whether a host, or a domain that it belongs to, is on the list. */
    boolean contains(String host) {
        if (host.endsWith(".")) host = host.substring(0, host.length() - 1);
        if (host.length() > MAX_HOST_LENGTH) return false;
        for (int start = 0; host.indexOf('.', start) != -1; start = host.indexOf('.', start) + 1) {
            if (containsExactly(host.substring(start))) return true;
        }
        return false;
    }

    private boolean containsExactly(String domain) {
        ByteBuffer hash =
                ByteBuffer.wrap(sha256().digest(domain.getBytes(StandardCharsets.UTF_8)));
        int bucket = hash.getShort(0) & 0xFFFF;
        int wanted = hash.getInt(2);
        int low = bucketStart(bucket);
        int high = bucketStart(bucket + 1) - 1;
        while (low <= high) {
            int middle = (low + high) >>> 1;
            int order = Integer.compareUnsigned(entry(middle), wanted);
            if (order == 0) return true;
            if (order < 0) {
                low = middle + 1;
            } else {
                high = middle - 1;
            }
        }
        return false;
    }

    private int bucketStart(int bucket) {
        return Math.max(0, Math.min(mCount, mData.getInt(HEADER_BYTES + bucket * 4)));
    }

    private int entry(int i) {
        return mData.getInt(ENTRIES_START + i * 4);
    }

    private static MessageDigest sha256() {
        try {
            return MessageDigest.getInstance("SHA-256");
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException(e);
        }
    }
}
