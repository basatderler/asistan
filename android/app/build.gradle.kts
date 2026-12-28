import java.time.Duration
import java.util.Properties

plugins {
  alias(libs.plugins.android.application)
  alias(libs.plugins.kotlin.compose)
}

// İmza bilgileri depoda tutulmaz. Dosya yoksa release derlemesi imzasız çıkar.
val imza = Properties().apply {
  val dosya = rootProject.file("keystore.properties")
  if (dosya.exists()) dosya.inputStream().use { load(it) }
}

android {
  namespace = "com.basatderler.asistan"
  compileSdk { version = release(36) { minorApiLevel = 1 } }

  defaultConfig {
    applicationId = "com.basatderler.asistan"
    minSdk = 31 // setCommunicationDevice: hoparlörden konuşurken yankıyı telefon engellesin
    targetSdk = 36
    versionCode = 1
    versionName = "1.0.0"
  }
  signingConfigs {
    if (imza.containsKey("storeFile")) {
      create("release") {
        storeFile = rootProject.file(imza.getProperty("storeFile"))
        storePassword = imza.getProperty("storePassword")
        keyAlias = imza.getProperty("keyAlias")
        keyPassword = imza.getProperty("keyPassword")
      }
    }
  }
  buildTypes {
    debug {
      applicationIdSuffix = ".debug"
      buildConfigField("boolean", "DENEME", "true")
    }
    release {
      // Öykünücüde küçültülmüş sürümü denemek için: gradlew assembleRelease -Pdeneme
      buildConfigField("boolean", "DENEME", project.hasProperty("deneme").toString())
      isMinifyEnabled = true
      isShrinkResources = true
      proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
      signingConfig = signingConfigs.findByName("release")
    }
  }
  compileOptions {
    sourceCompatibility = JavaVersion.VERSION_17
    targetCompatibility = JavaVersion.VERSION_17
  }
  buildFeatures {
    compose = true
    buildConfig = true
  }
  testOptions {
    unitTests {
      isIncludeAndroidResources = true
      // Türkçe locale'de "Windows".lowercase() "wındows" olur ve Robolectric yerel kütüphaneyi bulamaz.
      all {
        it.jvmArgs("-Duser.language=en", "-Duser.country=US")
        it.timeout.set(Duration.ofMinutes(4))
        it.maxParallelForks = 2
      }
    }
  }
  dependenciesInfo { includeInApk = false }
}

dependencies {
  implementation(platform(libs.compose.bom))
  implementation(libs.compose.ui)
  implementation(libs.compose.material3)
  implementation(libs.compose.icons)
  implementation(libs.activity.compose)
  implementation(libs.core.ktx)
  implementation(libs.lifecycle.compose)
  implementation(libs.coroutines.android)
  implementation(libs.okhttp)

  testImplementation(platform(libs.compose.bom))
  testImplementation(libs.compose.test)
  testImplementation(libs.coroutines.test)
  testImplementation(libs.junit)
  testImplementation(libs.mockwebserver)
  testImplementation(libs.robolectric)
  testImplementation(libs.test.core)
  testImplementation(libs.test.junit)
  debugImplementation(libs.compose.test.manifest)
}
