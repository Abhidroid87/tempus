import java.util.Properties

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
    id("org.jetbrains.kotlin.plugin.serialization")
    id("com.google.devtools.ksp")
}

// The relay URL + anon (publishable) key are baked into the APK so the phone only asks for your login.
// Source: local.properties (tempus.supabaseUrl / tempus.supabaseAnonKey), else Tempus's own ../.env
// (written by `tempus supabase setup`). Only these two PUBLIC values are read; the anon key is meant to
// ship in apps (RLS protects the data). The service key is never read here.
val local = Properties().apply {
    val f = rootProject.file("local.properties")
    if (f.exists()) f.inputStream().use { load(it) }
}
val tempusEnv: Map<String, String> = rootProject.file("../.env").takeIf { it.exists() }?.readLines().orEmpty()
    .mapNotNull { line ->
        val m = Regex("""^\s*(?:export\s+)?(SUPABASE_URL|SUPABASE_ANON_KEY)\s*=\s*(.*?)\s*$""").find(line) ?: return@mapNotNull null
        m.groupValues[1] to m.groupValues[2].removeSurrounding("'").removeSurrounding("\"")
    }.toMap()
fun localProp(key: String, envKey: String) =
    (local.getProperty(key)?.takeIf { it.isNotBlank() } ?: tempusEnv[envKey] ?: "").replace("\"", "")

android {
    namespace = "app.tempus"
    compileSdk = 36
    defaultConfig {
        applicationId = "app.tempus"
        minSdk = 26
        targetSdk = 36
        versionCode = 1
        versionName = "0.1.0"
        buildConfigField("String", "SUPABASE_URL", "\"${localProp("tempus.supabaseUrl", "SUPABASE_URL")}\"")
        buildConfigField("String", "SUPABASE_ANON_KEY", "\"${localProp("tempus.supabaseAnonKey", "SUPABASE_ANON_KEY")}\"")
    }
    buildTypes {
        release {
            isMinifyEnabled = false
            // Personal sideload build: signed with the debug key unless you configure your own.
            signingConfig = signingConfigs.getByName("debug")
        }
    }
    buildFeatures { compose = true; buildConfig = true }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
    packaging { resources.excludes += "/META-INF/{AL2.0,LGPL2.1}" }
}

dependencies {
    val composeBom = platform("androidx.compose:compose-bom:2024.12.01")
    implementation(composeBom)
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.activity:activity-compose:1.9.3")
    implementation("androidx.lifecycle:lifecycle-runtime-compose:2.8.7")
    implementation("androidx.lifecycle:lifecycle-viewmodel-compose:2.8.7")
    implementation("androidx.core:core-ktx:1.15.0")
    implementation("androidx.room:room-runtime:2.6.1")
    implementation("androidx.room:room-ktx:2.6.1")
    ksp("androidx.room:room-compiler:2.6.1")
    implementation("androidx.work:work-runtime-ktx:2.10.0")
    implementation("androidx.glance:glance-appwidget:1.1.1")
    implementation("androidx.media:media:1.7.0") // the running block as a "now playing" card at the top of the shade
    implementation("com.squareup.okhttp3:okhttp:4.12.0")
    implementation("org.jetbrains.kotlinx:kotlinx-serialization-json:1.7.3")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.9.0")
    testImplementation("junit:junit:4.13.2")
}
