package com.singedbeet.ytunlocked

import android.content.ContentValues
import android.content.Context
import android.database.sqlite.SQLiteDatabase
import android.database.sqlite.SQLiteOpenHelper

class ToDownloadStore(context: Context) :
    SQLiteOpenHelper(context.applicationContext, DB_NAME, null, DB_VERSION) {

    override fun onCreate(db: SQLiteDatabase) {
        db.execSQL(
            """
            CREATE TABLE IF NOT EXISTS $TABLE_ITEMS (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                video_id TEXT NOT NULL UNIQUE,
                title TEXT NOT NULL,
                url TEXT NOT NULL,
                channel TEXT NOT NULL,
                duration_seconds INTEGER,
                duration_text TEXT NOT NULL,
                thumbnail_url TEXT NOT NULL,
                status TEXT NOT NULL,
                added_at_ms INTEGER NOT NULL
            )
            """.trimIndent()
        )
        createDownloadedTable(db)
    }

    override fun onUpgrade(db: SQLiteDatabase, oldVersion: Int, newVersion: Int) {
        if (oldVersion < 2) {
            createDownloadedTable(db)
        }
    }

    private fun createDownloadedTable(db: SQLiteDatabase) {
        db.execSQL(
            """
            CREATE TABLE IF NOT EXISTS $TABLE_DOWNLOADED (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                video_id TEXT NOT NULL,
                title TEXT NOT NULL,
                channel TEXT NOT NULL,
                duration_text TEXT NOT NULL,
                thumbnail_url TEXT NOT NULL,
                content_uri TEXT NOT NULL,
                display_path TEXT NOT NULL,
                mime_type TEXT NOT NULL,
                is_audio_only INTEGER NOT NULL,
                size_bytes INTEGER NOT NULL,
                downloaded_at_ms INTEGER NOT NULL
            )
            """.trimIndent()
        )
    }

    fun getAll(): List<CollectionEntry> {
        val list = mutableListOf<CollectionEntry>()
        readableDatabase.rawQuery(
            "SELECT id, video_id, title, url, channel, duration_seconds, duration_text, thumbnail_url, status, added_at_ms " +
                "FROM $TABLE_ITEMS ORDER BY added_at_ms DESC",
            null
        ).use { c ->
            while (c.moveToNext()) {
                val durVal = if (c.isNull(5)) null else c.getLong(5)
                val statusStr = c.getString(8)
                val status = runCatching { SavedStatus.valueOf(statusStr) }.getOrDefault(SavedStatus.SAVED)
                list.add(
                    CollectionEntry(
                        id = c.getLong(0),
                        videoId = c.getString(1),
                        title = c.getString(2),
                        url = c.getString(3),
                        channel = c.getString(4),
                        durationSeconds = durVal,
                        durationText = c.getString(6),
                        thumbnailUrl = c.getString(7),
                        status = status,
                        addedAtMs = c.getLong(9),
                    )
                )
            }
        }
        return list
    }

    fun upsert(item: VideoItem, status: SavedStatus = SavedStatus.SAVED) {
        val vid = item.videoId.ifBlank { extractYoutubeId(item.url) }
        val values = ContentValues().apply {
            put("video_id", vid)
            put("title", item.title)
            put("url", item.url)
            put("channel", item.channel)
            if (item.durationSeconds != null) put("duration_seconds", item.durationSeconds) else putNull("duration_seconds")
            put("duration_text", item.durationText)
            put("thumbnail_url", item.thumbnailUrl)
            put("status", status.name)
            put("added_at_ms", System.currentTimeMillis())
        }
        writableDatabase.insertWithOnConflict(TABLE_ITEMS, null, values, SQLiteDatabase.CONFLICT_REPLACE)
    }

    fun updateStatus(videoId: String, status: SavedStatus) {
        val values = ContentValues().apply { put("status", status.name) }
        writableDatabase.update(TABLE_ITEMS, values, "video_id = ?", arrayOf(videoId))
    }

    fun deleteById(id: Long) {
        writableDatabase.delete(TABLE_ITEMS, "id = ?", arrayOf(id.toString()))
    }

    fun clearDownloaded() {
        writableDatabase.delete(TABLE_ITEMS, "status = ?", arrayOf(SavedStatus.DOWNLOADED.name))
    }

    fun addDownloaded(
        videoId: String,
        title: String,
        channel: String,
        durationText: String,
        thumbnailUrl: String,
        contentUri: String,
        displayPath: String,
        mimeType: String,
        isAudioOnly: Boolean,
        sizeBytes: Long,
    ) {
        val values = ContentValues().apply {
            put("video_id", videoId)
            put("title", title)
            put("channel", channel)
            put("duration_text", durationText)
            put("thumbnail_url", thumbnailUrl)
            put("content_uri", contentUri)
            put("display_path", displayPath)
            put("mime_type", mimeType)
            put("is_audio_only", if (isAudioOnly) 1 else 0)
            put("size_bytes", sizeBytes)
            put("downloaded_at_ms", System.currentTimeMillis())
        }
        writableDatabase.insert(TABLE_DOWNLOADED, null, values)
    }

    fun getAllDownloaded(): List<DownloadedEntry> {
        val list = mutableListOf<DownloadedEntry>()
        readableDatabase.rawQuery(
            "SELECT id, video_id, title, channel, duration_text, thumbnail_url, content_uri, display_path, mime_type, is_audio_only, size_bytes, downloaded_at_ms " +
                "FROM $TABLE_DOWNLOADED ORDER BY downloaded_at_ms DESC",
            null
        ).use { c ->
            while (c.moveToNext()) {
                list.add(
                    DownloadedEntry(
                        id = c.getLong(0),
                        videoId = c.getString(1),
                        title = c.getString(2),
                        channel = c.getString(3),
                        durationText = c.getString(4),
                        thumbnailUrl = c.getString(5),
                        contentUri = c.getString(6),
                        displayPath = c.getString(7),
                        mimeType = c.getString(8),
                        isAudioOnly = c.getInt(9) == 1,
                        sizeBytes = c.getLong(10),
                        downloadedAtMs = c.getLong(11),
                    )
                )
            }
        }
        return list
    }

    fun deleteDownloadedById(id: Long) {
        writableDatabase.delete(TABLE_DOWNLOADED, "id = ?", arrayOf(id.toString()))
    }

    companion object {
        private const val DB_NAME = "yt_unlocked_collection.db"
        private const val DB_VERSION = 2
        private const val TABLE_ITEMS = "to_download_items"
        private const val TABLE_DOWNLOADED = "downloaded_items"
    }
}
