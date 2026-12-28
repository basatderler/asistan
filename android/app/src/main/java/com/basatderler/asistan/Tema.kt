package com.basatderler.asistan

import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.sp

// Bilgisayardaki pencerenin renkleri; yüzeyler, güneşte de seçilsin diye biraz daha açık
val Zemin = Color(0xFF101214)
val Yuzey = Color(0xFF1E2327)
val Cizgi = Color(0xFF3A4248)
val Yazi = Color(0xFFF1F4F5)
val Soluk = Color(0xFFAEB8BE)
val Vurgu = Color(0xFF2DD4BF)
val VurguUstu = Color(0xFF042F2E)
val SenRengi = Color(0xFF17443F)
val Kirmizi = Color(0xFFCF2F36)
val HataYazisi = Color(0xFFFFB4A8)
val Yesil = Color(0xFF4ADE80)
val Sari = Color(0xFFFBBF24)

// Material'in harf aralığı uzun Türkçe sözcükleri dağıtıyor
private val YAZILAR = Typography().run {
  copy(
    headlineSmall = headlineSmall.copy(fontWeight = FontWeight.SemiBold, letterSpacing = (-0.2).sp), titleLarge = titleLarge.copy(fontWeight = FontWeight.SemiBold, letterSpacing = 0.sp),
    bodyLarge = bodyLarge.copy(letterSpacing = 0.sp), bodyMedium = bodyMedium.copy(letterSpacing = 0.sp), bodySmall = bodySmall.copy(fontSize = 13.sp, lineHeight = 18.sp, letterSpacing = 0.sp),
    labelLarge = labelLarge.copy(fontSize = 15.sp, fontWeight = FontWeight.SemiBold, letterSpacing = 0.sp),
  )
}

@Composable
fun Tema(icerik: @Composable () -> Unit) = MaterialTheme(
  colorScheme = darkColorScheme(
    primary = Vurgu, onPrimary = VurguUstu, background = Zemin, onBackground = Yazi, surface = Zemin, onSurface = Yazi, surfaceVariant = Yuzey, onSurfaceVariant = Soluk,
    surfaceContainer = Yuzey, surfaceContainerHigh = Yuzey, surfaceContainerHighest = Yuzey, outline = Cizgi, outlineVariant = Cizgi, error = HataYazisi, secondary = Vurgu, onSecondary = VurguUstu,
  ),
  typography = YAZILAR,
  content = { Surface(Modifier.fillMaxSize(), color = Zemin, contentColor = Yazi, content = icerik) },
)
