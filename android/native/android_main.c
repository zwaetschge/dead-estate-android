/*
 * android_main.c - SDL3 entry on Android for Dead Estate.
 * SDLActivity calls SDL_main on its SDLThread with <game dir> <user dir>.
 *
 * The game runs on its own thread with a large stack; this thread owns the SDL window,
 * hands ANativeWindow to DXVK (gfx/dxvk/hp_wsi.cpp), routes SDL audio (WASAPI -> SDL3),
 * hardware gamepads & twin-stick on-screen pad -> XInput pad 0, and touch/keys -> Win32 messages.
 */
#define _GNU_SOURCE
#include "w64.h"
#include <SDL3/SDL.h>
#include <android/log.h>
#include <android/native_window.h>
#include <jni.h>
#include <pthread.h>
#include <sys/stat.h>
#include <sys/system_properties.h>
#include <unistd.h>

void *hp_wsi_set_window(ANativeWindow *window);
int hp_wsi_has_window(void);
void hp_wsi_set_screen(uint32_t w, uint32_t h);
void hp_wsi_pause(int paused, int wait_ms);
void hp_dxvk_save_pipeline_cache(void) __attribute__((weak));
void w64_user32_set_screen(int w, int h);
void w64_user32_post_input(uint32_t msg, uint64_t wp, uint64_t lp);
void w64_user32_key_state(int vk, int down);
void w64_user32_mouse_pos(int x, int y);
void w64_user32_raw_mouse(int dx, int dy, uint16_t buttons, int16_t wheel);
void w64_user32_key(int vk, int down);
void w64_user32_hold_frames(int n);
void w64_user32_click(int x, int y);
unsigned long hp_present_count(void);
void w64_xinput_set(int idx, int connected, uint16_t buttons, uint8_t lt, uint8_t rt,
                    int16_t lx, int16_t ly, int16_t rx, int16_t ry);
int ds_vk_driver_init(const char *userdir);
const char *ds_vk_driver_summary(void);
const char *ds_vk_gpu_name(void);
const char *ds_vk_gpu_vendor(void);
int ds_vk_is_mali(void);

void w64_shutdown(int code)
{
    w64_log("[android] exit %d", code);
    _exit(code);
}

static void env_from_property(void)
{
    char v[PROP_VALUE_MAX] = "";
    __system_property_get("debug.deadestate.env", v);
    if (!v[0]) return;
    char *save = NULL;
    for (char *t = strtok_r(v, ";", &save); t; t = strtok_r(NULL, ";", &save)) {
        char *eq = strchr(t, '=');
        if (!eq) continue;
        *eq = 0;
        setenv(t, eq + 1, 1);
        __android_log_print(ANDROID_LOG_INFO, "deadestate", "env %s=%s", t, eq + 1);
    }
}

static int g_rc = -1;
static void *game_thread(void *arg)
{
    (void)arg;
    if (w64_load(w64_gamedir)) { w64_log("[android] cannot load the game from %s", w64_gamedir); g_rc = 2; return NULL; }
    g_rc = w64_run_entry();
    w64_log("[android] game returned %d", g_rc);
    w64_shutdown(g_rc);
    return NULL;
}

static SDL_Window *g_win;

static void attach_surface(void)
{
    ANativeWindow *nw = SDL_GetPointerProperty(SDL_GetWindowProperties(g_win), SDL_PROP_WINDOW_ANDROID_WINDOW_POINTER, NULL);
    hp_wsi_set_window(nw);
    w64_log("[android] surface %p", (void *)nw);
}

#define WM_ACTIVATEAPP 0x001C

static bool SDLCALL app_lifecycle_watch(void *userdata, SDL_Event *e)
{
    (void)userdata;
    if (e->type == SDL_EVENT_WILL_ENTER_BACKGROUND) {
        w64_user32_post_input(WM_ACTIVATEAPP, 0, 0);
        hp_wsi_pause(1, 2000);
        hp_wsi_set_window(NULL);
        if (hp_dxvk_save_pipeline_cache) hp_dxvk_save_pipeline_cache();
        w64_log("[android] paused (surface detached)");
    } else if (e->type == SDL_EVENT_DID_ENTER_FOREGROUND) {
        attach_surface();
        hp_wsi_pause(0, 0);
        w64_user32_post_input(WM_ACTIVATEAPP, 1, 0);
    }
    return true;
}

