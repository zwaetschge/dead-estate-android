package ch.plum.deadestate;

import android.content.Context;
import android.net.Uri;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;

/**
 * Self-build AOT support: the ahead-of-time ARM64 code cache harvested on a device, baked into an
 * APK's assets at build time ({@code ./build.sh --aot <cache.bin>}) and installed on first launch.
 *
 * The on-device Lazy JIT keeps compiling anything the harvested cache does not contain, so an AOT
 * APK only removes start-up/first-use compilation cost, it never breaks on a new game path. The
 * native cache loader validates magic, version, helper count and PE size, and ignores a file that
 * does not belong to the imported game copy.
 */
final class JitCache {
    static final String ASSET_DIR = "jit_cache";

    private JitCache() {}

    static File dir(Context c) { return new File(Launcher.userDir((android.app.Activity) c), "jit_cache"); }

    /** The cache files currently in the user directory (normally exactly one). */
    static File[] present(Context c) {
        File[] fs = dir(c).listFiles();
        if (fs == null) return new File[0];
        java.util.List<File> out = new java.util.ArrayList<>();
        for (File f : fs) if (f.isFile() && f.getName().endsWith(".bin") && f.length() > 24) out.add(f);
        return out.toArray(new File[0]);
    }

    static long bytes(Context c) {
        long sum = 0;
        for (File f : present(c)) sum += f.length();
        return sum;
    }

    /**
     * Copies a harvested cache shipped in the APK assets into files/user/jit_cache/ when the game
     * copy has no cache yet. Never overwrites a cache the device already compiled.
     */
    static void installFromAssets(Context c) {
        try {
            String[] names = c.getAssets().list(ASSET_DIR);
            if (names == null || names.length == 0) return;
            File dir = dir(c);
            //noinspection ResultOfMethodCallIgnored
            dir.mkdirs();
            for (String name : names) {
                if (!name.endsWith(".bin")) continue;
                File dest = new File(dir, name);
                if (dest.isFile() && dest.length() > 24) continue;
                File tmp = new File(dir, name + ".part");
                try (InputStream in = c.getAssets().open(ASSET_DIR + "/" + name);
                     OutputStream os = new FileOutputStream(tmp)) {
                    byte[] buf = new byte[1 << 16];
                    int n;
                    while ((n = in.read(buf)) > 0) os.write(buf, 0, n);
                }
                if (!tmp.renameTo(dest)) {
                    //noinspection ResultOfMethodCallIgnored
                    tmp.delete();
                }
            }
        } catch (IOException ignored) {
            // No assets, or unreadable storage: the Lazy JIT simply starts cold.
        }
    }

    /** Writes the harvested cache to a user-picked document (SAF) for a later AOT self-build. */
    static Result exportTo(Context c, Uri uri) {
        File[] caches = present(c);
        if (caches.length == 0) return new Result(false, c.getString(R.string.aot_export_none), null);
        File src = caches[0];
        try (InputStream in = new java.io.FileInputStream(src);
             OutputStream os = c.getContentResolver().openOutputStream(uri)) {
            if (os == null) return new Result(false, c.getString(R.string.aot_export_failed, "null stream"), null);
            byte[] buf = new byte[1 << 16];
            int n;
            while ((n = in.read(buf)) > 0) os.write(buf, 0, n);
        } catch (IOException e) {
            return new Result(false, c.getString(R.string.aot_export_failed, String.valueOf(e.getMessage())), null);
        }
        return new Result(true, c.getString(R.string.aot_exported, src.getName(), src.length() / 1048576.0), src.getName());
    }

    static final class Result {
        final boolean ok;
        final String message;
        final String name;
        Result(boolean ok, String message, String name) { this.ok = ok; this.message = message; this.name = name; }
    }
}
