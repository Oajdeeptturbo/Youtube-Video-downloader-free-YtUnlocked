package com.singedbeet.ytunlocked

import android.content.ContentValues
import android.content.Context
import android.media.MediaScannerConnection
import android.net.Uri
import android.os.Build
import android.os.Environment
import android.provider.MediaStore
import androidx.core.content.FileProvider
import java.io.File

data class ExportedMedia(
    val uri: Uri,
    val displayPath: String,
    val mimeType: String,
    val sizeBytes: Long,
)

object MediaExporter {

    fun exportToPublicLibrary(context: Context, sourceFile: File, isAudioOnly: Boolean): ExportedMedia {
        val sizeBytes = sourceFile.length()
        val mime = when (sourceFile.extension.lowercase()) {
            "mp3" -> "audio/mpeg"
            "m4a" -> "audio/mp4"
            "webm" -> if (isAudioOnly) "audio/webm" else "video/webm"
            "mkv" -> "video/x-matroska"
            else -> if (isAudioOnly) "audio/mpeg" else "video/mp4"
        }

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            val collection = if (isAudioOnly) {
                MediaStore.Audio.Media.getContentUri(MediaStore.VOLUME_EXTERNAL_PRIMARY)
            } else {
                MediaStore.Video.Media.getContentUri(MediaStore.VOLUME_EXTERNAL_PRIMARY)
            }
            val relDir = if (isAudioOnly) {
                "${Environment.DIRECTORY_MUSIC}/YT Unlocked"
            } else {
                "${Environment.DIRECTORY_MOVIES}/YT Unlocked"
            }

            val values = ContentValues().apply {
                put(MediaStore.MediaColumns.DISPLAY_NAME, sourceFile.name)
                put(MediaStore.MediaColumns.MIME_TYPE, mime)
                put(MediaStore.MediaColumns.RELATIVE_PATH, relDir)
                put(MediaStore.MediaColumns.IS_PENDING, 1)
            }

            val resolver = context.contentResolver
            val uri = resolver.insert(collection, values)
                ?: throw IllegalStateException("Failed to create MediaStore entry.")

            try {
                resolver.openOutputStream(uri)?.use { out ->
                    sourceFile.inputStream().use { input -> input.copyTo(out) }
                } ?: throw IllegalStateException("Unable to open MediaStore output stream.")

                val doneValues = ContentValues().apply { put(MediaStore.MediaColumns.IS_PENDING, 0) }
                resolver.update(uri, doneValues, null, null)
                sourceFile.delete()
                return ExportedMedia(
                    uri = uri,
                    displayPath = "$relDir/${sourceFile.name}",
                    mimeType = mime,
                    sizeBytes = sizeBytes,
                )
            } catch (t: Throwable) {
                resolver.delete(uri, null, null)
                throw t
            }
        }

        @Suppress("DEPRECATION")
        val baseDir = Environment.getExternalStoragePublicDirectory(
            if (isAudioOnly) Environment.DIRECTORY_MUSIC else Environment.DIRECTORY_MOVIES
        )
        val targetDir = File(baseDir, "YT Unlocked").apply { mkdirs() }
        val targetFile = File(targetDir, sourceFile.name)
        sourceFile.copyTo(targetFile, overwrite = true)
        sourceFile.delete()
        MediaScannerConnection.scanFile(context, arrayOf(targetFile.absolutePath), arrayOf(mime), null)

        val uri = FileProvider.getUriForFile(context, "${context.packageName}.fileprovider", targetFile)
        return ExportedMedia(
            uri = uri,
            displayPath = targetFile.absolutePath,
            mimeType = mime,
            sizeBytes = sizeBytes,
        )
    }
}
