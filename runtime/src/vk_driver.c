/*
 * vk_driver.c - Vulkan driver selection for the Android build (system loader or an
 * imported Adrenotools-style driver .so the launcher put into files/drivers/<name>/).
 *
 * DXVK Native resolves every Vulkan entry point through vkGetInstanceProcAddr. On Android
 * that pointer is redirected here (gfx/dxvk/hp_wsi.cpp: dxvkAndroidSetInstanceProcAddr) so a
 * driver .so opened with dlopen() - Mesa Turnip, a vendor driver, an Adrenotools pack - can
 * replace the system driver without touching the linked libvulkan loader.
 *
 * Selection comes from the launcher (<user dir>/driver.conf, written by Launcher.java):
 *     mode=custom | system | auto
 *     name=<display name>            (diagnostics only)
 *     lib=<absolute path to the .so>
 * Environment overrides for debugging: DE_VK_DRIVER, DE_VK_DRIVER_LIB, DE_VK_DRIVER_NAME.
 *
 * Every failure path logs the reason and falls back to the system Vulkan driver: a broken or
 * unsupported custom driver must never crash the port.
 */
#define _GNU_SOURCE
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>

#ifdef __ANDROID__
#include <android/log.h>
#include <dlfcn.h>
#include <unistd.h>
#include <vulkan/vulkan.h>
#define VKLOG(...) __android_log_print(ANDROID_LOG_INFO, "deadestate", __VA_ARGS__)
#else
#define VKLOG(...) ((void)0)
#endif

void w64_log(const char *fmt, ...);

/* The Vulkan entry point DXVK resolves everything through (gfx/dxvk/prepare.py patches
 * src/vulkan/vulkan_loader.cpp to call dxvkAndroidGetInstanceProcAddr). Owned here so a
 * driver .so can replace the system loader; NULL means "use the linked libvulkan loader". */
static void *g_instance_proc_addr;

void dxvkAndroidSetInstanceProcAddr(void *entry) { g_instance_proc_addr = entry; }

void *dxvkAndroidGetInstanceProcAddrRaw(void) { return g_instance_proc_addr; }

static char g_summary[512] = "system (default)";
static char g_lib[1024];
static char g_name[128];

const char *ds_vk_driver_summary(void) { return g_summary; }

static void set_summary(const char *fmt, const char *a, const char *b)
{
    snprintf(g_summary, sizeof g_summary, fmt, a ? a : "", b ? b : "");
    VKLOG("%s", g_summary);
    w64_log("[vk] %s", g_summary);
}

/* ---- GPU identity (vendor + device name) ------------------------------------------------ */
/* Probed through the active driver, so the launcher/copy-log reports the GPU that DXVK will
 * really use. Mali (vendor 0x13B5) needs special handling: see hp_wsi.cpp resizeWindow. */
static char g_gpu_name[160] = "";
static char g_gpu_vendor[48] = "";
static int g_gpu_mali = 0;

const char *ds_vk_gpu_name(void) { return g_gpu_name; }
const char *ds_vk_gpu_vendor(void) { return g_gpu_vendor; }
int ds_vk_is_mali(void) { return g_gpu_mali; }

#ifdef __ANDROID__
static void probe_gpu_identity(void *entry)
{
    PFN_vkGetInstanceProcAddr gipa = (PFN_vkGetInstanceProcAddr)entry;
    if (!gipa) return;
    PFN_vkCreateInstance create = (PFN_vkCreateInstance)gipa(NULL, "vkCreateInstance");
    if (!create) return;
    VkApplicationInfo app;
    memset(&app, 0, sizeof app);
    app.sType = VK_STRUCTURE_TYPE_APPLICATION_INFO;
    app.apiVersion = VK_API_VERSION_1_1;
    VkInstanceCreateInfo ici;
    memset(&ici, 0, sizeof ici);
    ici.sType = VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO;
    ici.pApplicationInfo = &app;
    VkInstance inst = VK_NULL_HANDLE;
    if (create(&ici, NULL, &inst) != VK_SUCCESS || !inst) return;
    PFN_vkEnumeratePhysicalDevices enum_devs =
        (PFN_vkEnumeratePhysicalDevices)gipa(inst, "vkEnumeratePhysicalDevices");
    PFN_vkGetPhysicalDeviceProperties get_props =
        (PFN_vkGetPhysicalDeviceProperties)gipa(inst, "vkGetPhysicalDeviceProperties");
    PFN_vkDestroyInstance destroy = (PFN_vkDestroyInstance)gipa(inst, "vkDestroyInstance");
    if (enum_devs && get_props) {
        uint32_t count = 0;
        VkPhysicalDevice dev = VK_NULL_HANDLE;
        if (enum_devs(inst, &count, NULL) == VK_SUCCESS && count > 0 && enum_devs(inst, &count, &dev) == VK_SUCCESS && dev) {
            VkPhysicalDeviceProperties props;
            get_props(dev, &props);
            snprintf(g_gpu_name, sizeof g_gpu_name, "%s", props.deviceName);
            switch (props.vendorID) {
            case 0x13B5: snprintf(g_gpu_vendor, sizeof g_gpu_vendor, "ARM"); g_gpu_mali = 1; break;
            case 0x5143: snprintf(g_gpu_vendor, sizeof g_gpu_vendor, "Qualcomm"); break;
            case 0x10DE: snprintf(g_gpu_vendor, sizeof g_gpu_vendor, "NVIDIA"); break;
            case 0x1002: snprintf(g_gpu_vendor, sizeof g_gpu_vendor, "AMD"); break;
            case 0x8086: snprintf(g_gpu_vendor, sizeof g_gpu_vendor, "Intel"); break;
            default:     snprintf(g_gpu_vendor, sizeof g_gpu_vendor, "0x%04x", props.vendorID); break;
            }
            if (props.deviceName && strstr(props.deviceName, "Mali")) g_gpu_mali = 1;
        }
    }
    if (destroy) destroy(inst, NULL);
}
#endif

