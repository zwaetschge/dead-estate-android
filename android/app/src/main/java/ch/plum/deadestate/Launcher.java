package ch.plum.deadestate;

import android.app.Activity;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Intent;
import android.graphics.Color;
import android.graphics.Typeface;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.util.TypedValue;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.CheckBox;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.RadioButton;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import java.io.BufferedReader;
import java.io.File;
import java.io.FileReader;
import java.util.ArrayList;
import java.util.List;

/** Localized EN/DE launcher for Dead Estate on Android: data import, options, and launch. */
public class Launcher extends Activity {
    private static final int PICK_FOLDER = 1, PICK_PACK = 2, PICK_DRIVER = 3, SAVE_CACHE = 4, SAVE_LOG = 5;
    static final String PREFS = "deadestate";
    static final String PREF_FULL_RES = "full_res";
    static final String PREF_AUTOFIRE = "autofire";
    private TextView status;
    private ProgressBar bar;
    private Button play, importBtn, packBtn;
    private LinearLayout driverBox;
    private Button driverImport, driverRemove;
    private android.os.ParcelFileDescriptor packFd;
    private GameImporter importer;
    private boolean driverJob;
    private final Handler ui = new Handler(Looper.getMainLooper());

    static File importDir(Activity a) { return new File(a.getExternalFilesDir(null), "game"); }
    static File obbDir(Activity a) { return a.getObbDir(); }
    static File gameDir(Activity a) {
        File imp = importDir(a);
        if (GameImporter.installed(imp)) return imp;
        File obb = obbDir(a);
        if (obb != null && GameImporter.installed(obb)) return obb;
        return imp;
    }
    static File userDir(Activity a) { return new File(a.getExternalFilesDir(null), "user"); }

