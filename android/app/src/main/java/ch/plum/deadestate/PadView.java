package ch.plum.deadestate;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.RectF;
import android.util.SparseArray;
import android.view.MotionEvent;
import android.view.View;

/**
 * Twin-stick on-screen XInput gamepad tailored for Dead Estate:
 *  - Left stick: move & menu navigation
 *  - Right stick: 360-degree aim (with optional auto-fire RT past 35% deflection)
 *  - Action buttons: Jump (A), Back/Skip (B), Swap Weapon (X), Interact (Y), Fire (RT),
 *    Map (Back/LB), Menu/Pause (Start), and compact D-Pad for menus.
 */
public class PadView extends View {
    static final int DPAD_UP = 0x1, DPAD_DOWN = 0x2, DPAD_LEFT = 0x4, DPAD_RIGHT = 0x8;
    static final int START = 0x10, BACK = 0x20, LB = 0x100, RB = 0x200;
    static final int A = 0x1000, B = 0x2000, X = 0x4000, Y = 0x8000;
    static final int LT = 1 << 16, RT = 1 << 17;

    private static final class Btn {
        final String label; final int bits; final RectF r = new RectF(); final boolean round;
        Btn(String label, int bits, boolean round) { this.label = label; this.bits = bits; this.round = round; }
    }

    private final Paint fill = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint stroke = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint text = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Btn[] btns;
    private final String labelShow, labelHide;
    private final boolean autoFire;
    private final RectF toggle = new RectF();
    private boolean shown = true;

    private final SparseArray<Integer> owner = new SparseArray<>();
    private float lCx, lCy, rCx, rCy, stickR;
    private float lx, ly, rx, ry;
    private int held;

    public PadView(Context c, boolean autoFire) {
        super(c);
        this.autoFire = autoFire;
        this.labelShow = c.getString(R.string.pad_show);
        this.labelHide = c.getString(R.string.pad_hide);
        this.btns = new Btn[] {
            new Btn("A · " + c.getString(R.string.pad_jump), A, true),
            new Btn("B", B, true),
            new Btn("X · " + c.getString(R.string.pad_swap), X, true),
            new Btn("Y · " + c.getString(R.string.pad_act), Y, true),
            new Btn(c.getString(R.string.pad_fire), RT, false),
            new Btn(c.getString(R.string.pad_map), LB, false),
            new Btn("Back", BACK, false),
            new Btn(c.getString(R.string.pad_pause), START, false),
            new Btn("▲", DPAD_UP, false),
            new Btn("▼", DPAD_DOWN, false),
            new Btn("◀", DPAD_LEFT, false),
            new Btn("▶", DPAD_RIGHT, false),
        };
        stroke.setStyle(Paint.Style.STROKE);
        stroke.setStrokeWidth(3f);
        stroke.setColor(Color.argb(175, 245, 226, 210));
        text.setColor(Color.argb(230, 255, 245, 235));
        text.setTextAlign(Paint.Align.CENTER);
    }

    @Override protected void onSizeChanged(int w, int h, int ow, int oh) {
        float u = Math.min(w, h) / 12f;
        stickR = u * 1.65f;
        lCx = u * 2.3f; lCy = h - u * 2.6f;
        rCx = w - u * 2.3f; rCy = h - u * 2.6f;

        // Compact face buttons arched above/beside right stick
        float b = u * 0.72f;
        btns[0].r.set(rCx - u * 2.5f - b, h - u * 2.1f - b, rCx - u * 2.5f + b, h - u * 2.1f + b); // A (Jump / Confirm)
        btns[1].r.set(rCx - u * 2.5f - b, h - u * 3.9f - b, rCx - u * 2.5f + b, h - u * 3.9f + b); // B (Back / Skip)
        btns[2].r.set(rCx - u * 0.9f - b, h - u * 5.2f - b, rCx - u * 0.9f + b, h - u * 5.2f + b); // X (Swap)
        btns[3].r.set(rCx + u * 0.9f - b, h - u * 5.2f - b, rCx + u * 0.9f + b, h - u * 5.2f + b); // Y (Interact)

        // Fire trigger (RT) on upper-right, Map (LB) on upper-left
        float sw = u * 2.2f, sh = u * 0.95f;
        btns[4].r.set(w - u * 0.5f - sw, h - u * 7.2f, w - u * 0.5f, h - u * 7.2f + sh);
        btns[5].r.set(u * 0.5f, h - u * 7.2f, u * 0.5f + sw, h - u * 7.2f + sh);

        // Top center: Back + Start/Menu
        btns[6].r.set(w / 2f - u * 2.5f, u * 0.35f, w / 2f - u * 0.3f, u * 1.15f);
        btns[7].r.set(w / 2f + u * 0.3f, u * 0.35f, w / 2f + u * 2.5f, u * 1.15f);

        // Compact D-pad above left stick (handy for menus)
        float dx = u * 1.7f, dy = h - u * 5.3f, ds = u * 0.62f;
        btns[8].r.set(dx - ds * 0.6f, dy - ds * 1.6f, dx + ds * 0.6f, dy - ds * 0.4f);
        btns[9].r.set(dx - ds * 0.6f, dy + ds * 0.4f, dx + ds * 0.6f, dy + ds * 1.6f);
        btns[10].r.set(dx - ds * 1.6f, dy - ds * 0.6f, dx - ds * 0.4f, dy + ds * 0.6f);
        btns[11].r.set(dx + ds * 0.4f, dy - ds * 0.6f, dx + ds * 1.6f, dy + ds * 0.6f);

        toggle.set(w - u * 2.1f, u * 0.35f, w - u * 0.35f, u * 1.15f);
        text.setTextSize(u * 0.34f);
    }