/* ---- driver.conf ---- */
static void trim(char *s)
{
    size_t n = strlen(s);
    while (n && (s[n - 1] == '\n' || s[n - 1] == '\r' || s[n - 1] == ' ' || s[n - 1] == '\t')) s[--n] = 0;
}

static void read_conf(const char *userdir, char *mode, size_t msz, char *lib, size_t lsz, char *name, size_t nsz)
{
    snprintf(mode, msz, "auto");
    lib[0] = name[0] = 0;
    char path[1200];
    snprintf(path, sizeof path, "%s/driver.conf", userdir);
    FILE *f = fopen(path, "r");
    if (!f) return;
    char line[1200];
    while (fgets(line, sizeof line, f)) {
        trim(line);
        char *eq = strchr(line, '=');
        if (!eq) continue;
        *eq = 0;
        const char *k = line, *v = eq + 1;
        if (!strcmp(k, "mode")) snprintf(mode, msz, "%s", v);
        else if (!strcmp(k, "lib")) snprintf(lib, lsz, "%s", v);
        else if (!strcmp(k, "name")) snprintf(name, nsz, "%s", v);
    }
    fclose(f);
}

#ifdef __ANDROID__
/* A driver that cannot create an instance with at least one physical device is unusable:
 * treat it as a load failure and fall back instead of letting DXVK die on it. */
static int probe_driver(void *entry, char *devname, size_t dn)
{
    PFN_vkGetInstanceProcAddr gipa = (PFN_vkGetInstanceProcAddr)entry;
    PFN_vkCreateInstance create = (PFN_vkCreateInstance)gipa(NULL, "vkCreateInstance");
    if (!create) return 0;
    VkApplicationInfo app;
    memset(&app, 0, sizeof app);
    app.sType = VK_STRUCTURE_TYPE_APPLICATION_INFO;
    app.apiVersion = VK_API_VERSION_1_1;
    VkInstanceCreateInfo ici;
    memset(&ici, 0, sizeof ici);
    ici.sType = VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO;
    ici.pApplicationInfo = &app;
    VkInstance inst = VK_NULL_HANDLE;
    if (create(&ici, NULL, &inst) != VK_SUCCESS || !inst) return 0;
    PFN_vkEnumeratePhysicalDevices enum_devs =
        (PFN_vkEnumeratePhysicalDevices)gipa(inst, "vkEnumeratePhysicalDevices");
    PFN_vkGetPhysicalDeviceProperties get_props =
        (PFN_vkGetPhysicalDeviceProperties)gipa(inst, "vkGetPhysicalDeviceProperties");
    PFN_vkDestroyInstance destroy = (PFN_vkDestroyInstance)gipa(inst, "vkDestroyInstance");
    uint32_t count = 0;
    int ok = enum_devs && enum_devs(inst, &count, NULL) == VK_SUCCESS && count > 0;
    if (ok && devname && dn && get_props) {
        VkPhysicalDevice dev = VK_NULL_HANDLE;
        uint32_t one = 1;
        if (enum_devs(inst, &one, &dev) == VK_SUCCESS && dev) {
            VkPhysicalDeviceProperties props;
            get_props(dev, &props);
            snprintf(devname, dn, "%s", props.deviceName);
        }
    }
    if (destroy) destroy(inst, NULL);
    return ok;
}

