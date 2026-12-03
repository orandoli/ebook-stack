package com.ebookstack.books.data

import android.content.Context
import androidx.datastore.preferences.core.booleanPreferencesKey
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.stringPreferencesKey
import androidx.datastore.preferences.preferencesDataStore
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json
import java.security.MessageDigest

private val Context.dataStore by preferencesDataStore(name = "cloud_books_prefs")

class SessionStore(context: Context) {
    private val appContext = context.applicationContext
    private val json = Json { ignoreUnknownKeys = true; encodeDefaults = true }

    companion object {
        const val DEFAULT_SERVER_URL = "http://127.0.0.1:8097"
        private val KEY_SERVER_URL = stringPreferencesKey("server_url")
        private val KEY_DARK_THEME = booleanPreferencesKey("dark_theme")
        private val KEY_READER_PREFS = stringPreferencesKey("reader_prefs_v1")
    }

    fun normalizeServerUrl(raw: String): String {
        var s = raw.trim().trimEnd('/')
        if (s.isEmpty()) return DEFAULT_SERVER_URL
        if (!s.startsWith("http://", ignoreCase = true) && !s.startsWith("https://", ignoreCase = true)) {
            s = "http://$s"
        }
        return s.trimEnd('/')
    }

    suspend fun getServerUrl(): String {
        val prefs = appContext.dataStore.data.first()
        return normalizeServerUrl(prefs[KEY_SERVER_URL] ?: DEFAULT_SERVER_URL)
    }

    fun getServerUrlBlocking(): String = runBlocking { getServerUrl() }

    suspend fun setServerUrl(url: String): String {
        val clean = normalizeServerUrl(url)
        appContext.dataStore.edit { it[KEY_SERVER_URL] = clean }
        return clean
    }

    suspend fun getDarkTheme(): Boolean {
        val prefs = appContext.dataStore.data.first()
        return prefs[KEY_DARK_THEME] ?: true
    }

    suspend fun setDarkTheme(dark: Boolean) {
        appContext.dataStore.edit { it[KEY_DARK_THEME] = dark }
    }

    suspend fun getReaderPrefs(): ReaderPrefs {
        val raw = appContext.dataStore.data.first()[KEY_READER_PREFS] ?: return ReaderPrefs()
        return runCatching { json.decodeFromString<ReaderPrefs>(raw) }.getOrDefault(ReaderPrefs())
    }

    suspend fun setReaderPrefs(prefs: ReaderPrefs) {
        val encoded = json.encodeToString(prefs)
        appContext.dataStore.edit { it[KEY_READER_PREFS] = encoded }
    }

    fun getSessionCookieBlocking(serverUrl: String): String = runBlocking {
        val key = stringPreferencesKey("cookie_" + serverHash(serverUrl))
        appContext.dataStore.data.first()[key].orEmpty()
    }

    suspend fun setSessionCookie(serverUrl: String, cookieValue: String) {
        val key = stringPreferencesKey("cookie_" + serverHash(serverUrl))
        appContext.dataStore.edit {
            if (cookieValue.isBlank()) it.remove(key) else it[key] = cookieValue
        }
    }

    suspend fun getSearchHistory(serverUrl: String, userId: String): List<String> {
        val uidHash = serverHash(userId.ifBlank { "guest" })
        val key = stringPreferencesKey("sh_${serverHash(serverUrl)}_$uidHash")
        val raw = appContext.dataStore.data.first()[key] ?: return emptyList()
        return runCatching { json.decodeFromString<List<String>>(raw) }.getOrDefault(emptyList())
    }

    suspend fun setSearchHistory(serverUrl: String, userId: String, history: List<String>) {
        val uidHash = serverHash(userId.ifBlank { "guest" })
        val key = stringPreferencesKey("sh_${serverHash(serverUrl)}_$uidHash")
        val clean = history.map { it.trim() }.filter { it.isNotEmpty() }.distinctBy { it.lowercase() }.take(12)
        appContext.dataStore.edit { it[key] = json.encodeToString(clean) }
    }

    suspend fun getReadingGoal(serverUrl: String, userId: String): ReadingGoalData {
        if (userId.isBlank()) return ReadingGoalData()
        val key = stringPreferencesKey("rg_${serverHash(serverUrl)}_${serverHash(userId)}")
        val raw = appContext.dataStore.data.first()[key] ?: return ReadingGoalData()
        return runCatching { json.decodeFromString<ReadingGoalData>(raw) }.getOrDefault(ReadingGoalData())
    }

    suspend fun setReadingGoal(serverUrl: String, userId: String, goal: ReadingGoalData) {
        if (userId.isBlank()) return
        val key = stringPreferencesKey("rg_${serverHash(serverUrl)}_${serverHash(userId)}")
        appContext.dataStore.edit { it[key] = json.encodeToString(goal) }
    }

    private fun serverHash(serverUrl: String): String {
        val norm = normalizeServerUrl(serverUrl)
        return MessageDigest.getInstance("SHA-256")
            .digest(norm.toByteArray(Charsets.UTF_8))
            .joinToString("") { "%02x".format(it) }
            .take(12)
    }
}