    @Override protected void onDraw(Canvas cv) {
        fill.setColor(Color.argb(100, 18, 12, 28));
        cv.drawRoundRect(toggle, 12, 12, fill);
        cv.drawRoundRect(toggle, 12, 12, stroke);
        cv.drawText(shown ? labelHide : labelShow, toggle.centerX(), toggle.centerY() + text.getTextSize() / 3, text);
        if (!shown) return;

        // Left stick (Move)
        fill.setColor(Color.argb(55, 255, 255, 255));
        cv.drawCircle(lCx, lCy, stickR, fill);
        cv.drawCircle(lCx, lCy, stickR, stroke);
        fill.setColor(Color.argb(150, 240, 235, 220));
        cv.drawCircle(lCx + lx * stickR, lCy - ly * stickR, stickR * 0.38f, fill);

        // Right stick (Aim + Auto-Fire)
        boolean rFiring = autoFire && Math.hypot(rx, ry) > 0.35f;
        fill.setColor(rFiring ? Color.argb(80, 235, 70, 80) : Color.argb(55, 255, 255, 255));
        cv.drawCircle(rCx, rCy, stickR, fill);
        cv.drawCircle(rCx, rCy, stickR, stroke);
        fill.setColor(rFiring ? Color.argb(190, 245, 95, 95) : Color.argb(150, 240, 235, 220));
        cv.drawCircle(rCx + rx * stickR, rCy - ry * stickR, stickR * 0.38f, fill);

        for (Btn b : btns) {
            boolean down = (held & b.bits) != 0;
            fill.setColor(down ? Color.argb(165, 225, 78, 86) : Color.argb(75, 16, 12, 26));
            if (b.round) { cv.drawOval(b.r, fill); cv.drawOval(b.r, stroke); }
            else { cv.drawRoundRect(b.r, 12, 12, fill); cv.drawRoundRect(b.r, 12, 12, stroke); }
            cv.drawText(b.label, b.r.centerX(), b.r.centerY() + text.getTextSize() / 3, text);
        }
    }

    private int hit(float x, float y) {
        if (toggle.contains(x, y)) return -3;
        if (!shown) return Integer.MIN_VALUE;
        for (int i = 0; i < btns.length; i++) {
            RectF r = new RectF(btns[i].r);
            r.inset(-r.width() * 0.14f, -r.height() * 0.14f);
            if (r.contains(x, y)) return i;
        }
        float ldx = x - lCx, ldy = y - lCy;
        if (ldx * ldx + ldy * ldy < stickR * stickR * 2.1f) return -1;
        float rdx = x - rCx, rdy = y - rCy;
        if (rdx * rdx + rdy * rdy < stickR * stickR * 2.1f) return -2;
        return Integer.MIN_VALUE;
    }

    @Override public boolean onTouchEvent(MotionEvent e) {
        int a = e.getActionMasked(), idx = e.getActionIndex(), id = e.getPointerId(idx);
        switch (a) {
        case MotionEvent.ACTION_DOWN: case MotionEvent.ACTION_POINTER_DOWN: {
            int h = hit(e.getX(idx), e.getY(idx));
            if (h == Integer.MIN_VALUE) return a != MotionEvent.ACTION_DOWN || owner.size() > 0;
            if (h == -3) { shown = !shown; release(); invalidate(); return true; }
            owner.put(id, h);
            if (h >= 0) { held |= btns[h].bits; send(); }
            move(e);
            return true;
        }
        case MotionEvent.ACTION_MOVE:
            move(e);
            return true;
        case MotionEvent.ACTION_UP: case MotionEvent.ACTION_POINTER_UP: case MotionEvent.ACTION_CANCEL: {
            Integer h = owner.get(id);
            owner.remove(id);
            if (a == MotionEvent.ACTION_CANCEL || a == MotionEvent.ACTION_UP) owner.clear();
            if (h != null) {
                if (h == -1) { lx = 0; ly = 0; }
                else if (h == -2) { rx = 0; ry = 0; }
                else if (h >= 0) held &= ~btns[h].bits;
            }
            if (owner.size() == 0) { held = 0; lx = ly = rx = ry = 0; }
            send();
            return true;
        }
        }
        return true;
    }

    private void move(MotionEvent e) {
        boolean changed = false;
        for (int i = 0; i < e.getPointerCount(); i++) {
            Integer h = owner.get(e.getPointerId(i));
            if (h == null) continue;
            float x = e.getX(i), y = e.getY(i);
            if (h == -1) {
                float dx = (x - lCx) / stickR, dy = (y - lCy) / stickR, m = (float) Math.hypot(dx, dy);
                if (m > 1) { dx /= m; dy /= m; }
                if (dx != lx || -dy != ly) { lx = dx; ly = -dy; changed = true; }
            } else if (h == -2) {
                float dx = (x - rCx) / stickR, dy = (y - rCy) / stickR, m = (float) Math.hypot(dx, dy);
                if (m > 1) { dx /= m; dy /= m; }
                if (dx != rx || -dy != ry) { rx = dx; ry = -dy; changed = true; }
            }
        }
        if (changed) send();
    }

    private void release() { owner.clear(); held = 0; lx = ly = rx = ry = 0; send(); }

    private void send() {
        int rtVal = ((held & RT) != 0 || (autoFire && Math.hypot(rx, ry) > 0.35f)) ? 255 : 0;
        int ltVal = (held & LT) != 0 ? 255 : 0;
        GameActivity.nativeSetPad(held & 0xFFFF, ltVal, rtVal,
                (int) (lx * 32767), (int) (ly * 32767), (int) (rx * 32767), (int) (ry * 32767));
        invalidate();
    }
}