    private int dp(int v) { return (int) TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v, getResources().getDisplayMetrics()); }

    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        if (!isTaskRoot() && Intent.ACTION_MAIN.equals(getIntent().getAction())
                && getIntent().hasCategory(Intent.CATEGORY_LAUNCHER)) {
            finish();
            return;
        }
        importDir(this).mkdirs();
        userDir(this).mkdirs();

        LinearLayout col = new LinearLayout(this);
        col.setOrientation(LinearLayout.VERTICAL);
        col.setPadding(dp(32), dp(26), dp(32), dp(26));
        col.setBackgroundColor(Color.rgb(20, 14, 34));

        TextView title = new TextView(this);
        title.setText(R.string.launcher_title);
        title.setTextColor(Color.rgb(245, 212, 118));
        title.setTextSize(TypedValue.COMPLEX_UNIT_SP, 30);
        title.setTypeface(Typeface.DEFAULT_BOLD);
        col.addView(title);

        TextView sub = new TextView(this);
        sub.setText(BuildConfig.LAZY_JIT
                ? getString(R.string.launcher_subtitle_lazy, BuildConfig.VERSION_NAME)
                : getString(R.string.launcher_subtitle_aot, BuildConfig.VERSION_NAME));
        sub.setTextColor(Color.rgb(185, 168, 204));
        sub.setPadding(0, 0, 0, dp(18));
        col.addView(sub);

        status = new TextView(this);
        status.setTextColor(Color.rgb(238, 234, 244));
        status.setTextSize(TypedValue.COMPLEX_UNIT_SP, 15);
        status.setPadding(0, 0, 0, dp(10));
        col.addView(status);

        bar = new ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal);
        bar.setMax(1000);
        bar.setVisibility(View.GONE);
        col.addView(bar, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(14)));

        LinearLayout row = new LinearLayout(this);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setPadding(0, dp(10), 0, 0);
        play = new Button(this);
        play.setText(R.string.btn_play);
        play.setOnClickListener(v -> startGame());
        importBtn = new Button(this);
        importBtn.setText(R.string.btn_pick_folder);
        importBtn.setOnClickListener(v -> pickFolder());
        packBtn = new Button(this);
        packBtn.setText(R.string.btn_pick_pack);
        packBtn.setOnClickListener(v -> pickPack());
        row.addView(play, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 0.85f));
        row.addView(importBtn, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1.0f));
        row.addView(packBtn, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1.15f));
        col.addView(row);

        CheckBox autoFire = new CheckBox(this);
        autoFire.setText(R.string.chk_autofire);
        autoFire.setTextColor(Color.rgb(238, 234, 244));
        autoFire.setPadding(dp(4), dp(12), 0, 0);
        autoFire.setChecked(getSharedPreferences(PREFS, MODE_PRIVATE).getBoolean(PREF_AUTOFIRE, true));
        autoFire.setOnCheckedChangeListener((v, on) ->
                getSharedPreferences(PREFS, MODE_PRIVATE).edit().putBoolean(PREF_AUTOFIRE, on).apply());
        col.addView(autoFire);

        CheckBox fullRes = new CheckBox(this);
        fullRes.setText(getString(R.string.chk_full_res, GameActivity.RENDER_MAX));
        fullRes.setTextColor(Color.rgb(238, 234, 244));
        fullRes.setPadding(dp(4), dp(6), 0, 0);
        fullRes.setChecked(getSharedPreferences(PREFS, MODE_PRIVATE).getBoolean(PREF_FULL_RES, false));
        fullRes.setOnCheckedChangeListener((v, on) ->
                getSharedPreferences(PREFS, MODE_PRIVATE).edit().putBoolean(PREF_FULL_RES, on).apply());
        col.addView(fullRes);

        // Black-screen diagnostics: present a magenta image instead of the game frame, so a report
        // tells a broken surface path (still black) from a black DXVK blit (magenta).
        CheckBox testPattern = new CheckBox(this);
        testPattern.setText(getString(R.string.chk_test_pattern));
        testPattern.setTextColor(Color.rgb(238, 234, 244));
        testPattern.setPadding(dp(4), dp(6), 0, 0);
        File patternFlag = new File(userDir(this), "test_pattern");
        testPattern.setChecked(patternFlag.isFile());
        testPattern.setOnCheckedChangeListener((v, on) -> {
            try {
                if (on) new File(userDir(this), "test_pattern").createNewFile();
                else //noinspection ResultOfMethodCallIgnored
                    new File(userDir(this), "test_pattern").delete();
            } catch (Exception e) {
                toast(getString(R.string.log_export_failed, String.valueOf(e.getMessage())));
            }
        });
        col.addView(testPattern);

        // Second stage: keep the normal present path but paint the game frame green, which tells a
        // broken DXVK present blit (still black) from missing engine pixels (green).
        CheckBox fillSrc = new CheckBox(this);
        fillSrc.setText(getString(R.string.chk_test_pattern_src));
        fillSrc.setTextColor(Color.rgb(238, 234, 244));
        fillSrc.setPadding(dp(4), dp(6), 0, 0);
        File fillFlag = new File(userDir(this), "test_pattern_src");
        fillSrc.setChecked(fillFlag.isFile());
        fillSrc.setOnCheckedChangeListener((v, on) -> {
            try {
                if (on) new File(userDir(this), "test_pattern_src").createNewFile();
                else //noinspection ResultOfMethodCallIgnored
                    new File(userDir(this), "test_pattern_src").delete();
            } catch (Exception e) {
                toast(getString(R.string.log_export_failed, String.valueOf(e.getMessage())));
            }
        });
        col.addView(fillSrc);

        // ---- Vulkan driver: Auto | System | Custom (<imported driver>) ----
        TextView drvTitle = new TextView(this);
        drvTitle.setText(R.string.vk_driver);
        drvTitle.setTextColor(Color.rgb(245, 212, 118));
        drvTitle.setTextSize(TypedValue.COMPLEX_UNIT_SP, 16);
        drvTitle.setTypeface(Typeface.DEFAULT_BOLD);
        drvTitle.setPadding(0, dp(16), 0, dp(2));
        col.addView(drvTitle);

        driverBox = new LinearLayout(this);
        driverBox.setOrientation(LinearLayout.VERTICAL);
        col.addView(driverBox);

        LinearLayout drvRow = new LinearLayout(this);
        drvRow.setOrientation(LinearLayout.HORIZONTAL);
        drvRow.setPadding(0, dp(4), 0, 0);
        driverImport = new Button(this);
        driverImport.setText(R.string.vk_import);
        driverImport.setOnClickListener(v -> pickDriver());
        driverRemove = new Button(this);
        driverRemove.setText(R.string.vk_remove);
        driverRemove.setOnClickListener(v -> removeDriver());
        drvRow.addView(driverImport, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1.4f));
        drvRow.addView(driverRemove, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1.0f));
        col.addView(drvRow);

        Button copyLog = new Button(this);
        copyLog.setText(R.string.btn_copy_log);
        copyLog.setOnClickListener(v -> copyLog());
        col.addView(copyLog);

        Button exportLog = new Button(this);
        exportLog.setText(R.string.btn_export_log);
        exportLog.setOnClickListener(v -> exportLog());
        col.addView(exportLog);

        Button exportCache = new Button(this);
        exportCache.setText(R.string.btn_aot_export);
        exportCache.setOnClickListener(v -> exportCache());
        col.addView(exportCache);

        TextView help = new TextView(this);
        help.setTextColor(Color.rgb(168, 156, 186));
        help.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13);
        help.setPadding(0, dp(16), 0, 0);
        String obbStr = obbDir(this) != null ? obbDir(this).getAbsolutePath() : "Android/obb/ch.plum.deadestate";
        help.setText(getString(R.string.help_text,
                importDir(this).getAbsolutePath(), obbStr, userDir(this).getAbsolutePath()));
        col.addView(help);

        ScrollView sv = new ScrollView(this);
        sv.setFillViewport(true);
        sv.setBackgroundColor(Color.rgb(20, 14, 34));
        sv.addView(col);
        setContentView(sv);
        refreshDrivers();
        refresh();
        installBakedCache();
    }

    @Override protected void onResume() {
        super.onResume();
        if (play != null && importer == null) refresh();
    }

    private void refresh() {
        boolean ok = GameImporter.installed(gameDir(this));
        File pack = ok ? null : GameImporter.findPack(obbDir(this), GameImporter.HUB_FALLBACK);
        if (pack != null && importer == null) { unpack(pack, pack::delete); return; }
        play.setEnabled(ok);
        if (ok) {
            String src = getString(gameDir(this).equals(importDir(this))
                    ? R.string.status_found_imported : R.string.status_found_hub);
            if (BuildConfig.LAZY_JIT) {
                long cacheBytes = jitCacheBytes();
                if (cacheBytes > 0)
                    status.setText(getString(R.string.status_ready_jit_cached, src, cacheBytes / 1048576.0));
                else
                    status.setText(getString(R.string.status_ready_jit_cold, src));
            } else {
                status.setText(getString(R.string.status_ready_aot, src));
            }
        } else {
            status.setText(R.string.status_missing);
        }
    }

    private long jitCacheBytes() { return JitCache.bytes(this); }

    // ---- Self-build AOT cache -----------------------------------------------------------------

    /** Copies a cache baked into the APK assets into files/user/jit_cache/ (first start only). */
    private void installBakedCache() {
        new Thread(() -> JitCache.installFromAssets(this), "deadestate-aot").start();
    }

    private void exportCache() {
        File[] caches = JitCache.present(this);
        if (caches.length == 0) {
            toast(getString(R.string.aot_export_none));
            return;
        }
        Intent i = new Intent(Intent.ACTION_CREATE_DOCUMENT);
        i.addCategory(Intent.CATEGORY_OPENABLE);
        i.setType("application/octet-stream");
        i.putExtra(Intent.EXTRA_TITLE, caches[0].getName());
        startActivityForResult(i, SAVE_CACHE);
    }

    private void startGame() {
        VkDriver.writeConf(this);
        startActivity(new Intent(this, GameActivity.class));
        finish();
    }

    // ---- Vulkan driver selection -------------------------------------------------------------

    private void refreshDrivers() {
        if (driverBox == null) return;
        driverBox.removeAllViews();
        String custom = VkDriver.customName(this);
        String mode = VkDriver.mode(this);
        driverBox.addView(driverOption(VkDriver.MODE_AUTO, getString(R.string.vk_driver_auto),
                !VkDriver.MODE_SYSTEM.equals(mode) && !VkDriver.MODE_CUSTOM.equals(mode)));
        driverBox.addView(driverOption(VkDriver.MODE_SYSTEM, getString(R.string.vk_driver_system),
                VkDriver.MODE_SYSTEM.equals(mode)));
        driverBox.addView(driverOption(VkDriver.MODE_CUSTOM,
                custom != null ? getString(R.string.vk_driver_custom, custom) : getString(R.string.vk_driver_custom_none),
                VkDriver.MODE_CUSTOM.equals(mode) && custom != null));
        if (custom == null && VkDriver.MODE_CUSTOM.equals(mode)) VkDriver.select(this, VkDriver.MODE_AUTO);
        if (driverRemove != null) driverRemove.setEnabled(custom != null);
    }

    private View driverOption(String mode, String label, boolean checked) {
        RadioButton rb = new RadioButton(this);
        rb.setText(label);
        rb.setTextColor(Color.rgb(238, 234, 244));
        rb.setTextSize(TypedValue.COMPLEX_UNIT_SP, 14);
        rb.setChecked(checked);
        rb.setEnabled(!(VkDriver.MODE_CUSTOM.equals(mode) && VkDriver.customName(this) == null));
        rb.setOnClickListener(v -> { VkDriver.select(this, mode); refreshDrivers(); });
        return rb;
    }

    private void pickDriver() {
        if (driverJob) return;
        Intent i = new Intent(Intent.ACTION_OPEN_DOCUMENT);
        i.addCategory(Intent.CATEGORY_OPENABLE);
        i.setType("*/*");
        startActivityForResult(i, PICK_DRIVER);
    }

    private void removeDriver() {
        VkDriver.Result r = VkDriver.remove(this);
        refreshDrivers();
        toast(r.message);
    }

    private void importDriver(Uri uri) {
        driverJob = true;
        if (driverImport != null) driverImport.setEnabled(false);
        status.setText(R.string.vk_importing);
        new Thread(() -> {
            VkDriver.Result r = VkDriver.importFrom(this, uri);
            ui.post(() -> {
                driverJob = false;
                if (driverImport != null) driverImport.setEnabled(true);
                refreshDrivers();
                toast(r.message);
                refresh();
            });
        }, "deadestate-vkdriver").start();
    }

    private void toast(String msg) {
        Toast.makeText(this, msg, Toast.LENGTH_LONG).show();
    }

    // ---- Copy log with a diagnostic header ---------------------------------------------------

    /** Field holding the report while the SAF picker is open (Android kills the dialog context). */
    private String pendingLogText;

    /** Full report: 6-line diagnostic header + filtered runtime log (0 lines = whole log). */
    private String buildLogText(int tailLines) {
        StringBuilder sb = new StringBuilder();
        String driverPref = getString(R.string.vk_driver) + ": " + describeDriverPref();
        String loggedDriver = lastLoggedDriver();
        sb.append(getString(R.string.log_header_title)).append('\n');
        sb.append("APK: ").append(apkVersion())
                .append(BuildConfig.LAZY_JIT ? ", Lazy JIT" : ", AOT").append(")\n");
        sb.append("Device: ").append(Build.MANUFACTURER).append(' ').append(Build.MODEL)
                .append(" / Android ").append(Build.VERSION.RELEASE).append(" (API ").append(Build.VERSION.SDK_INT).append(")\n");
        sb.append("GPU: ").append(gpuInfo()).append('\n');
        sb.append(driverPref);
        if (loggedDriver != null) sb.append("  (active at last run: ").append(loggedDriver).append(')');
        sb.append('\n');
        sb.append("Render: ").append(getSharedPreferences(PREFS, MODE_PRIVATE).getBoolean(PREF_FULL_RES, false)
                ? "full display" : ("max " + GameActivity.RENDER_MAX + " px")).append("\n");
        sb.append("Game: ").append(gameDir(this).getAbsolutePath()).append(" (").append(
                GameImporter.installed(gameDir(this)) ? "ready" : "missing").append(")\n");
        sb.append("---- runtime.log ----\n").append(logTail(tailLines));
        return sb.toString();
    }

    private void copyLog() {
        String text = buildLogText(800);
        ClipboardManager cm = (ClipboardManager) getSystemService(CLIPBOARD_SERVICE);
        if (cm != null) cm.setPrimaryClip(ClipData.newPlainText("Dead Estate log", text));
        toast(getString(R.string.log_copied));
    }

    /**
     * Saves the same report as a .txt file through SAF so it can be attached to a GitHub issue
     * (issue comment boxes reject long logs). No storage permission is needed.
     */
    private void exportLog() {
        pendingLogText = buildLogText(0);
        String stamp = new java.text.SimpleDateFormat("yyyyMMdd-HHmmss", java.util.Locale.US)
                .format(new java.util.Date());
        Intent i = new Intent(Intent.ACTION_CREATE_DOCUMENT);
        i.addCategory(Intent.CATEGORY_OPENABLE);
        i.setType("text/plain");
        i.putExtra(Intent.EXTRA_TITLE, "deadestate-log-" + stamp + ".txt");
        startActivityForResult(i, SAVE_LOG);
    }

    private void writePendingLog(Uri uri) {
        String text = pendingLogText != null ? pendingLogText : buildLogText(0);
        try (java.io.OutputStream os = getContentResolver().openOutputStream(uri)) {
            if (os == null) throw new java.io.IOException("openOutputStream returned null");
            os.write(text.getBytes(java.nio.charset.StandardCharsets.UTF_8));
            os.flush();
            toast(getString(R.string.log_exported, text.length() / 1024));
        } catch (Exception e) {
            toast(getString(R.string.log_export_failed, String.valueOf(e.getMessage())));
        } finally {
            pendingLogText = null;
        }
    }

    private String apkVersion() {
        try {
            android.content.pm.PackageInfo pi = getPackageManager().getPackageInfo(getPackageName(), 0);
            return pi.versionName + " (" + (int) pi.getLongVersionCode() + ", ";
        } catch (Exception e) {
            return BuildConfig.VERSION_NAME + " (?, ";
        }
    }

    private String describeDriverPref() {
        String mode = VkDriver.mode(this);
        if (VkDriver.MODE_CUSTOM.equals(mode)) {
            String name = VkDriver.customName(this);
            File lib = VkDriver.customLib(this);
            if (name != null) return getString(R.string.vk_driver_custom, name) + (lib != null ? " [" + lib.getAbsolutePath() + "]" : "");
        }
        return VkDriver.MODE_SYSTEM.equals(mode) ? getString(R.string.vk_driver_system) : getString(R.string.vk_driver_auto);
    }

    /** The driver line the runtime wrote into runtime.log on the last launch, if any. */
    private String lastLoggedDriver() {
        File log = new File(userDir(this), "runtime.log");
        if (!log.isFile()) return null;
        String found = null;
        try (BufferedReader r = new BufferedReader(new FileReader(log))) {
            String line;
            while ((line = r.readLine()) != null) {
                int i = line.indexOf("Vulkan driver:");
                if (i >= 0) found = line.substring(i + "Vulkan driver:".length()).trim();
            }
        } catch (Exception ignored) {
            return found;
        }
        return found;
    }

    /** Last n lines of runtime.log, with repeated teardown/pause noise collapsed. */
    private String logTail(int n) {
        File log = new File(userDir(this), "runtime.log");
        if (!log.isFile()) return "(no runtime.log yet)";
        List<String> lines = new ArrayList<>();
        try (BufferedReader r = new BufferedReader(new FileReader(log))) {
            String line;
            while ((line = r.readLine()) != null) {
                // Teardown noise and the guest's per-object reference chatter (thousands of
                // identical lines) must not push the startup lines out of the report.
                if (line.contains("paused (surface detached)") || line.contains("surface 0x0")) continue;
                if (line.contains("(ref instance ") || line.contains("Decoding ogg ")) continue;
                if (line.startsWith("[guest] Audio group ")) continue;
                if (!lines.isEmpty() && lines.get(lines.size() - 1).equals(line)) continue;
                lines.add(line);
            }
        } catch (Exception e) {
            return "(runtime.log unreadable: " + e + ")";
        }
        StringBuilder sb = new StringBuilder();
        int from = n > 0 ? Math.max(0, lines.size() - n) : 0;
        for (int i = from; i < lines.size(); i++) sb.append(lines.get(i)).append('\n');
        return sb.toString();
    }

    private String gpuInfo() {
        String kgsl = readFirstLine("/sys/class/kgsl/kgsl-3d0/gpu_model");
        String gles = "?";
        try {
            android.app.ActivityManager am = (android.app.ActivityManager) getSystemService(ACTIVITY_SERVICE);
            if (am != null) gles = am.getDeviceConfigurationInfo().getGlEsVersion();
        } catch (Exception ignored) {}
        String soc = Build.HARDWARE;
        return (kgsl != null ? kgsl : (Build.HARDWARE + " / " + Build.BOARD)) + " (GLES " + gles + ", " + soc + ")";
    }

    private static String readFirstLine(String path) {
        try (BufferedReader r = new BufferedReader(new FileReader(path))) {
            String line = r.readLine();
            return line == null ? null : line.trim();
        } catch (Exception e) {
            return null;
        }
    }

    private void pickFolder() {
        if (importer != null) { importer.cancel(); return; }
        startActivityForResult(new Intent(Intent.ACTION_OPEN_DOCUMENT_TREE), PICK_FOLDER);
    }

    private void pickPack() {
        if (importer != null) { importer.cancel(); return; }
        Intent i = new Intent(Intent.ACTION_OPEN_DOCUMENT);
        i.addCategory(Intent.CATEGORY_OPENABLE);
        i.setType("*/*");
        startActivityForResult(i, PICK_PACK);
    }

    private void beginJob(String initialStatus, Runnable work) {
        play.setEnabled(false);
        packBtn.setEnabled(false);
        importBtn.setText(R.string.btn_cancel);
        bar.setVisibility(View.VISIBLE);
        bar.setProgress(0);
        status.setText(initialStatus);
        importer = new GameImporter(this, importDir(this), (file, done, tot, bps) -> ui.post(() -> {
            bar.setProgress(tot > 0 ? (int) (done * 1000L / tot) : 0);
            status.setText(getString(R.string.import_progress, file, done / 1e6, tot / 1e6, bps / 1e6));
        }));
        new Thread(work, "deadestate-import").start();
    }

    private void endJob(GameImporter.Result r) {
        ui.post(() -> {
            importer = null;
            bar.setVisibility(View.GONE);
            importBtn.setText(R.string.btn_pick_folder);
            packBtn.setEnabled(true);
            status.setText(r.message);
            play.setEnabled(GameImporter.installed(gameDir(this)));
        });
    }

    private void unpack(File pack, Runnable onSuccess) {
        beginJob(getString(R.string.import_unpacking, pack.getName()), () -> {
            GameImporter.Result r;
            try (java.io.RandomAccessFile raf = new java.io.RandomAccessFile(pack, "r")) {
                r = importer.importZip(raf.getChannel());
            } catch (Exception e) {
                r = new GameImporter.Result(false, getString(R.string.import_zip_open_failed, String.valueOf(e.getMessage())));
            }
            if (r.ok && onSuccess != null) onSuccess.run();
            endJob(r);
        });
    }

    private void unpackUri(Uri uri) {
        beginJob(getString(R.string.import_checking_zip), () -> {
            GameImporter.Result r;
            try {
                packFd = getContentResolver().openFileDescriptor(uri, "r");
                if (packFd == null) throw new java.io.IOException("null fd");
                try (java.io.FileInputStream fis = new java.io.FileInputStream(packFd.getFileDescriptor())) {
                    r = importer.importZip(fis.getChannel());
                }
            } catch (Exception e) {
                r = new GameImporter.Result(false, getString(R.string.import_zip_open_failed, String.valueOf(e.getMessage())));
            } finally {
                if (packFd != null) { try { packFd.close(); } catch (Exception ignored) {} packFd = null; }
            }
            endJob(r);
        });
    }

    @Override protected void onActivityResult(int req, int res, Intent data) {
        if (res != RESULT_OK || data == null) return;
        Uri uri = data.getData();
        if (uri == null) return;
        if (req == SAVE_LOG) {
            writePendingLog(uri);
            return;
        }
        if (req == SAVE_CACHE) {
            JitCache.Result r = JitCache.exportTo(this, uri);
            toast(r.message);
            return;
        }
        if (req == PICK_DRIVER) { importDriver(uri); return; }
        if (req == PICK_PACK) { unpackUri(uri); return; }
        if (req != PICK_FOLDER) return;
        try { getContentResolver().takePersistableUriPermission(uri, Intent.FLAG_GRANT_READ_URI_PERMISSION); }
        catch (SecurityException ignored) {}
        beginJob(getString(R.string.import_scanning), () -> endJob(importer.importTree(uri)));
    }
}
