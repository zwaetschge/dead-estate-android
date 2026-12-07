package ch.plum.deadestate;

import android.app.Activity;
import android.content.Context;
import android.content.SharedPreferences;
import android.net.Uri;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.util.zip.ZipEntry;
import java.util.zip.ZipInputStream;
/**
 * Custom Vulkan driver support: imports an Adrenotools driver pack (.zip with meta.json +
 * driver .so) or a plain driver .so into the app-internal drivers/ directory, selects it in
 * driver.conf for runtime/src/vk_driver.c, and removes it again.
 *
 * The driver is loaded with dlopen() by the native loader; a driver that cannot create a
 * Vulkan instance with at least one adapter is reported as a load failure and the port falls
 * back to the system Vulkan driver.
 */
final class VkDriver {
    static final String MODE_AUTO = "auto", MODE_SYSTEM = "system", MODE_CUSTOM = "custom";
    static final String PREF_MODE = "vk_driver_mode";
    static final String PREF_NAME = "vk_driver_name";
    static final String PREF_LIB = "vk_driver_lib";

    private VkDriver() {}

    /** app-internal drivers/ (private storage, writable: dlopen only needs read access). */
    static File rootDir(Context c) { return new File(c.getFilesDir(), "drivers"); }

    static String mode(Context c) {
        return prefs(c).getString(PREF_MODE, MODE_AUTO);
    }

    /** Display name of the imported driver, or null when nothing usable is imported. */
    static String customName(Context c) {
        SharedPreferences p = prefs(c);
        if (customLib(c) == null) return null;
        return p.getString(PREF_NAME, "custom");
    }

    static File customLib(Context c) {
        String path = prefs(c).getString(PREF_LIB, null);
        if (path == null) return null;
        File f = new File(path);
        return f.isFile() ? f : null;
    }

    static void select(Context c, String mode) {
        prefs(c).edit().putString(PREF_MODE, mode).apply();
        writeConf(c);
    }

    /** Writes user/driver.conf, which the native loader reads before creating the VkInstance. */
    static void writeConf(Context c) {
        File user = new File(c.getExternalFilesDir(null), "user");
        //noinspection ResultOfMethodCallIgnored
        user.mkdirs();
        String mode = mode(c);
        File lib = customLib(c);
        if (!MODE_AUTO.equals(mode) && !MODE_CUSTOM.equals(mode)) mode = MODE_SYSTEM;
        String name = prefs(c).getString(PREF_NAME, "");
        StringBuilder sb = new StringBuilder();
        sb.append("mode=").append(mode).append('\n');
        // Auto uses an imported driver when there is one and falls back to the system driver.
        if (lib != null) {
            sb.append("name=").append(name).append('\n');
            sb.append("lib=").append(lib.getAbsolutePath()).append('\n');
        }
        File conf = new File(user, "driver.conf");
        try (OutputStream os = new FileOutputStream(conf)) {
            os.write(sb.toString().getBytes("UTF-8"));
        } catch (IOException ignored) {
            // Native side falls back to "auto" when the file is missing.
        }
    }

    static Result remove(Context c) {
        deleteTree(rootDir(c));
        prefs(c).edit().remove(PREF_NAME).remove(PREF_LIB).putString(PREF_MODE, MODE_AUTO).apply();
        writeConf(c);
        return new Result(true, c.getString(R.string.vk_removed), null);
    }