/* ---- audio: WASAPI (OpenAL Soft) -> SDL3 audio stream ---- */
static SDL_AudioStream *g_astream;
static int g_ach = 2;
int w64_audio_sink_open(int rate, int channels)
{
    SDL_AudioSpec spec = { SDL_AUDIO_F32, channels, rate };
    g_astream = SDL_OpenAudioDeviceStream(SDL_AUDIO_DEVICE_DEFAULT_PLAYBACK, &spec, NULL, NULL);
    if (!g_astream) { w64_log("[android] audio: %s", SDL_GetError()); return -1; }
    g_ach = channels;
    SDL_ResumeAudioStreamDevice(g_astream);
    return 0;
}
void w64_audio_sink_write(const float *frames, int n) { if (g_astream) SDL_PutAudioStreamData(g_astream, frames, n * g_ach * (int)sizeof(float)); }
int w64_audio_sink_queued(void) { return g_astream ? SDL_GetAudioStreamQueued(g_astream) / (g_ach * (int)sizeof(float)) : 0; }

/* ---- gamepads -> XInput pad 0 (SDL hardware gamepad + on-screen twin-stick PadView) ---- */
static SDL_Gamepad *g_pad;
static struct { uint16_t buttons; uint8_t lt, rt; int16_t lx, ly, rx, ry; } g_hw, g_vpad;
static pthread_mutex_t g_pad_mu = PTHREAD_MUTEX_INITIALIZER;
static void pad_publish(void)
{
    pthread_mutex_lock(&g_pad_mu);
    #define PICK(f) (g_vpad.f ? g_vpad.f : g_hw.f)
    w64_xinput_set(0, 1, g_hw.buttons | g_vpad.buttons,
                   g_hw.lt > g_vpad.lt ? g_hw.lt : g_vpad.lt,
                   g_hw.rt > g_vpad.rt ? g_hw.rt : g_vpad.rt,
                   PICK(lx), PICK(ly), PICK(rx), PICK(ry));
    #undef PICK
    pthread_mutex_unlock(&g_pad_mu);
}
static uint16_t xbutton(int b)
{
    switch (b) {
    case SDL_GAMEPAD_BUTTON_SOUTH: return 0x1000; case SDL_GAMEPAD_BUTTON_EAST: return 0x2000;
    case SDL_GAMEPAD_BUTTON_WEST: return 0x4000; case SDL_GAMEPAD_BUTTON_NORTH: return 0x8000;
    case SDL_GAMEPAD_BUTTON_BACK: return 0x20; case SDL_GAMEPAD_BUTTON_START: return 0x10;
    case SDL_GAMEPAD_BUTTON_LEFT_STICK: return 0x40; case SDL_GAMEPAD_BUTTON_RIGHT_STICK: return 0x80;
    case SDL_GAMEPAD_BUTTON_LEFT_SHOULDER: return 0x100; case SDL_GAMEPAD_BUTTON_RIGHT_SHOULDER: return 0x200;
    case SDL_GAMEPAD_BUTTON_DPAD_UP: return 0x1; case SDL_GAMEPAD_BUTTON_DPAD_DOWN: return 0x2;
    case SDL_GAMEPAD_BUTTON_DPAD_LEFT: return 0x4; case SDL_GAMEPAD_BUTTON_DPAD_RIGHT: return 0x8;
    }
    return 0;
}
static int16_t inv(int16_t v) { return v == -32768 ? 32767 : (int16_t)-v; }
static void gamepad_event(const SDL_Event *e)
{
    switch (e->type) {
    case SDL_EVENT_GAMEPAD_ADDED:
        if (!g_pad) { g_pad = SDL_OpenGamepad(e->gdevice.which); w64_log("[android] gamepad %s", g_pad ? SDL_GetGamepadName(g_pad) : "?"); }
        break;
    case SDL_EVENT_GAMEPAD_REMOVED:
        if (g_pad && SDL_GetGamepadID(g_pad) == e->gdevice.which) { SDL_CloseGamepad(g_pad); g_pad = NULL; memset(&g_hw, 0, sizeof g_hw); }
        break;
    case SDL_EVENT_GAMEPAD_BUTTON_DOWN: case SDL_EVENT_GAMEPAD_BUTTON_UP: {
        uint16_t m = xbutton(e->gbutton.button);
        if (e->gbutton.down) g_hw.buttons |= m; else g_hw.buttons &= (uint16_t)~m;
        break;
    }
    case SDL_EVENT_GAMEPAD_AXIS_MOTION: {
        int16_t v = e->gaxis.value;
        switch (e->gaxis.axis) {
        case SDL_GAMEPAD_AXIS_LEFTX: g_hw.lx = v; break;
        case SDL_GAMEPAD_AXIS_LEFTY: g_hw.ly = inv(v); break;
        case SDL_GAMEPAD_AXIS_RIGHTX: g_hw.rx = v; break;
        case SDL_GAMEPAD_AXIS_RIGHTY: g_hw.ry = inv(v); break;
        case SDL_GAMEPAD_AXIS_LEFT_TRIGGER: g_hw.lt = (uint8_t)(v > 0 ? v >> 7 : 0); break;
        case SDL_GAMEPAD_AXIS_RIGHT_TRIGGER: g_hw.rt = (uint8_t)(v > 0 ? v >> 7 : 0); break;
        }
        break;
    }
    default: return;
    }
    pad_publish();
}

