plugins { id("com.android.application") }

android {
    namespace = "org.aetherstudio.health"
    compileSdk = 34

    defaultConfig {
        applicationId = "org.aetherstudio.health"
        minSdk = 34
        targetSdk = 34
        versionCode = 1
        versionName = "0.2.0"
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    buildFeatures {
        buildConfig = false
    }
}
