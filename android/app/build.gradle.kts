plugins {
    id("com.android.application")
}

android {
    namespace = "com.newfuturenow.raecn"
    compileSdk = 35

    defaultConfig {
        applicationId = "com.newfuturenow.raecn"
        minSdk = 26
        targetSdk = 35
        // The "Build Android" GitHub Action passes these in; local builds fall back to 1 / 1.0.0.
        versionCode = (project.findProperty("versionCode") as String?)?.toInt() ?: 1
        versionName = (project.findProperty("versionName") as String?) ?: "1.0.0"
    }

    // Release signing comes from environment variables set by the GitHub Action
    // (see SIGNING.md). With no keystore, only the debug build is made.
    val keystorePath: String? = System.getenv("KEYSTORE_FILE")
    signingConfigs {
        create("release") {
            if (keystorePath != null) {
                storeFile = file(keystorePath)
                storePassword = System.getenv("KEYSTORE_PASSWORD")
                keyAlias = System.getenv("KEY_ALIAS")
                keyPassword = System.getenv("KEY_PASSWORD") ?: System.getenv("KEYSTORE_PASSWORD")
            }
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            if (keystorePath != null) signingConfig = signingConfigs.getByName("release")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
}