/* ---- JNI bridge for PadView.java ---- */
static int g_sw, g_sh;
JNIEXPORT void JNICALL Java_ch_plum_deadestate_GameActivity_nativeSetPad(JNIEnv *env, jclass cls, jint buttons, jint lt, jint rt,
                                                                         jint lx, jint ly, jint rx, jint ry)
{
    (void)env; (void)cls;
    pthread_mutex_lock(&g_pad_mu);
    g_vpad.buttons = (uint16_t)buttons; g_vpad.lt = (uint8_t)lt; g_vpad.rt = (uint8_t)rt;
    g_vpad.lx = (int16_t)lx; g_vpad.ly = (int16_t)ly; g_vpad.rx = (int16_t)rx; g_vpad.ry = (int16_t)ry;
    pthread_mutex_unlock(&g_pad_mu);
    pad_publish();
}
static void *tap_thread(void *arg)
{
    intptr_t v = (intptr_t)arg;
    w64_user32_click((int)(v >> 16), (int)(v & 0xFFFF));
    return NULL;
}
JNIEXPORT void JNICALL Java_ch_plum_deadestate_GameActivity_nativeTap(JNIEnv *env, jclass cls, jfloat x, jfloat y)
{
    (void)env; (void)cls;
    pthread_t th;
    intptr_t v = ((intptr_t)(x * g_sw) << 16) | ((intptr_t)(y * g_sh) & 0xFFFF);
    if (pthread_create(&th, NULL, tap_thread, (void *)v) == 0) pthread_detach(th);
}

/* ---- touch -> mouse (when PadView is hidden or outside pad controls) ---- */
#define WM_MOUSEMOVE   0x0200
#define WM_LBUTTONDOWN 0x0201
#define WM_LBUTTONUP   0x0202
static SDL_FingerID g_finger;
static int g_finger_down, g_lx, g_ly;
static unsigned long g_down_frame;
static uint64_t mlp(int x, int y) { return (uint64_t)(uint16_t)x | ((uint64_t)(uint16_t)y << 16); }
static void touch(const SDL_TouchFingerEvent *f, int kind)
{
    int x = (int)(f->x * g_sw), y = (int)(f->y * g_sh);
    if (kind == SDL_EVENT_FINGER_DOWN) {
        if (g_finger_down) return;
        g_finger = f->fingerID; g_finger_down = 1;
        w64_user32_mouse_pos(x, y);
        w64_user32_post_input(WM_MOUSEMOVE, 0, mlp(x, y));
        w64_user32_raw_mouse(x - g_lx, y - g_ly, 0, 0);
        w64_user32_key_state(1, 1);
        w64_user32_raw_mouse(0, 0, 0x0001, 0);
        w64_user32_post_input(WM_LBUTTONDOWN, 1, mlp(x, y));
        g_down_frame = hp_present_count();
    } else if (f->fingerID == g_finger && g_finger_down) {
        w64_user32_mouse_pos(x, y);
        if (kind == SDL_EVENT_FINGER_MOTION) {
            w64_user32_raw_mouse(x - g_lx, y - g_ly, 0, 0);
            w64_user32_post_input(WM_MOUSEMOVE, 1, mlp(x, y));
        } else {
            g_finger_down = 0;
            if (hp_present_count() < g_down_frame + 2) w64_user32_hold_frames(2);
            w64_user32_key_state(1, 0);
            w64_user32_raw_mouse(0, 0, 0x0002, 0);
            w64_user32_post_input(WM_LBUTTONUP, 0, mlp(x, y));
        }
    } else return;
    g_lx = x; g_ly = y;
}