static int load_driver(const char *libpath, const char *label, const char *userdir)
{
    if (access(libpath, R_OK) != 0) {
        set_summary("system fallback (custom driver missing) %s", label, NULL);
        return 0;
    }
    /* Mesa keeps its disk shader cache next to the app's writable dir. */
    char cache[1200];
    snprintf(cache, sizeof cache, "%s/driver_cache", userdir);
    mkdir(cache, 0777);
    setenv("MESA_SHADER_CACHE_DIR", cache, 0);
    setenv("MESA_GLSL_CACHE_DIR", cache, 0);
    setenv("TMPDIR", cache, 0);
    setenv("MESA_SHADER_CACHE_DISABLE", "false", 0);

    /* Driver packs built for Android (Mesa PanVK, Vulkan vendor drivers) link against platform
       libraries that live in the vendor/system partitions - libhardware.so for gralloc, for
       example - and the app's linker namespace does not expose them, so dlopen() fails with
       "library \"libhardware.so\" not found". Pre-load them with RTLD_GLOBAL so the driver's
       own dependencies resolve; on a device without them this is a no-op. */
    static const char *kPlatformLibs[] = {
        "/vendor/lib64/libhardware.so", "/system/lib64/libhardware.so",
        "/vendor/lib64/libcutils.so", "/system/lib64/libcutils.so",
        "/vendor/lib64/libsync.so", "/system/lib64/libsync.so",
        "/vendor/lib64/libhidlbase.so", "/system/lib64/libhidlbase.so",
    };
    int preloaded = 0;
    char tried[512] = "";
    for (size_t i = 0; i < sizeof kPlatformLibs / sizeof kPlatformLibs[0]; i++) {
        if (dlopen(kPlatformLibs[i], RTLD_NOW | RTLD_GLOBAL)) preloaded++;
        else if (access(kPlatformLibs[i], R_OK) == 0) {
            size_t used = strlen(tried);
            snprintf(tried + used, sizeof tried - used, " %s", kPlatformLibs[i]);
        }
    }
    if (preloaded || tried[0])
        w64_log("[vk] platform preload: %d ok, unloadable:%s", preloaded, tried[0] ? tried : " none");
    void *h = dlopen(libpath, RTLD_NOW | RTLD_LOCAL);

    if (!h) {
        const char *err = dlerror();
        set_summary("system fallback (dlopen failed) %s %s", label, err ? err : "unknown");
        return 0;
    }
    void *entry = dlsym(h, "vkGetInstanceProcAddr");
    if (!entry) {
        dlclose(h);
        set_summary("system fallback (no vkGetInstanceProcAddr) %s", label, NULL);
        return 0;
    }
    char devname[256] = "";
    if (!probe_driver(entry, devname, sizeof devname)) {
        dlclose(h);
        set_summary("system fallback (no Vulkan adapter) %s", label, NULL);
        return 0;
    }
    dxvkAndroidSetInstanceProcAddr(entry);
    probe_gpu_identity(entry);
    set_summary("custom '%s' via %s", devname[0] ? devname : label, libpath);
    return 1;
}
#endif /* __ANDROID__ */

/*
 * Called from SDL_main() before the game thread starts, i.e. before DXVK creates its
 * VkInstance. Returns 1 when a custom driver is active.
 */
#ifdef __ANDROID__
static void probe_system_gpu(void)
{
    if (g_gpu_name[0]) return;
    void *sysvk = dlopen("libvulkan.so", RTLD_NOW | RTLD_LOCAL);
    if (!sysvk) sysvk = dlopen("libvulkan.so.1", RTLD_NOW | RTLD_LOCAL);
    if (!sysvk) return;
    probe_gpu_identity(dlsym(sysvk, "vkGetInstanceProcAddr"));
    dlclose(sysvk);
}
#endif

int ds_vk_driver_init(const char *userdir)
{
    char mode[32], lib[1024], name[128];
#ifdef __ANDROID__
    probe_system_gpu();
#endif
    read_conf(userdir ? userdir : ".", mode, sizeof mode, lib, sizeof lib, name, sizeof name);
    if (getenv("DE_VK_DRIVER")) snprintf(mode, sizeof mode, "%s", getenv("DE_VK_DRIVER"));
    if (getenv("DE_VK_DRIVER_LIB")) snprintf(lib, sizeof lib, "%s", getenv("DE_VK_DRIVER_LIB"));
    if (getenv("DE_VK_DRIVER_NAME")) snprintf(name, sizeof name, "%s", getenv("DE_VK_DRIVER_NAME"));
    snprintf(g_lib, sizeof g_lib, "%s", lib);
    snprintf(g_name, sizeof g_name, "%s", name);

    if (!strcmp(mode, "custom") && lib[0]) {
#ifdef __ANDROID__
        return load_driver(lib, name[0] ? name : "custom driver", userdir ? userdir : ".");
#else
        set_summary("system (custom driver unsupported on host) %s", lib, NULL);
        return 0;
#endif
    }
    if (!strcmp(mode, "system")) {
        set_summary("system (manually selected)", NULL, NULL);
        return 0;
    }
    if (lib[0]) {
        /* Auto with an imported driver: use it, but keep the system driver as a safety net. */
#ifdef __ANDROID__
        if (load_driver(lib, name[0] ? name : "custom driver", userdir ? userdir : ".")) {
            VKLOG("Vulkan driver auto-selected: %s", g_summary);
            return 1;
        }
        return 0;
#else
        set_summary("system (imported driver needs Android) %s", lib, NULL);
        return 0;
#endif
    }
    set_summary("system (auto)", NULL, NULL);
    return 0;
}
