package ch.plum.deadestate;

import android.content.ContentResolver;
import android.content.Context;
import android.database.Cursor;
import android.net.Uri;
import android.os.StatFs;
import android.provider.DocumentsContract;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.channels.FileChannel;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.zip.Inflater;
import java.util.zip.InflaterInputStream;

/**
 * Copies the player's own PC installation of Dead Estate into app storage via SAF folder picker
 * or ZIP64 data pack. Zero copyrighted files are shipped in the APK.
 */
final class GameImporter {
    interface Progress { void update(String file, long done, long total, long bytesPerSecond); }

    static final class Result {
        final boolean ok; final String message;
        Result(boolean ok, String message) { this.ok = ok; this.message = message; }
    }

    private final Context ctx;
    private final ContentResolver cr;
    private final File dest;
    private final Progress progress;
    private volatile boolean cancelled;
    private long done, total, t0, lastUi;
    private final byte[] buf = new byte[1 << 20];

    GameImporter(Context ctx, File dest, Progress progress) {
        this.ctx = ctx.getApplicationContext();
        this.cr = ctx.getContentResolver();
        this.dest = dest;
        this.progress = progress;
    }

    void cancel() { cancelled = true; }

    /** Files/folders not needed on Android (relative path, lower case). */
    static boolean skipped(String rel) {
        String l = rel.toLowerCase(Locale.ROOT);
        return l.startsWith("gmlive/") || l.startsWith("__redist/") || l.endsWith(".part");
    }

    static boolean installed(File dir) {
        return new File(dir, "Dead Estate.exe").isFile()
            && new File(dir, "data.win").isFile()
            && new File(dir, "audiogroup1.dat").isFile();
    }

    static boolean isValidPe64(File f) {
        if (!f.isFile() || f.length() < 0x100) return false;
        try (FileInputStream in = new FileInputStream(f)) {
            byte[] dos = new byte[64];
            if (in.read(dos) != 64 || dos[0] != 'M' || dos[1] != 'Z') return false;
            int pe = (dos[0x3c] & 0xFF) | ((dos[0x3d] & 0xFF) << 8)
                   | ((dos[0x3e] & 0xFF) << 16) | ((dos[0x3f] & 0xFF) << 24);
            if (pe < 64 || pe + 26 > f.length()) return false;
            long skip = pe - 64;
            while (skip > 0) {
                long s = in.skip(skip);
                if (s <= 0) return false;
                skip -= s;
            }
            byte[] hdr = new byte[26];
            if (in.read(hdr) != 26) return false;
            if (hdr[0] != 'P' || hdr[1] != 'E' || hdr[2] != 0 || hdr[3] != 0) return false;
            int machine = (hdr[4] & 0xFF) | ((hdr[5] & 0xFF) << 8);
            int optMagic = (hdr[24] & 0xFF) | ((hdr[25] & 0xFF) << 8);
            return machine == 0x8664 && optMagic == 0x020B;
        } catch (IOException e) {
            return false;
        }
    }

    static long freeBytes(File dir) {
        dir.mkdirs();
        return new StatFs(dir.getAbsolutePath()).getAvailableBytes();
    }

    private static final class Doc { String id, rel; long size; }

    private Cursor children(Uri tree, String docId) {
        return cr.query(DocumentsContract.buildChildDocumentsUriUsingTree(tree, docId), new String[] {
                DocumentsContract.Document.COLUMN_DOCUMENT_ID, DocumentsContract.Document.COLUMN_DISPLAY_NAME,
                DocumentsContract.Document.COLUMN_MIME_TYPE, DocumentsContract.Document.COLUMN_SIZE }, null, null, null);
    }

    private String findRoot(Uri tree, String docId, int depth) {
        List<String> dirs = new ArrayList<>();
        try (Cursor c = children(tree, docId)) {
            if (c == null) return null;
            while (c.moveToNext()) {
                if (DocumentsContract.Document.MIME_TYPE_DIR.equals(c.getString(2))) dirs.add(c.getString(0));
                else if ("Dead Estate.exe".equalsIgnoreCase(c.getString(1))) return docId;
            }
        }
        if (depth >= 2) return null;
        for (String d : dirs) { String r = findRoot(tree, d, depth + 1); if (r != null) return r; }
        return null;
    }

