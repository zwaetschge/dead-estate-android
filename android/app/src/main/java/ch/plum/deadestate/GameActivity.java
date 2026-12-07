package ch.plum.deadestate;

import android.content.SharedPreferences;
import android.os.Bundle;
import android.util.DisplayMetrics;
import android.util.Log;
import android.view.ViewGroup;
import android.widget.RelativeLayout;

import org.libsdl.app.SDLActivity;

/**
 * Runs Dead Estate on Android: SDL3 hosts the window, audio, and hardware gamepads;
 * libmain.so runs the clean-room Win64 runtime + Cranelift ARM64 JIT + Direct3D 11 via DXVK Native.
 */
public class GameActivity extends SDLActivity {
    /** Longest side of the render surface unless the player enabled full display resolution. */
    static final int RENDER_MAX = 1280;

    @Override protected String[] getLibraries() {
        return new String[] { "SDL3", "main" };
    }

    @Override protected String[] getArguments() {
        return new String[] { Launcher.gameDir(this).getAbsolutePath(), Launcher.userDir(this).getAbsolutePath() };
    }

    /** On-screen twin-stick gamepad state for XInput pad 0 (PadView); implemented in android_main.c. */
    static native void nativeSetPad(int buttons, int lt, int rt, int lx, int ly, int rx, int ry);
    /** A mouse click at a relative position of the game surface. */
    static native void nativeTap(float x, float y);

    @Override protected void onCreate(Bundle b) {
        VkDriver.writeConf(this);
        // A harvested AOT cache shipped in the assets is installed before the JIT opens it; the
        // Lazy JIT keeps compiling anything the cache does not contain.
        JitCache.installFromAssets(this);
        super.onCreate(b);
        if (mSurface == null) return;
        SharedPreferences prefs = getSharedPreferences(Launcher.PREFS, MODE_PRIVATE);
        boolean autoFire = prefs.getBoolean(Launcher.PREF_AUTOFIRE, true);
        if (mLayout != null)
            mLayout.addView(new PadView(this, autoFire),
                    new RelativeLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        if (prefs.getBoolean(Launcher.PREF_FULL_RES, false)) return;
        DisplayMetrics dm = new DisplayMetrics();
        getWindowManager().getDefaultDisplay().getRealMetrics(dm);
        int w = Math.max(dm.widthPixels, dm.heightPixels), h = Math.min(dm.widthPixels, dm.heightPixels);
        if (w <= RENDER_MAX) return;
        int sw = RENDER_MAX, sh = Math.round((float) h * RENDER_MAX / w / 16f) * 16;
        Log.i("DeadEstate", "render surface " + sw + "x" + sh + " (display " + w + "x" + h + ")");
        mSurface.setLayoutParams(new RelativeLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        mSurface.getHolder().setFixedSize(sw, sh);
        nativeSetenv("W64_RENDER_SIZE", sw + "x" + sh);
    }
}
