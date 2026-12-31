package com.pixeldex.launcher

import android.content.ContentUris
import android.content.ContentValues
import android.content.Context
import android.database.Cursor
import android.net.Uri
import android.os.Environment
import android.provider.MediaStore
import android.provider.OpenableColumns
import java.io.IOException

/**
 * Copies arbitrary content Uris (share sheet / SAF picker) into the public
 * `Download/ToPC/` folder through MediaStore.Downloads - works on Android 16
 * without MANAGE_EXTERNAL_STORAGE or any storage permission.
 */
object ToPcExporter {

    data class ExportResult(val successCount: Int, val lastFilename: String)

    private val RELATIVE_DIR = Environment.DIRECTORY_DOWNLOADS + "/ToPC"

    /** Exports every Uri; returns ExportResult(successCount, lastFilename). */
    fun exportUris(context: Context, uris: List<Uri>): ExportResult {
        var success = 0
        var last = ""
        for (uri in uris) {
            val name = resolveDisplayName(context, uri) ?: continue
            if (copyToDownloads(context, uri, name)) {
                success++
                last = name
            }
        }
        return ExportResult(success, last)
    }

    /** Toast text shared by the share-sheet activity and the desktop tray button. */
    fun message(count: Int, lastFilename: String): String = when {
        count <= 0 -> "Sent to PC: nothing (0 files)"
        count == 1 -> "Sent to PC: $lastFilename"
        else -> "Sent to PC: $count files (last: $lastFilename)"
    }

    // ------------------------------------------------------------- file naming

    fun resolveDisplayName(context: Context, uri: Uri): String? {
        var name: String? = null
        try {
            context.contentResolver.query(
                uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null
            )?.use { cursor: Cursor ->
                if (cursor.moveToFirst()) {
                    val idx = cursor.getColumnIndex(OpenableColumns.DISPLAY_NAME)
                    if (idx >= 0 && !cursor.isNull(idx)) name = cursor.getString(idx)
                }
            }
        } catch (t: Throwable) {
            // Fall back to the Uri path below.
        }

        if (name.isNullOrBlank()) {
            name = uri.lastPathSegment
        }
        if (name.isNullOrBlank()) {
            name = "file_${System.currentTimeMillis()}"
        }
        // Keep the name filesystem friendly and non-empty.
        val cleaned = name!!.replace('/', '_').trim()
        return if (cleaned.isEmpty()) "file_${System.currentTimeMillis()}" else cleaned
    }

    // ------------------------------------------------------------- MediaStore

    private fun copyToDownloads(context: Context, source: Uri, displayName: String): Boolean {
        val resolver = context.contentResolver
        val mimeType = try {
            resolver.getType(source) ?: "application/octet-stream"
        } catch (t: Throwable) {
            "application/octet-stream"
        }

        // MediaStore auto-uniquifies duplicate names by appending "1", "2", ...
        // but some OEM builds return null instead - retry with a suffix then.
        val candidates = listOf(displayName) +
            (1..5).map { i ->
                val dot = displayName.lastIndexOf('.')
                if (dot > 0) {
                    "${displayName.substring(0, dot)} ($i)${displayName.substring(dot)}"
                } else {
                    "$displayName ($i)"
                }
            }

        for (name in candidates) {
            val values = ContentValues().apply {
                put(MediaStore.MediaColumns.DISPLAY_NAME, name)
                put(MediaStore.MediaColumns.MIME_TYPE, mimeType)
                put(MediaStore.MediaColumns.RELATIVE_PATH, RELATIVE_DIR)
                put(MediaStore.MediaColumns.IS_PENDING, 1)
            }

            var out: Uri? = null
            try {
                out = resolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values)
                if (out == null) continue

                resolver.openOutputStream(out)?.use { output ->
                    resolver.openInputStream(source)?.use { input ->
                        input.copyTo(output)
                    } ?: throw IOException("Cannot open source: $source")
                } ?: throw IOException("Cannot open destination: $out")

                val done = ContentValues().apply {
                    put(MediaStore.MediaColumns.IS_PENDING, 0)
                }
                resolver.update(out, done, null, null)
                return true
            } catch (t: Throwable) {
                if (out != null) {
                    try {
                        resolver.delete(out, null, null)
                    } catch (ignored: Throwable) {
                    }
                }
                // Duplicate name conflict - try the next candidate.
            }
        }
        return false
    }
}
