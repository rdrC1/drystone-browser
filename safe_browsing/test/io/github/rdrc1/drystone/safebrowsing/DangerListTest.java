// Copyright 2026 The Drystone Authors
// Use of this source code is governed by a BSD-style license that can be
// found in the LICENSE file.

package io.github.rdrc1.drystone.safebrowsing;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.IOException;
import java.io.RandomAccessFile;
import java.nio.ByteBuffer;
import java.nio.file.Files;
import java.security.MessageDigest;
import java.util.Arrays;
import java.util.List;
import java.util.Random;
import java.util.zip.DeflaterOutputStream;

/** Run by scripts/test_danger_list.py with a packed list and the names it was made of. */
public final class DangerListTest {
    private static int sFailures;

    public static void main(String[] args) throws Exception {
        File file = new File(args[0]);
        List<String> names = Files.readAllLines(new File(args[1]).toPath());
        DangerList list = new DangerList(file);
        list.verify();

        int missed = 0;
        for (String name : names) {
            if (!list.contains(name) || !list.contains("login." + name + ".")) missed++;
        }
        check(missed == 0, names.size() + " listed names and their subdomains, missed " + missed);

        Random random = new Random(1);
        int wrong = 0;
        for (int i = 0; i < 300_000; i++) {
            if (list.contains("www." + Long.toHexString(random.nextLong()) + ".com")) wrong++;
        }
        check(wrong == 0, "300,000 names that are not listed, wrongly found " + wrong);
        for (String name : new String[] {"", ".", "..", "com", "localhost", "192.168.0.1", "[::1]"}) {
            check(!list.contains(name), "not found: '" + name + "'");
        }
        // Only whole parts of a name count.
        check(!list.contains("x" + names.get(0)), "a longer name is another site");

        // Longer than any name in the internet, and still an answer at once.
        long begin = System.nanoTime();
        check(!list.contains("a.".repeat(400_000) + names.get(0)), "a name that is too long");
        check(list.contains(names.get(0)), "a listed name after it");
        check(System.nanoTime() - begin < 100_000_000, "both answers within 0.1 s");

        long day = 24 * 3600 * 1000L;
        check(!list.isFromTheFuture(list.made * 1000), "a list made now");
        check(!list.isFromTheFuture(list.made * 1000 - day / 2), "a clock that is a bit late");
        check(list.isFromTheFuture(list.made * 1000 - 2 * day), "a list from the future");

        byte[] good = Files.readAllBytes(file.toPath());
        refuses("an empty file", new byte[0]);
        refuses("a file that was cut off", Arrays.copyOf(good, good.length - 1));
        refuses("half a file", Arrays.copyOf(good, good.length / 2));
        refuses("a web page", "<!DOCTYPE html>".repeat(30_000).getBytes());

        File unpacked = File.createTempFile("list", null);
        unpacked.deleteOnExit();
        byte[] packed = pack(good);
        DangerList.unpack(write(packed), unpacked);
        check(Files.mismatch(file.toPath(), unpacked.toPath()) == -1, "unpacks a file");
        cannotUnpack("an empty file", new byte[0], unpacked);
        cannotUnpack("a file that was cut off", Arrays.copyOf(packed, packed.length / 2), unpacked);
        cannotUnpack("a file that gets too long", pack(new byte[200_000_000]), unpacked);
        cannotUnpack("a file that is not packed", good, unpacked);
        // Damage that still unpacks is found by the checksum of the list.
        for (int i = 0; i < 300; i++) {
            byte[] damaged = packed.clone();
            damaged[random.nextInt(damaged.length)] ^= (byte) (1 + random.nextInt(255));
            try {
                DangerList.unpack(write(damaged), unpacked);
                new DangerList(unpacked).verify();
                check(Files.mismatch(file.toPath(), unpacked.toPath()) == -1, "a damaged file");
            } catch (IOException e) {
                // As it should be.
            }
        }
        System.out.println("ok: 300 damaged packed files");

        byte[] changed = good.clone();
        changed[good.length / 2] ^= 1;
        refuses("a file with one changed bit", changed);
        refuses("another format", withChecksum(replace(good, 7, (byte) '2')));
        // With a correct checksum, but made to confuse the search.
        refuses("an index that goes backwards", withChecksum(replace(good, 20 + 400, (byte) 0x7F)));
        refuses("a negative index", withChecksum(replace(good, 20 + 400, (byte) 0xFF)));
        refuses("a wrong number of entries", withChecksum(replace(good, 19, (byte) (good[19] + 1))));

        // Even a file that was never verified must not break a lookup.
        byte[] noise = good.clone();
        for (int i = 20; i < noise.length; i++) noise[i] = (byte) random.nextInt();
        DangerList hostile = new DangerList(write(noise));
        for (int i = 0; i < 100_000; i++) hostile.contains("a" + i + ".example.com");
        System.out.println("ok: a file full of noise breaks nothing");

        long start = System.nanoTime();
        for (int i = 0; i < 100_000; i++) list.contains("www.some-site" + i + ".example.com");
        System.out.println("a lookup takes " + (System.nanoTime() - start) / 100_000 + " ns");
        if (sFailures > 0) System.exit(1);
    }

    private static void refuses(String what, byte[] content) throws Exception {
        try {
            new DangerList(write(content)).verify();
            check(false, "refuses " + what);
        } catch (IOException e) {
            check(true, "refuses " + what + " (" + e.getMessage() + ")");
        }
    }

    private static void cannotUnpack(String what, byte[] content, File to) throws Exception {
        try {
            DangerList.unpack(write(content), to);
            check(false, "does not unpack " + what);
        } catch (IOException e) {
            check(true, "does not unpack " + what + " (" + e + ")");
        }
    }

    private static byte[] pack(byte[] content) throws IOException {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        try (DeflaterOutputStream packer = new DeflaterOutputStream(out)) {
            packer.write(content);
        }
        return out.toByteArray();
    }

    private static File write(byte[] content) throws IOException {
        File file = File.createTempFile("list", null);
        file.deleteOnExit();
        try (RandomAccessFile out = new RandomAccessFile(file, "rw")) {
            out.write(content);
        }
        return file;
    }

    private static byte[] replace(byte[] content, int position, byte value) {
        byte[] copy = content.clone();
        copy[position] = value;
        return copy;
    }

    private static byte[] withChecksum(byte[] content) throws Exception {
        MessageDigest digest = MessageDigest.getInstance("SHA-256");
        digest.update(content, 0, content.length - 32);
        ByteBuffer.wrap(content).position(content.length - 32).put(digest.digest());
        return content;
    }

    private static void check(boolean good, String what) {
        System.out.println((good ? "ok: " : "FAILED: ") + what);
        if (!good) sFailures++;
    }
}
