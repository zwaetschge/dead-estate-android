package ch.plum.deadestate;

import android.app.Activity;
import android.content.Intent;
import android.graphics.Color;
import android.graphics.Typeface;
import android.net.Uri;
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
import android.widget.ScrollView;
import android.widget.TextView;

import java.io.File;

/** Localized EN/DE launcher for Dead Estate on Android: data import, options, and launch. */
public class Launcher extends Activity {
    private static final int PICK_FOLDER = 1, PICK_PACK = 2;
    static final String PREFS = "deadestate";
    static final String PREF_FULL_RES = "full_res";
    static final String PREF_AUTOFIRE = "autofire";
    private TextView status;
    private ProgressBar bar;
    private Button play, importBtn, packBtn;
    private android.os.ParcelFileDescriptor packFd;
    private GameImporter importer;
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
        refresh();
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

    private long jitCacheBytes() {
        File dir = new File(userDir(this), "jit_cache");
        File[] fs = dir.listFiles();
        if (fs == null) return 0;
        long sum = 0;
        for (File f : fs) if (f.isFile() && f.getName().endsWith(".bin")) sum += f.length();
        return sum;
    }

    private void startGame() {
        startActivity(new Intent(this, GameActivity.class));
        finish();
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
        if (req == PICK_PACK) { unpackUri(uri); return; }
        if (req != PICK_FOLDER) return;
        try { getContentResolver().takePersistableUriPermission(uri, Intent.FLAG_GRANT_READ_URI_PERMISSION); }
        catch (SecurityException ignored) {}
        beginJob(getString(R.string.import_scanning), () -> endJob(importer.importTree(uri)));
    }
}