static int vk_from_scancode(int sc)
{
    if (sc >= 4 && sc <= 29) return 'A' + (sc - 4);
    if (sc >= 30 && sc <= 38) return '1' + (sc - 30);
    if (sc == 39) return '0';
    if (sc >= 58 && sc <= 69) return 0x70 + (sc - 58);
    switch (sc) {
    case 40: return 0x0D; case 41: return 0x1B; case 42: return 0x08; case 43: return 0x09; case 44: return 0x20;
    case 45: return 0xBD; case 46: return 0xBB; case 47: return 0xDB; case 48: return 0xDD; case 49: return 0xDC;
    case 51: return 0xBA; case 52: return 0xDE; case 53: return 0xC0; case 54: return 0xBC; case 55: return 0xBE;
    case 56: return 0xBF; case 57: return 0x14;
    case 73: return 0x2D; case 74: return 0x24; case 75: return 0x21; case 76: return 0x2E; case 77: return 0x23;
    case 78: return 0x22; case 79: return 0x27; case 80: return 0x25; case 81: return 0x28; case 82: return 0x26;
    case 224: case 228: return 0x11;
    case 225: case 229: return 0x10;
    case 226: case 230: return 0x12;
    }
    return 0;
}

static void key(const SDL_KeyboardEvent *k)
{
    int vk = vk_from_scancode(k->scancode);
    if (vk) w64_user32_key(vk, k->type == SDL_EVENT_KEY_DOWN);
}

