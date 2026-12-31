package com.pixeldex.launcher

import android.content.Context
import android.graphics.Color
import android.graphics.drawable.Drawable
import android.graphics.drawable.GradientDrawable
import android.graphics.drawable.LayerDrawable
import androidx.core.content.ContextCompat

/**
 * Semantic design tokens and drawable builders for interchangeable
 * **Material You (M3 dynamic wallpaper color)** and **Apple Liquid Glass**
 * on Android 13-16 (API 33+).
 */
data class DexPalette(
    val isGlass: Boolean,
    val isDark: Boolean,
    val bgStart: Int,
    val bgMid: Int,
    val bgEnd: Int,
    val taskbarBg: Int,
    val panelBg: Int,
    val inputBg: Int,
    val pillIdleBg: Int,
    val pillActiveBg: Int,
    val pillActiveText: Int,
    val textPrimary: Int,
    val textSecondary: Int,
    val accent: Int,
    val hairline: Int,
    val rimTop: Int,
    val rimBottom: Int,
    val sheenTop: Int,
    val iconTint: Int
)

object DexThemeStyler {

    private fun sysColor(ctx: Context, resId: Int, fallback: Int): Int {
        return try {
            ContextCompat.getColor(ctx, resId)
        } catch (_: Throwable) {
            fallback
        }
    }

    private fun withAlpha(color: Int, alpha: Int): Int =
        Color.argb(alpha.coerceIn(0, 255), Color.red(color), Color.green(color), Color.blue(color))

    fun palette(ctx: Context, theme: String, dark: Boolean): DexPalette {
        val isGlass = theme == PrefsStore.THEME_LIQUID_GLASS
        if (isGlass) {
            return if (dark) {
                DexPalette(
                    isGlass = true,
                    isDark = true,
                    bgStart = 0xFF0A1020.toInt(),
                    bgMid = 0xFF131B32.toInt(),
                    bgEnd = 0xFF0D111C.toInt(),
                    taskbarBg = 0xB8222630.toInt(),
                    panelBg = 0xCC1E212B.toInt(),
                    inputBg = 0xE6282C38.toInt(),
                    pillIdleBg = 0x38FFFFFF.toInt(),
                    pillActiveBg = 0xFF4DA3FF.toInt(),
                    pillActiveText = 0xFF06213F.toInt(),
                    textPrimary = 0xFFF5F5F7.toInt(),
                    textSecondary = 0xFFA2A5B1.toInt(),
                    accent = 0xFF4DA3FF.toInt(),
                    hairline = 0x26FFFFFF.toInt(),
                    rimTop = 0x70FFFFFF.toInt(),
                    rimBottom = 0x28FFFFFF.toInt(),
                    sheenTop = 0x2EFFFFFF.toInt(),
                    iconTint = 0xFFF5F5F7.toInt()
                )
            } else {
                DexPalette(
                    isGlass = true,
                    isDark = false,
                    bgStart = 0xFFD9E6FA.toInt(),
                    bgMid = 0xFFE8E4F8.toInt(),
                    bgEnd = 0xFFE4EEF6.toInt(),
                    taskbarBg = 0xC4F9FAFE.toInt(),
                    panelBg = 0xDCF8F9FD.toInt(),
                    inputBg = 0xF0FFFFFF.toInt(),
                    pillIdleBg = 0x201D1D1F.toInt(),
                    pillActiveBg = 0xFF007AFF.toInt(),
                    pillActiveText = 0xFFFFFFFF.toInt(),
                    textPrimary = 0xFF1D1D1F.toInt(),
                    textSecondary = 0xFF5D5F66.toInt(),
                    accent = 0xFF007AFF.toInt(),
                    hairline = 0x241D1D1F.toInt(),
                    rimTop = 0xE6FFFFFF.toInt(),
                    rimBottom = 0x70FFFFFF.toInt(),
                    sheenTop = 0x55FFFFFF.toInt(),
                    iconTint = 0xFF1D1D1F.toInt()
                )
            }
        }

        // Material You (M3) — pulls Pixel 6 live wallpaper dynamic color roles on API 33+
        return if (dark) {
            val primary = sysColor(ctx, android.R.color.system_accent1_200, 0xFFA8C7FA.toInt())
            val primaryContainer = sysColor(ctx, android.R.color.system_accent1_700, 0xFF0842A0.toInt())
            val onPrimaryContainer = sysColor(ctx, android.R.color.system_accent1_100, 0xFFD3E3FD.toInt())
            val neutral900 = sysColor(ctx, android.R.color.system_neutral1_900, 0xFF111318.toInt())
            val neutral800 = sysColor(ctx, android.R.color.system_neutral1_800, 0xFF1E222B.toInt())
            val neutral700 = sysColor(ctx, android.R.color.system_neutral1_700, 0xFF2D3340.toInt())
            val neutral100 = sysColor(ctx, android.R.color.system_neutral1_100, 0xFFE3E6EE.toInt())
            val neutral200 = sysColor(ctx, android.R.color.system_neutral2_200, 0xFFA8B0C2.toInt())

            DexPalette(
                isGlass = false,
                isDark = true,
                bgStart = neutral900,
                bgMid = withAlpha(neutral800, 255),
                bgEnd = neutral900,
                taskbarBg = withAlpha(neutral800, 245),
                panelBg = withAlpha(neutral800, 250),
                inputBg = neutral700,
                pillIdleBg = neutral700,
                pillActiveBg = primaryContainer,
                pillActiveText = onPrimaryContainer,
                textPrimary = neutral100,
                textSecondary = neutral200,
                accent = primary,
                hairline = withAlpha(neutral200, 44),
                rimTop = withAlpha(neutral200, 48),
                rimBottom = withAlpha(neutral200, 28),
                sheenTop = 0x00000000,
                iconTint = neutral100
            )
        } else {
            val primary = sysColor(ctx, android.R.color.system_accent1_600, 0xFF1B5EBF.toInt())
            val primaryContainer = sysColor(ctx, android.R.color.system_accent1_100, 0xFFD6E4FF.toInt())
            val onPrimaryContainer = sysColor(ctx, android.R.color.system_accent1_900, 0xFF001B40.toInt())
            val neutral50 = sysColor(ctx, android.R.color.system_neutral1_50, 0xFFF4F7FD.toInt())
            val neutral100 = sysColor(ctx, android.R.color.system_neutral1_100, 0xFFE8EEF9.toInt())
            val neutral200 = sysColor(ctx, android.R.color.system_neutral1_200, 0xFFDCE3F1.toInt())
            val neutral900 = sysColor(ctx, android.R.color.system_neutral1_900, 0xFF191C22.toInt())
            val neutral600 = sysColor(ctx, android.R.color.system_neutral2_600, 0xFF444B5A.toInt())

            DexPalette(
                isGlass = false,
                isDark = false,
                bgStart = neutral50,
                bgMid = neutral100,
                bgEnd = neutral200,
                taskbarBg = withAlpha(neutral50, 248),
                panelBg = withAlpha(neutral50, 252),
                inputBg = neutral100,
                pillIdleBg = neutral200,
                pillActiveBg = primaryContainer,
                pillActiveText = onPrimaryContainer,
                textPrimary = neutral900,
                textSecondary = neutral600,
                accent = primary,
                hairline = withAlpha(neutral900, 30),
                rimTop = withAlpha(neutral900, 26),
                rimBottom = withAlpha(neutral900, 20),
                sheenTop = 0x00000000,
                iconTint = neutral900
            )
        }
    }