    private void list(Uri tree, String docId, String prefix, List<Doc> out) {
        List<String[]> dirs = new ArrayList<>();
        try (Cursor c = children(tree, docId)) {
            if (c == null) return;
            while (c.moveToNext()) {
                String id = c.getString(0), name = c.getString(1), mime = c.getString(2);
                String rel = prefix + name;
                if (DocumentsContract.Document.MIME_TYPE_DIR.equals(mime)) {
                    if (!skipped(rel + "/")) dirs.add(new String[] { id, rel + "/" });
                } else if (!skipped(rel)) {
                    Doc d = new Doc(); d.id = id; d.rel = rel; d.size = c.isNull(3) ? 0 : c.getLong(3);
                    out.add(d);
                }
            }
        }
        for (String[] d : dirs) list(tree, d[0], d[1], out);
    }

    private static int order(String rel) {
        if ("Dead Estate.exe".equalsIgnoreCase(rel)) return 0;
        if ("data.win".equalsIgnoreCase(rel)) return 1;
        return 2;
    }

    Result importTree(Uri tree) {
        try {
            String root = findRoot(tree, DocumentsContract.getTreeDocumentId(tree), 0);
            if (root == null) return new Result(false, ctx.getString(R.string.import_missing_exe));
            List<Doc> files = new ArrayList<>();
            list(tree, root, "", files);
            files.sort((a, b) -> Integer.compare(order(a.rel), order(b.rel)));
            total = 0;
            long need = 0;
            boolean hasData = false;
            for (Doc d : files) {
                if ("data.win".equalsIgnoreCase(d.rel)) hasData = true;
                total += d.size;
                File f = new File(dest, d.rel);
                if (!(f.isFile() && f.length() == d.size)) need += d.size;
            }
            if (!hasData) return new Result(false, ctx.getString(R.string.import_missing_data));
            if (need > freeBytes(dest) - (200L << 20))
                return new Result(false, ctx.getString(R.string.import_no_space, need / 1e9, freeBytes(dest) / 1e9));
            t0 = System.nanoTime(); done = 0;
            for (Doc d : files) {
                if (cancelled) return new Result(false, ctx.getString(R.string.import_cancelled));
                File out = new File(dest, d.rel);
                if (out.isFile() && out.length() == d.size) { done += d.size; tick(d.rel); }
                else try (InputStream in = cr.openInputStream(DocumentsContract.buildDocumentUriUsingTree(tree, d.id))) {
                    copy(in, out, d.rel);
                }
                if ("Dead Estate.exe".equalsIgnoreCase(d.rel) && !isValidPe64(out)) {
                    out.delete();
                    return new Result(false, ctx.getString(R.string.import_not_x64));
                }
            }
            return new Result(true, ctx.getString(R.string.import_done, files.size(), total / 1e9));
        } catch (Exception e) {
            return new Result(false, ctx.getString(R.string.import_failed, String.valueOf(e.getMessage())));
        }
    }

    static final File HUB_FALLBACK = new File("/sdcard/recomp");

    static File findPack(File... dirs) {
        for (File dir : dirs) {
            File[] fs = dir == null ? null : dir.listFiles();
            if (fs == null) continue;
            for (File f : fs) {
                String n = f.getName().toLowerCase(Locale.ROOT);
                if (f.isFile() && f.canRead() && n.endsWith(".zip")
                        && (dir != HUB_FALLBACK || n.startsWith("deadestate") || n.startsWith("dead-estate") || n.startsWith("dead_estate")))
                    return f;
            }
        }
        return null;
    }

    private static final class ZEntry {
        String name;
        int method;
        long compSize, size, localOff;
    }

    private void readFully(FileChannel ch, long pos, ByteBuffer dst) throws IOException {
        while (dst.hasRemaining()) {
            int n = ch.read(dst, pos);
            if (n < 0) throw new IOException(ctx.getString(R.string.import_zip_eof));
            pos += n;
        }
    }

