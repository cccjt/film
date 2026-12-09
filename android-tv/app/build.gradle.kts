import java.util.Properties

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
}

android {
    namespace = "com.film.tv"
    compileSdk = 36

    defaultConfig {
        applicationId = "com.film.tv"
        // Compose 1.10 起最低 Android 6.0（API 23）
        minSdk = 23
        targetSdk = 36
        versionCode = 1
        versionName = "1.0.0"

        // 默认地址为占位符；本地构建可在 android-tv/local.properties 配置
        // API_BASE_URL / APP_ACCESS_KEY（该文件已 gitignore，不入库）。
        val localProps = Properties()
        val localFile = rootProject.file("local.properties")
        if (localFile.exists()) {
            localFile.inputStream().use { localProps.load(it) }
        }
        val apiBaseUrl = localProps.getProperty("API_BASE_URL", "https://YOUR_DOMAIN/api")
        val appAccessKey = localProps.getProperty("APP_ACCESS_KEY", "")
        buildConfigField("String", "API_BASE_URL", "\"$apiBaseUrl\"")
        buildConfigField("String", "APP_ACCESS_KEY", "\"$appAccessKey\"")
    }

    signingConfigs {
        create("release") {
            val file = rootProject.file("keystore.properties")
            if (file.exists()) {
                val props = Properties()
                file.inputStream().use { props.load(it) }
                storeFile = rootProject.file(props.getProperty("storeFile"))
                storePassword = props.getProperty("storePassword")
                keyAlias = props.getProperty("keyAlias")
                keyPassword = props.getProperty("keyPassword")
            }
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            isShrinkResources = false
            signingConfig = signingConfigs.getByName("release")
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    kotlinOptions {
        jvmTarget = "17"
    }

    buildFeatures {
        compose = true
        buildConfig = true
    }

    packaging {
        resources.excludes += "/META-INF/{AL2.0,LGPL2.1}"
    }
}

dependencies {
    // Compose 1.10.3 与 TV Material 1.1.0 对齐；TV 组件自带遥控器焦点缩放/边框
    implementation("androidx.compose.ui:ui:1.10.3")
    implementation("androidx.compose.foundation:foundation:1.10.3")
    implementation("androidx.tv:tv-material:1.1.0")

    implementation("androidx.activity:activity-compose:1.10.1")
    implementation("androidx.core:core-ktx:1.15.0")

    implementation("androidx.media3:media3-exoplayer:1.11.1")
    implementation("androidx.media3:media3-exoplayer-hls:1.11.1")
    implementation("androidx.media3:media3-ui-compose:1.11.1")

    implementation("io.coil-kt:coil-compose:2.7.0")
    implementation("com.squareup.okhttp3:okhttp:4.12.0")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.9.0")
}