    fun desktopBackground(p: DexPalette): Drawable {
        return GradientDrawable(
            GradientDrawable.Orientation.TL_BR,
            intArrayOf(p.bgStart, p.bgMid, p.bgEnd)
        )
    }

    fun chromeSurface(p: DexPalette, radiusPx: Float, isTaskbar: Boolean, strokePx: Int): Drawable {
        val fill = if (isTaskbar) p.taskbarBg else p.panelBg
        val base = GradientDrawable().apply {
            shape = GradientDrawable.RECTANGLE
            cornerRadius = radiusPx
            setColor(fill)
            setStroke(strokePx, p.rimTop)
        }
        if (!p.isGlass) return base

        // Liquid Glass specular top sheen layer over translucent tinted fill
        val sheen = GradientDrawable(
            GradientDrawable.Orientation.TOP_BOTTOM,
            intArrayOf(p.sheenTop, Color.TRANSPARENT)
        ).apply {
            shape = GradientDrawable.RECTANGLE
            cornerRadius = radiusPx
        }
        return LayerDrawable(arrayOf(base, sheen))
    }

    fun pillDrawable(fill: Int, radiusPx: Float, strokeColor: Int = Color.TRANSPARENT, strokePx: Int = 0): Drawable {
        return GradientDrawable().apply {
            shape = GradientDrawable.RECTANGLE
            cornerRadius = radiusPx
            setColor(fill)
            if (strokePx > 0 && strokeColor != Color.TRANSPARENT) {
                setStroke(strokePx, strokeColor)
            }
        }
    }
}