    private List<ZEntry> readZipCentralDir(FileChannel ch) throws IOException {
        long fileSize = ch.size();
        if (fileSize < 22) throw new IOException(ctx.getString(R.string.import_zip_too_small));
        int tailLen = (int) Math.min(fileSize, 65557L);
        long tailOff = fileSize - tailLen;
        ByteBuffer tail = ByteBuffer.allocate(tailLen).order(ByteOrder.LITTLE_ENDIAN);
        readFully(ch, tailOff, tail);
        int eocd = -1;
        for (int i = tailLen - 22; i >= 0; i--) {
            if (tail.getInt(i) == 0x06054b50) { eocd = i; break; }
        }
        if (eocd < 0) throw new IOException(ctx.getString(R.string.import_zip_no_cd));
        long cdEntries = tail.getShort(eocd + 10) & 0xFFFFL;
        long cdSize = tail.getInt(eocd + 12) & 0xFFFFFFFFL;
        long cdOff = tail.getInt(eocd + 16) & 0xFFFFFFFFL;
        long eocdFileOff = tailOff + eocd;
        if (eocdFileOff >= 20) {
            ByteBuffer loc = ByteBuffer.allocate(20).order(ByteOrder.LITTLE_ENDIAN);
            readFully(ch, eocdFileOff - 20, loc);
            if (loc.getInt(0) == 0x07064b50) {
                long z64Off = loc.getLong(8);
                ByteBuffer z64 = ByteBuffer.allocate(56).order(ByteOrder.LITTLE_ENDIAN);
                readFully(ch, z64Off, z64);
                if (z64.getInt(0) == 0x06064b50) {
                    cdEntries = z64.getLong(32);
                    cdSize = z64.getLong(40);
                    cdOff = z64.getLong(48);
                }
            }
        }
        ByteBuffer cd = ByteBuffer.allocate((int) cdSize).order(ByteOrder.LITTLE_ENDIAN);
        readFully(ch, cdOff, cd);
        List<ZEntry> out = new ArrayList<>((int) Math.min(cdEntries, 4096));
        int p = 0;
        while (p + 46 <= cd.capacity() && cd.getInt(p) == 0x02014b50) {
            int method = cd.getShort(p + 10) & 0xFFFF;
            long comp = cd.getInt(p + 20) & 0xFFFFFFFFL;
            long uncomp = cd.getInt(p + 24) & 0xFFFFFFFFL;
            int nlen = cd.getShort(p + 28) & 0xFFFF;
            int elen = cd.getShort(p + 30) & 0xFFFF;
            int clen = cd.getShort(p + 32) & 0xFFFF;
            long lhoff = cd.getInt(p + 42) & 0xFFFFFFFFL;
            byte[] nb = new byte[nlen];
            System.arraycopy(cd.array(), p + 46, nb, 0, nlen);
            String name = new String(nb, StandardCharsets.UTF_8);
            int ep = p + 46 + nlen, eend = ep + elen;
            while (ep + 4 <= eend) {
                int tag = cd.getShort(ep) & 0xFFFF;
                int sz = cd.getShort(ep + 2) & 0xFFFF;
                int fp = ep + 4;
                if (tag == 0x0001) {
                    if (uncomp == 0xFFFFFFFFL && fp + 8 <= ep + 4 + sz) { uncomp = cd.getLong(fp); fp += 8; }
                    if (comp == 0xFFFFFFFFL && fp + 8 <= ep + 4 + sz) { comp = cd.getLong(fp); fp += 8; }
                    if (lhoff == 0xFFFFFFFFL && fp + 8 <= ep + 4 + sz) { lhoff = cd.getLong(fp); }
                }
                ep += 4 + sz;
            }
            if (!name.endsWith("/")) {
                ZEntry e = new ZEntry();
                e.name = name.replace('\\', '/');
                e.method = method; e.compSize = comp; e.size = uncomp; e.localOff = lhoff;
                out.add(e);
            }
            p += 46 + nlen + elen + clen;
        }
        return out;
    }

    private static final class ChannelSliceStream extends InputStream {
        private final FileChannel ch;
        private long pos, rem;
        ChannelSliceStream(FileChannel ch, long pos, long len) { this.ch = ch; this.pos = pos; this.rem = len; }
        @Override public int read() throws IOException { byte[] b = new byte[1]; return read(b, 0, 1) < 0 ? -1 : (b[0] & 0xFF); }
        @Override public int read(byte[] b, int off, int len) throws IOException {
            if (rem <= 0) return -1;
            int n = ch.read(ByteBuffer.wrap(b, off, (int) Math.min(len, rem)), pos);
            if (n > 0) { pos += n; rem -= n; }
            return n;
        }
    }