    /**
     * Reads the picked document and installs it as the one custom driver. Runs on a worker
     * thread (the caller posts the Result back to the UI).
     */
    static Result importFrom(Context c, Uri uri) {
        File root = rootDir(c);
        File staging = new File(root, "staging");
        deleteTree(staging);
        //noinspection ResultOfMethodCallIgnored
        staging.mkdirs();
        File pick = new File(c.getCacheDir(), "vk_driver_import.bin");
        String displayName;
        File lib;
        try {
            try (InputStream in = c.getContentResolver().openInputStream(uri)) {
                if (in == null) return fail(c, c.getString(R.string.vk_import_open_failed, "null stream"));
                try (OutputStream os = new FileOutputStream(pick)) {
                    if (copy(in, os, 512 << 20) == 0) return fail(c, c.getString(R.string.vk_import_empty));
                }
            }
            if (isZip(pick)) {
                try (java.util.zip.ZipFile zip = new java.util.zip.ZipFile(pick)) {
                    String json = null;
                    java.util.zip.ZipEntry metaEntry = zip.getEntry("meta.json");
                    if (metaEntry == null) {
                        java.util.Enumeration<? extends java.util.zip.ZipEntry> en = zip.entries();
                        while (en.hasMoreElements()) {
                            String nm = en.nextElement().getName();
                            if (!nm.endsWith("/") && nm.substring(nm.lastIndexOf('/') + 1).equalsIgnoreCase("meta.json")) {
                                metaEntry = zip.getEntry(nm);
                                break;
                            }
                        }
                    }
                    if (metaEntry == null) return fail(c, c.getString(R.string.vk_import_no_meta));
                    try (InputStream in = zip.getInputStream(metaEntry)) {
                        json = new String(readAll(in, 256 * 1024), "UTF-8");
                    }
                    String wantLib = jsonField(json, "libraryName");
                    String drvName = jsonField(json, "name");
                    displayName = sanitize(drvName != null ? drvName : wantLib);
                    String wantBase = wantLib != null ? wantLib.substring(wantLib.lastIndexOf('/') + 1) : null;
                    java.util.zip.ZipEntry soEntry = null, firstSo = null;
                    java.util.Enumeration<? extends java.util.zip.ZipEntry> en = zip.entries();
                    while (en.hasMoreElements()) {
                        java.util.zip.ZipEntry e = en.nextElement();
                        if (e.isDirectory()) continue;
                        String base = e.getName().substring(e.getName().lastIndexOf('/') + 1);
                        if (!base.toLowerCase().endsWith(".so")) continue;
                        if (firstSo == null) firstSo = e;
                        if (wantBase != null && base.equals(wantBase)) { soEntry = e; break; }
                    }
                    if (soEntry == null) soEntry = firstSo;
                    if (soEntry == null) return fail(c, c.getString(R.string.vk_import_no_so));
                    lib = writeLib(staging, soEntry.getName(), zip.getInputStream(soEntry));
                }
            } else {
                displayName = sanitize(displayNameOf(c, uri));
                lib = writeLib(staging, displayName, new java.io.FileInputStream(pick));
            }
            if (lib == null) return fail(c, c.getString(R.string.vk_import_write_failed));
            if (!isArm64Elf(lib)) return fail(c, c.getString(R.string.vk_import_not_elf));
        } catch (Exception e) {
            deleteTree(staging);
            return fail(c, c.getString(R.string.vk_import_failed, String.valueOf(e.getMessage())));
        } finally {
            //noinspection ResultOfMethodCallIgnored
            pick.delete();
        }

        // Replace the previous custom driver with the freshly imported one.
        File target = new File(root, slug(displayName));
        deleteTree(target);
        File installed = new File(target, lib.getName());
        //noinspection ResultOfMethodCallIgnored
        target.mkdirs();
        if (!lib.renameTo(installed)) {
            try (InputStream in = new java.io.FileInputStream(lib)) {
                File copy = writeLib(target, lib.getName(), in);
                if (copy == null) return fail(c, c.getString(R.string.vk_import_write_failed));
                installed = copy;
            } catch (Exception e) {
                return fail(c, c.getString(R.string.vk_import_write_failed));
            }
        }
        deleteTree(staging);
        File[] olds = root.listFiles();
        if (olds != null) for (File f : olds) if (f.isDirectory() && !f.equals(target)) deleteTree(f);

        prefs(c).edit()
                .putString(PREF_MODE, MODE_CUSTOM)
                .putString(PREF_NAME, displayName)
                .putString(PREF_LIB, installed.getAbsolutePath())
                .apply();
        writeConf(c);
        return new Result(true, c.getString(R.string.vk_imported, displayName), displayName);
    }

    static final class Result {
        final boolean ok;
        final String message;
        final String name;
        Result(boolean ok, String message, String name) { this.ok = ok; this.message = message; this.name = name; }
    }

    private static Result fail(Context c, String msg) { return new Result(false, msg, null); }

    private static boolean isZip(File f) {
        try (InputStream in = new java.io.FileInputStream(f)) {
            byte[] h = new byte[4];
            return readFully(in, h, 4) == 4 && h[0] == 'P' && h[1] == 'K';
        } catch (IOException e) {
            return false;
        }
    }

    private static SharedPreferences prefs(Context c) { return c.getSharedPreferences(Launcher.PREFS, Context.MODE_PRIVATE); }

