package com.singedbeet.ytunlocked

import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

object TerminalLogger {

    private const val MAX_LINES = 400
    private val timeFormat = SimpleDateFormat("HH:mm:ss", Locale.US)

    private val lock = Any()
    private val buffer = ArrayDeque<String>(MAX_LINES)

    private val _lines = MutableStateFlow<List<String>>(emptyList())
    val lines: StateFlow<List<String>> = _lines

    fun log(tag: String, rawMessage: String?) {
        val text = rawMessage ?: return
        val splitLines = text.replace("\r", "\n").split('\n')
        val timestamp = synchronized(timeFormat) { timeFormat.format(Date()) }
        var changed = false

        synchronized(lock) {
            for (part in splitLines) {
                val trimmed = part.trimEnd()
                if (trimmed.isBlank()) continue
                if (buffer.size >= MAX_LINES) {
                    buffer.removeFirst()
                }
                buffer.addLast("[$timestamp] [$tag] $trimmed")
                changed = true
            }
            if (changed) {
                _lines.value = buffer.toList()
            }
        }
    }

    fun clear() {
        synchronized(lock) {
            buffer.clear()
            _lines.value = emptyList()
        }
    }
}