    Result importZip(FileChannel ch) {
        try {
            List<ZEntry> all = readZipCentralDir(ch);
            String prefix = null;
            for (ZEntry e : all) {
                String n = e.name;
                if (n.equalsIgnoreCase("Dead Estate.exe")) { prefix = ""; break; }
                int s = n.lastIndexOf('/');
                if (s >= 0 && n.substring(s + 1).equalsIgnoreCase("Dead Estate.exe")) {
                    String cand = n.substring(0, s + 1);
                    if (prefix == null || cand.length() < prefix.length()) prefix = cand;
                }
            }
            if (prefix == null) return new Result(false, ctx.getString(R.string.import_zip_no_exe));
            List<ZEntry> files = new ArrayList<>();
            total = 0; long need = 0;
            for (ZEntry e : all) {
                if (!e.name.startsWith(prefix)) continue;
                String rel = e.name.substring(prefix.length());
                if (rel.isEmpty() || rel.contains("..") || skipped(rel)) continue;
                ZEntry c = new ZEntry();
                c.name = rel; c.method = e.method; c.compSize = e.compSize; c.size = e.size; c.localOff = e.localOff;
                files.add(c);
                total += c.size;
                File f = new File(dest, rel);
                if (!(f.isFile() && f.length() == c.size)) need += c.size;
            }
            files.sort((a, b) -> Integer.compare(order(a.name), order(b.name)));
            if (need > freeBytes(dest) - (200L << 20))
                return new Result(false, ctx.getString(R.string.import_no_space, need / 1e9, freeBytes(dest) / 1e9));
            t0 = System.nanoTime(); done = 0;
            ByteBuffer lfh = ByteBuffer.allocate(30).order(ByteOrder.LITTLE_ENDIAN);
            for (ZEntry e : files) {
                if (cancelled) return new Result(false, ctx.getString(R.string.import_cancelled));
                File out = new File(dest, e.name);
                if (out.isFile() && out.length() == e.size) { done += e.size; tick(e.name); }
                else {
                    lfh.clear();
                    readFully(ch, e.localOff, lfh);
                    int nlen = lfh.getShort(26) & 0xFFFF, elen = lfh.getShort(28) & 0xFFFF;
                    long dataOff = e.localOff + 30L + nlen + elen;
                    if (e.method == 0) {
                        copy(new ChannelSliceStream(ch, dataOff, e.size), out, e.name);
                    } else if (e.method == 8) {
                        Inflater inf = new Inflater(true);
                        try (InputStream in = new InflaterInputStream(new ChannelSliceStream(ch, dataOff, e.compSize), inf, 1 << 16)) {
                            copy(in, out, e.name);
                        } finally { inf.end(); }
                    } else {
                        return new Result(false, ctx.getString(R.string.import_zip_bad_method, e.method, e.name));
                    }
                }
                if ("Dead Estate.exe".equalsIgnoreCase(e.name) && !isValidPe64(out)) {
                    out.delete();
                    return new Result(false, ctx.getString(R.string.import_not_x64));
                }
            }
            return new Result(true, ctx.getString(R.string.import_zip_done, files.size(), total / 1e9));
        } catch (Exception e) {
            return new Result(false, ctx.getString(R.string.import_zip_failed, String.valueOf(e.getMessage())));
        }
    }

    private void copy(InputStream in, File out, String rel) throws IOException {
        File parent = out.getParentFile();
        if (parent != null) parent.mkdirs();
        File tmp = new File(out.getPath() + ".part");
        try (OutputStream o = new FileOutputStream(tmp)) {
            int n;
            while ((n = in.read(buf)) > 0) {
                if (cancelled) { tmp.delete(); return; }
                o.write(buf, 0, n);
                done += n;
                tick(rel);
            }
        }
        if (out.exists()) out.delete();
        if (!tmp.renameTo(out)) throw new IOException("rename " + rel);
    }

    private void tick(String rel) {
        long now = System.nanoTime();
        if (now - lastUi < 120_000_000L && done < total) return;
        lastUi = now;
        double sec = Math.max((now - t0) / 1e9, 0.01);
        progress.update(rel, done, total, (long) (done / sec));
    }
}