    private static String displayNameOf(Context c, Uri uri) {
        String last = uri.getLastPathSegment();
        if (last == null) return "libvulkan_custom.so";
        int slash = last.lastIndexOf('/');
        return slash >= 0 ? last.substring(slash + 1) : last;
    }

    private static File writeLib(File dir, String entryName, byte[] bytes) {
        String base = entryName.substring(entryName.lastIndexOf('/') + 1);
        if (base.isEmpty()) base = "libvulkan_custom.so";
        File out = new File(dir, base);
        try (OutputStream os = new FileOutputStream(out)) {
            os.write(bytes);
        } catch (IOException e) {
            return null;
        }
        return out;
    }

    private static File writeLib(File dir, String entryName, InputStream in) {
        String base = entryName.substring(entryName.lastIndexOf('/') + 1);
        if (base.isEmpty()) base = "libvulkan_custom.so";
        File out = new File(dir, base);
        try (OutputStream os = new FileOutputStream(out)) {
            if (copy(in, os, 512 << 20) == 0) return null;
        } catch (IOException e) {
            return null;
        }
        return out;
    }

    private static long copy(InputStream in, OutputStream os, int limit) throws IOException {
        byte[] buf = new byte[1 << 16];
        long total = 0;
        int n;
        while ((n = in.read(buf)) > 0) {
            os.write(buf, 0, n);
            total += n;
            if (total > limit) throw new IOException("driver file too large");
        }
        return total;
    }

    static boolean isArm64Elf(File f) {
        byte[] h = new byte[20];
        try (InputStream in = new java.io.FileInputStream(f)) {
            if (readFully(in, h, 20) < 20) return false;
        } catch (IOException e) {
            return false;
        }
        if (h[0] != 0x7f || h[1] != 'E' || h[2] != 'L' || h[3] != 'F') return false;
        if (h[4] != 2) return false;                                  // ELFCLASS64
        int machine = (h[18] & 0xff) | ((h[19] & 0xff) << 8);          // e_machine, little endian
        return machine == 0xB7;                                        // EM_AARCH64
    }

    private static int readFully(InputStream in, byte[] buf, int len) throws IOException {
        int off = 0;
        while (off < len) {
            int n = in.read(buf, off, len - off);
            if (n <= 0) break;
            off += n;
        }
        return off;
    }

    private static byte[] readAll(InputStream in, int limit) throws IOException {
        ByteArrayOutputStream bos = new ByteArrayOutputStream(1 << 20);
        byte[] buf = new byte[1 << 16];
        int n;
        while ((n = in.read(buf)) > 0) {
            bos.write(buf, 0, n);
            if (bos.size() > limit) throw new IOException("driver file too large");
        }
        return bos.toByteArray();
    }

    /** Minimal reader for the two string fields of an Adrenotools meta.json. */
    private static String jsonField(String json, String key) {
        String needle = "\"" + key + "\"";
        int i = json.indexOf(needle);
        if (i < 0) return null;
        i = json.indexOf(':', i + needle.length());
        if (i < 0) return null;
        i = json.indexOf('"', i + 1);
        if (i < 0) return null;
        int j = json.indexOf('"', i + 1);
        return j > i ? json.substring(i + 1, j) : null;
    }

    private static String sanitize(String name) {
        if (name == null || name.trim().isEmpty()) return "custom driver";
        //noinspection ResultOfMethodCallIgnored
        name = name.replace('/', '-').replace('\\', '-').trim();
        return name.length() > 60 ? name.substring(0, 60) : name;
    }

    private static String slug(String name) {
        StringBuilder sb = new StringBuilder();
        for (char ch : name.toCharArray()) {
            if (Character.isLetterOrDigit(ch) || ch == '-' || ch == '_' || ch == '.') sb.append(Character.toLowerCase(ch));
            else if (sb.length() == 0 || sb.charAt(sb.length() - 1) != '-') sb.append('-');
        }
        String s = sb.toString().replaceAll("-+", "-");
        // No leading dots/dashes/underscores: a slug is a plain directory name, never "." or "..".
        s = s.replaceAll("^[._-]+", "").replaceAll("[._-]+$", "");
        return s.isEmpty() ? "custom" : s;
    }

    private static void deleteTree(File f) {
        if (f == null || !f.exists()) return;
        File[] kids = f.listFiles();
        if (kids != null) for (File k : kids) deleteTree(k);
        //noinspection ResultOfMethodCallIgnored
        f.delete();
    }
}