__attribute__((visibility("default"))) int SDL_main(int argc, char *argv[])
{
    env_from_property();
    snprintf(w64_gamedir, sizeof w64_gamedir, "%s", argc > 1 ? argv[1] : "/sdcard/Android/data/ch.plum.deadestate/files/game");
    snprintf(w64_userdir, sizeof w64_userdir, "%s", argc > 2 ? argv[2] : "/sdcard/Android/data/ch.plum.deadestate/files/user");
    mkdir(w64_userdir, 0777);
    setenv("DXVK_STATE_CACHE_PATH", w64_userdir, 0);
    if (!getenv("DXVK_CONFIG_FILE")) {
        char confp[1200];
        snprintf(confp, sizeof confp, "%s/dxvk.conf", w64_userdir);
        FILE *cf = fopen(confp, "w");
        if (cf) {
            fputs("d3d11.disableMsaa = True\nd3d11.relaxedBarriers = True\n", cf);
            fclose(cf);
            setenv("DXVK_CONFIG_FILE", confp, 0);
        }
    }
    char logp[1200];
    /* Launcher diagnostics: a marker file turns on the magenta present test pattern, which tells
       a broken surface path (still black) from a black DXVK blit (magenta). */
    {
        char flag[1100];
        snprintf(flag, sizeof flag, "%s/test_pattern", w64_userdir);
        if (access(flag, F_OK) == 0) {
            setenv("HP_TEST_PATTERN", "1", 1);
            setenv("HP_BACKBUFFER_PROBE", "1", 1);
            setenv("HP_DRAW_PROBE", "1", 1);
            w64_log("[android] test pattern enabled (user/test_pattern)");
        }
        /* Second stage of the black-screen diagnosis: the game frame is replaced by a steady
           verdict colour computed from three synchronous readbacks (swap chain image clear, back
           buffer clear, hardware blit back buffer -> swap chain image): white = all three land,
           cyan = clears land but the hardware blit does not, red = the back buffer clear does not
           land, yellow = swap chain readback broken. */
        snprintf(flag, sizeof flag, "%s/test_pattern_src", w64_userdir);
        if (access(flag, F_OK) == 0) {
            setenv("HP_PRESENT_SRC_FILL", "5", 1);
            setenv("HP_BACKBUFFER_PROBE", "1", 1);
            setenv("HP_DRAW_PROBE", "1", 1);
            w64_log("[android] present test 2 enabled: verdict colour (white/cyan/red/yellow) from synchronous readbacks (user/test_pattern_src)");
        }
    }
    snprintf(logp, sizeof logp, "%s/runtime.log", w64_userdir);
    unlink(logp);
    setenv("W64_LOGFILE", logp, 0);
    if (getenv("W64_TRACE")) w64_trace = atoi(getenv("W64_TRACE"));
    /* Vulkan driver before DXVK creates its instance: system loader, or a driver .so imported
     * in the launcher (user/driver.conf). Failure falls back to the system driver. */
    ds_vk_driver_init(w64_userdir);
    w64_log("[android] Vulkan driver: %s", ds_vk_driver_summary());
    w64_log("[android] GPU: %s (%s)%s", ds_vk_gpu_name()[0] ? ds_vk_gpu_name() : "unknown",
            ds_vk_gpu_vendor()[0] ? ds_vk_gpu_vendor() : "?", ds_vk_is_mali() ? " [mali: fixed surface]" : "");
    { extern int g_eh_trace; if (getenv("W64_EH_TRACE")) g_eh_trace = 1; }
    if (chdir(w64_gamedir)) {}

    SDL_SetHint(SDL_HINT_ORIENTATIONS, "LandscapeLeft LandscapeRight");
    if (!SDL_Init(SDL_INIT_VIDEO | SDL_INIT_EVENTS | SDL_INIT_AUDIO | SDL_INIT_GAMEPAD)) { w64_log("[android] SDL_Init: %s", SDL_GetError()); return 1; }
    g_win = SDL_CreateWindow("Dead Estate", 0, 0, SDL_WINDOW_FULLSCREEN);
    if (!g_win) { w64_log("[android] SDL_CreateWindow: %s", SDL_GetError()); return 1; }
    SDL_GetWindowSizeInPixels(g_win, &g_sw, &g_sh);
    const char *rs = getenv("W64_RENDER_SIZE");
    if (rs) sscanf(rs, "%dx%d", &g_sw, &g_sh);
    if (g_sw < g_sh) { int t = g_sw; g_sw = g_sh; g_sh = t; }
    if (rs) { g_sw &= ~15; g_sh &= ~15; }
    w64_user32_set_screen(g_sw, g_sh);
    hp_wsi_set_screen((uint32_t)g_sw, (uint32_t)g_sh);
    char scr[32];
    snprintf(scr, sizeof scr, "%dx%d", g_sw, g_sh);
    setenv("W64_SCREEN", scr, 1);
    w64_log("[android] game %s user %s screen %dx%d", w64_gamedir, w64_userdir, g_sw, g_sh);
    attach_surface();
    SDL_AddEventWatch(app_lifecycle_watch, NULL);
    /* Connect XInput pad 0 before game boot so Dead Estate starts in native twin-stick gamepad mode. */
    pad_publish();

    pthread_attr_t at;
    pthread_attr_init(&at);
    pthread_attr_setstacksize(&at, 512u << 20);
    pthread_t th;
    if (pthread_create(&th, &at, game_thread, NULL)) { w64_log("[android] pthread_create failed"); return 1; }

    for (;;) {
        SDL_Event e;
        if (!SDL_WaitEventTimeout(&e, 200)) continue;
        switch (e.type) {
        case SDL_EVENT_FINGER_DOWN: case SDL_EVENT_FINGER_MOTION: case SDL_EVENT_FINGER_UP:
            touch(&e.tfinger, e.type);
            break;
        case SDL_EVENT_KEY_DOWN: case SDL_EVENT_KEY_UP:
            key(&e.key);
            break;
        case SDL_EVENT_GAMEPAD_ADDED: case SDL_EVENT_GAMEPAD_REMOVED: case SDL_EVENT_GAMEPAD_BUTTON_DOWN:
        case SDL_EVENT_GAMEPAD_BUTTON_UP: case SDL_EVENT_GAMEPAD_AXIS_MOTION:
            gamepad_event(&e);
            break;
        case SDL_EVENT_WINDOW_RESTORED:
        case SDL_EVENT_WINDOW_SHOWN:
        case SDL_EVENT_WINDOW_EXPOSED:
            if (!hp_wsi_has_window()) {
                attach_surface();
                if (hp_wsi_has_window()) {
                    hp_wsi_pause(0, 0);
                    w64_user32_post_input(WM_ACTIVATEAPP, 1, 0);
                }
            }
            break;
        case SDL_EVENT_TERMINATING:
        case SDL_EVENT_QUIT:
            w64_shutdown(0);
            break;
        default:
            break;
        }
    }
    return 0;
}
