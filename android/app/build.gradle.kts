plugins { id("com.android.application") }

android {
    namespace = "ch.plum.deadestate"
    compileSdk = 35
    ndkVersion = "27.3.13750724"
    buildToolsVersion = "35.0.0"
    defaultConfig {
        applicationId = "ch.plum.deadestate"
        minSdk = 29
        targetSdk = 35
        versionCode = 10
        versionName = "0.2.8"
        ndk { abiFilters += "arm64-v8a" }
        val isLazy = System.getenv("DEADESTATE_LAZY_JIT") != "0"
        buildConfigField("boolean", "LAZY_JIT", isLazy.toString())
    }
    buildFeatures { buildConfig = true }
    packaging { jniLibs { useLegacyPackaging = true } }
    val ks = System.getenv("DEADESTATE_KEYSTORE")
    signingConfigs {
        if (ks != null) create("own") {
            storeFile = file(ks)
            storePassword = System.getenv("DEADESTATE_KEYSTORE_PASSWORD")
            keyAlias = System.getenv("DEADESTATE_KEY_ALIAS")
            keyPassword = System.getenv("DEADESTATE_KEY_PASSWORD")
        }
    }
    buildTypes {
        getByName("debug") { isDebuggable = true }
        getByName("release") {
            isMinifyEnabled = false
            signingConfig = signingConfigs.getByName(if (ks != null) "own" else "debug")
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
}
