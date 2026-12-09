package com.ebookstack.books.data

import android.content.Context
import android.net.Uri
import coil.ImageLoader
import coil.disk.DiskCache
import coil.memory.MemoryCache
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.withContext
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import okhttp3.Cookie
import okhttp3.CookieJar
import okhttp3.HttpUrl
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.MediaType
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody
import okhttp3.RequestBody.Companion.toRequestBody
import okio.BufferedSink
import okio.source
import java.io.File
import java.io.IOException
import java.net.URLEncoder
import java.security.MessageDigest
import java.util.concurrent.TimeUnit

sealed class ApiResult<out T> {
    data class Success<T>(val data: T) : ApiResult<T>()
    data object Unauthorized : ApiResult<Nothing>()
    data class Error(val message: String, val code: Int = 0) : ApiResult<Nothing>()
}

class ZwebApiClient(
    private val context: Context,
    private val sessionStore: SessionStore,
) {
    private val json = Json {
        ignoreUnknownKeys = true
        encodeDefaults = true
        isLenient = true
    }
    private val jsonMediaType = "application/json; charset=utf-8".toMediaType()
    private val octetMediaType = "application/octet-stream".toMediaType()

    private val cookieLock = Any()

    @Volatile
    private var activeServerUrl: String = SessionStore.DEFAULT_SERVER_URL

    @Volatile
    private var activeCookieValue: String = ""

    suspend fun restoreFromStore(): String = withContext(Dispatchers.IO) {
        val srv = sessionStore.getServerUrl()
        val cookie = sessionStore.getSessionCookie(srv)
        synchronized(cookieLock) {
            activeServerUrl = srv
            activeCookieValue = cookie
        }
        srv
    }

    private fun matchesActiveOrigin(url: HttpUrl, targetServerUrl: String): Boolean {
        val expected = targetServerUrl.toHttpUrlOrNull() ?: return false
        return url.scheme.equals(expected.scheme, ignoreCase = true) &&
            url.host.equals(expected.host, ignoreCase = true) &&
            url.port == expected.port
    }

    private val cookieJar = object : CookieJar {
        override fun saveFromResponse(url: HttpUrl, cookies: List<Cookie>) {
            val session = cookies.firstOrNull { it.name == "zweb_session" } ?: return
            val value = if (session.expiresAt <= System.currentTimeMillis() || session.value.isBlank()) "" else session.value
            val matchedServer = synchronized(cookieLock) {
                if (!matchesActiveOrigin(url, activeServerUrl)) return
                activeCookieValue = value
                activeServerUrl
            }
            kotlinx.coroutines.runBlocking {
                sessionStore.setSessionCookie(matchedServer, value)
            }
        }

        override fun loadForRequest(url: HttpUrl): List<Cookie> {
            val v = synchronized(cookieLock) {
                if (!matchesActiveOrigin(url, activeServerUrl)) return emptyList()
                activeCookieValue
            }
            if (v.isBlank()) return emptyList()
            return listOf(
                Cookie.Builder()
                    .name("zweb_session")
                    .value(v)
                    .domain(url.host)
                    .path("/")
                    .build(),
            )
        }
    }

    val okHttpClient: OkHttpClient = OkHttpClient.Builder()
        .cookieJar(cookieJar)
        .connectTimeout(12, TimeUnit.SECONDS)
        .readTimeout(45, TimeUnit.SECONDS)
        .writeTimeout(60, TimeUnit.SECONDS)
        .build()

    val imageLoader: ImageLoader = ImageLoader.Builder(context.applicationContext)
        .okHttpClient(okHttpClient)
        .memoryCache { MemoryCache.Builder(context.applicationContext).maxSizePercent(0.18).build() }
        .diskCache { DiskCache.Builder().directory(File(context.cacheDir, "coil_covers")).maxSizeBytes(48L * 1024 * 1024).build() }
        .crossfade(true)
        .build()

    fun currentServerUrl(): String = activeServerUrl

    fun resolveAssetUrl(raw: String): String {
        val clean = raw.trim()
        if (clean.isBlank()) return ""
        if (clean.startsWith("file:///android_asset/")) return clean
        if (clean.startsWith("http://") || clean.startsWith("https://")) return clean
        val path = if (clean.startsWith("/")) clean else "/$clean"
        return "$activeServerUrl$path"
    }

    suspend fun switchServer(newUrl: String): String {
        val clean = sessionStore.setServerUrl(newUrl)
        val loadedCookie = withContext(Dispatchers.IO) { sessionStore.getSessionCookie(clean) }
        synchronized(cookieLock) {
            activeServerUrl = clean
            activeCookieValue = loadedCookie
        }
        clearCachesOnly()
        return clean
    }

    suspend fun clearSessionAndCaches() {
        val srv = synchronized(cookieLock) {
            activeCookieValue = ""
            activeServerUrl
        }
        sessionStore.setSessionCookie(srv, "")
        clearCachesOnly()
    }

    @Suppress("OPT_IN_USAGE")
    suspend fun clearCachesOnly() = withContext(Dispatchers.IO) {
        runCatching {
            imageLoader.memoryCache?.clear()
            imageLoader.diskCache?.clear()
        }
        runCatching {
            File(context.cacheDir, "reader_chapters").deleteRecursively()
            File(context.cacheDir, "reader_pdfs").deleteRecursively()
        }
    }

    private fun enc(s: String): String = URLEncoder.encode(s, "UTF-8")

    private suspend inline fun <reified T> executeJson(
        path: String,
        method: String = "GET",
        rawJsonBody: String? = null,
    ): ApiResult<T> = withContext(Dispatchers.IO) {
        val url = "$activeServerUrl$path"
        val reqBuilder = Request.Builder().url(url)
        val reqBody = when {
            rawJsonBody != null -> rawJsonBody.toRequestBody(jsonMediaType)
            method != "GET" && method != "DELETE" -> (rawJsonBody ?: "{}").toRequestBody(jsonMediaType)
            else -> null
        }
        reqBuilder.method(method, reqBody)
        try {
            okHttpClient.newCall(reqBuilder.build()).execute().use { resp ->
                val text = resp.body?.string().orEmpty()
                if (resp.code == 401) return@withContext ApiResult.Unauthorized
                val parsedObj = runCatching { json.decodeFromString<JsonObject>(text) }.getOrNull()
                if (!resp.isSuccessful) {
                    val detail = parsedObj?.get("detail")?.toString()?.trim('"') ?: "请求失败 (${resp.code})"
                    return@withContext ApiResult.Error(detail, resp.code)
                }
                val parsed = json.decodeFromString<T>(text)
                ApiResult.Success(parsed)
            }
        } catch (_: Exception) {
            ApiResult.Error("网络连接失败，请检查网络后重试")
        }
    }

    suspend fun getMe(): ApiResult<AuthMeResp> = executeJson("/api/auth/me")

    suspend fun login(username: String, password: String): ApiResult<LoginResp> {
        val payload = buildJsonObject {
            put("username", username.trim())
            put("password", password)
            put("portal", "reader")
        }.toString()
        return executeJson("/api/auth/login", method = "POST", rawJsonBody = payload)
    }

    suspend fun logout(): ApiResult<ApiBasicResp> {
        val res = executeJson<ApiBasicResp>("/api/auth/logout", method = "POST", rawJsonBody = "{}")
        clearSessionAndCaches()
        return res
    }

    suspend fun changePassword(oldPassword: String, newPassword: String): ApiResult<ApiBasicResp> {
        val payload = buildJsonObject {
            put("oldPassword", oldPassword)
            put("newPassword", newPassword)
        }.toString()
        return executeJson("/api/auth/password", method = "POST", rawJsonBody = payload)
    }

    suspend fun getProfile(): ApiResult<UserProfileResp> = executeJson("/api/auth/profile")

    suspend fun updateProfile(
        searchHistory: List<String>? = null,
        readingGoal: ReadingGoalData? = null,
    ): ApiResult<UserProfileResp> {
        val body = buildJsonObject {
            if (searchHistory != null) {
                put("searchHistory", json.parseToJsonElement(json.encodeToString(searchHistory)))
            }
            if (readingGoal != null) {
                put("readingGoal", json.parseToJsonElement(json.encodeToString(readingGoal)))
            }
        }.toString()
        return executeJson("/api/auth/profile", method = "PUT", rawJsonBody = body)
    }

    suspend fun getSources(): ApiResult<SourcesResp> = executeJson("/api/sources")

    suspend fun searchSources(
        q: String,
        source: String = "auto",
        ext: String = "",
        page: Int = 1,
        limit: Int = 20,
    ): ApiResult<SourceSearchResp> {
        val qs = buildString {
            append("?q=").append(enc(q))
            append("&source=").append(enc(source))
            append("&page=").append(page)
            append("&limit=").append(limit)
            if (ext.isNotBlank()) append("&ext=").append(enc(ext))
        }
        return executeJson("/api/sources/search$qs")
    }

    suspend fun getLibrary(
        status: String = "",
        ext: String = "",
        query: String = "",
        collection: String = "",
        sort: String = "recent",
    ): ApiResult<LibraryResp> {
        val qs = buildString {
            append("?sort=").append(enc(sort.ifBlank { "recent" }))
            if (status.isNotBlank()) append("&status=").append(enc(status))
            if (ext.isNotBlank()) append("&ext=").append(enc(ext))
            if (query.isNotBlank()) append("&q=").append(enc(query))
            if (collection.isNotBlank()) append("&collection=").append(enc(collection))
        }
        return executeJson("/api/library$qs")
    }

    suspend fun uploadBookUri(filename: String, uri: Uri): ApiResult<BookMutationResp> = withContext(Dispatchers.IO) {
        val url = "$activeServerUrl/api/library/upload?filename=${enc(filename)}"
        val streamingBody = object : RequestBody() {
            override fun contentType(): MediaType = octetMediaType
            override fun writeTo(sink: BufferedSink) {
                val stream = context.contentResolver.openInputStream(uri)
                    ?: throw IOException("无法读取所选文件")
                stream.use { input ->
                    sink.writeAll(input.source())
                }
            }
        }
        val req = Request.Builder().url(url).post(streamingBody).build()
        try {
            okHttpClient.newCall(req).execute().use { resp ->
                val text = resp.body?.string().orEmpty()
                if (resp.code == 401) return@withContext ApiResult.Unauthorized
                if (!resp.isSuccessful) {
                    val detail = runCatching { json.decodeFromString<JsonObject>(text)["detail"]?.toString()?.trim('"') }.getOrNull()
                    return@withContext ApiResult.Error(detail ?: "上传失败 (${resp.code})", resp.code)
                }
                ApiResult.Success(json.decodeFromString<BookMutationResp>(text))
            }
        } catch (ce: CancellationException) {
            throw ce
        } catch (_: Exception) {
            ApiResult.Error("上传失败，请检查网络后重试")
        }
    }

    suspend fun fetchBook(
        id: String,
        source: String = "catalog",
        title: String = "",
        author: String = "",
        ext: String = "",
    ): ApiResult<BookMutationResp> {
        val payload = buildJsonObject {
            put("id", id)
            put("source", source)
            put("title", title)
            put("author", author)
            put("ext", ext)
        }.toString()
        return executeJson("/api/library/fetch", method = "POST", rawJsonBody = payload)
    }

    suspend fun getUserJobs(): ApiResult<JobsResp> = executeJson("/api/library/jobs")

    suspend fun patchBook(
        bookId: String,
        title: String? = null,
        wantToRead: Boolean? = null,
        hiddenFromContinue: Boolean? = null,
        status: String? = null,
    ): ApiResult<BookMutationResp> {
        val payload = buildJsonObject {
            if (title != null) put("title", title)
            if (wantToRead != null) put("wantToRead", wantToRead)
            if (hiddenFromContinue != null) put("hiddenFromContinue", hiddenFromContinue)
            if (status != null) put("status", status)
        }.toString()
        return executeJson("/api/library/books/${enc(bookId)}", method = "PATCH", rawJsonBody = payload)
    }

    suspend fun deleteBook(bookId: String): ApiResult<ApiBasicResp> =
        executeJson("/api/library/books/${enc(bookId)}", method = "DELETE")

    suspend fun batchBooks(bookIds: List<String>, action: String, collectionId: String = ""): ApiResult<BookMutationResp> {
        val payload = buildJsonObject {
            put("bookIds", json.parseToJsonElement(json.encodeToString(bookIds)))
            put("action", action)
            put("collectionId", collectionId)
        }.toString()
        return executeJson("/api/library/books/batch", method = "POST", rawJsonBody = payload)
    }

    suspend fun createCollection(name: String): ApiResult<CollectionMutationResp> {
        val payload = buildJsonObject { put("name", name) }.toString()
        return executeJson("/api/library/collections", method = "POST", rawJsonBody = payload)
    }

    suspend fun renameCollection(collectionId: String, name: String): ApiResult<CollectionMutationResp> {
        val payload = buildJsonObject { put("name", name) }.toString()
        return executeJson("/api/library/collections/${enc(collectionId)}", method = "PATCH", rawJsonBody = payload)
    }

    suspend fun deleteCollection(collectionId: String): ApiResult<ApiBasicResp> =
        executeJson("/api/library/collections/${enc(collectionId)}", method = "DELETE")

    suspend fun reorderCollections(ids: List<String>): ApiResult<CollectionMutationResp> {
        val payload = buildJsonObject {
            put("collectionIds", json.parseToJsonElement(json.encodeToString(ids)))
        }.toString()
        return executeJson("/api/library/collections/reorder", method = "PATCH", rawJsonBody = payload)
    }

    suspend fun addBookToCollection(collectionId: String, bookId: String): ApiResult<ApiBasicResp> {
        val payload = buildJsonObject { put("bookId", bookId) }.toString()
        return executeJson("/api/library/collections/${enc(collectionId)}/books", method = "POST", rawJsonBody = payload)
    }

    suspend fun removeBookFromCollection(collectionId: String, bookId: String): ApiResult<ApiBasicResp> =
        executeJson("/api/library/collections/${enc(collectionId)}/books/${enc(bookId)}", method = "DELETE")

    suspend fun getReaderMeta(bookId: String): ApiResult<ReaderMetaResp> =
        executeJson("/api/reader/books/${enc(bookId)}/meta")

    suspend fun fetchChapterDirect(bookId: String, chapterIdx: Int): ApiResult<ChapterResp> =
        executeJson("/api/reader/books/${enc(bookId)}/chapter/$chapterIdx")

    suspend fun getChapter(bookId: String, chapterIdx: Int, userId: String): ApiResult<ChapterResp> {
        if (userId.isBlank()) return ApiResult.Unauthorized
        val safeUid = sessionStore.scopeHash(userId)
        val cacheFile = File(context.cacheDir, "reader_chapters/$safeUid/${bookId.replace("/", "_")}/$chapterIdx.json")
        if (cacheFile.isFile) {
            val cached = runCatching { json.decodeFromString<ChapterResp>(cacheFile.readText()) }.getOrNull()
            if (cached != null && cached.ok) return ApiResult.Success(cached)
        }
        val res = fetchChapterDirect(bookId, chapterIdx)
        if (res is ApiResult.Success && res.data.ok) {
            withContext(Dispatchers.IO) {
                runCatching {
                    cacheFile.parentFile?.mkdirs()
                    cacheFile.writeText(json.encodeToString(res.data))
                }
            }
        }
        return res
    }

    suspend fun saveProgress(
        bookId: String,
        chapterIdx: Int,
        chapterTitle: String,
        scrollRatio: Double,
        percent: Double,
    ): ApiResult<SaveProgressResp> {
        val payload = buildJsonObject {
            put("chapterIdx", chapterIdx)
            put("chapterTitle", chapterTitle)
            put("scrollRatio", scrollRatio)
            put("percent", percent)
        }.toString()
        return executeJson("/api/reader/books/${enc(bookId)}/progress", method = "POST", rawJsonBody = payload)
    }

    suspend fun searchInBook(bookId: String, q: String): ApiResult<ReaderSearchResp> =
        executeJson("/api/reader/books/${enc(bookId)}/search?q=${enc(q)}")

    suspend fun addBookmark(
        bookId: String,
        chapterIdx: Int,
        chapterTitle: String,
        scrollRatio: Double,
        excerpt: String,
    ): ApiResult<BookmarkMutationResp> {
        val payload = buildJsonObject {
            put("chapterIdx", chapterIdx)
            put("chapterTitle", chapterTitle)
            put("scrollRatio", scrollRatio)
            put("excerpt", excerpt)
            put("note", "")
        }.toString()
        return executeJson("/api/reader/books/${enc(bookId)}/bookmarks", method = "POST", rawJsonBody = payload)
    }

    suspend fun deleteBookmark(bookId: String, bookmarkId: String): ApiResult<ApiBasicResp> =
        executeJson("/api/reader/books/${enc(bookId)}/bookmarks/${enc(bookmarkId)}", method = "DELETE")

    suspend fun addAnnotation(
        bookId: String,
        chapterIdx: Int,
        chapterTitle: String,
        quote: String,
        color: String = "sky",
        note: String = "",
    ): ApiResult<AnnotationMutationResp> {
        val payload = buildJsonObject {
            put("chapterIdx", chapterIdx)
            put("chapterTitle", chapterTitle)
            put("quote", quote)
            put("color", color)
            put("note", note)
        }.toString()
        return executeJson("/api/reader/books/${enc(bookId)}/annotations", method = "POST", rawJsonBody = payload)
    }

    suspend fun deleteAnnotation(bookId: String, annId: String): ApiResult<ApiBasicResp> =
        executeJson("/api/reader/books/${enc(bookId)}/annotations/${enc(annId)}", method = "DELETE")

    suspend fun downloadBookFileToCache(bookId: String, ext: String, userId: String): ApiResult<File> = withContext(Dispatchers.IO) {
        if (userId.isBlank()) return@withContext ApiResult.Unauthorized
        val safeUid = sessionStore.scopeHash(userId)
        val cleanExt = ext.trim().lowercase().ifBlank { "pdf" }
        val outFile = File(context.cacheDir, "reader_pdfs/$safeUid/${bookId.replace("/", "_")}.$cleanExt")
        if (outFile.isFile && outFile.length() > 64L) return@withContext ApiResult.Success(outFile)
        val req = Request.Builder().url("$activeServerUrl/api/reader/books/${enc(bookId)}/file?inline=1").get().build()
        try {
            okHttpClient.newCall(req).execute().use { resp ->
                if (resp.code == 401) return@withContext ApiResult.Unauthorized
                if (!resp.isSuccessful) return@withContext ApiResult.Error("文件下载失败 (${resp.code})", resp.code)
                val body = resp.body ?: return@withContext ApiResult.Error("文件为空")
                outFile.parentFile?.mkdirs()
                val tmp = File(outFile.parentFile, outFile.name + ".tmp")
                tmp.outputStream().use { out -> body.byteStream().copyTo(out) }
                if (!tmp.renameTo(outFile)) {
                    tmp.copyTo(outFile, overwrite = true)
                    tmp.delete()
                }
                ApiResult.Success(outFile)
            }
        } catch (_: Exception) {
            ApiResult.Error("文件下载失败，请检查网络后重试")
        }
    }

    suspend fun streamBookFile(
        bookId: String,
        targetFile: File,
        onProgress: (Float) -> Unit,
    ): ApiResult<File> = withContext(Dispatchers.IO) {
        val req = Request.Builder().url("$activeServerUrl/api/reader/books/${enc(bookId)}/file?inline=1").get().build()
        val tmp = File(targetFile.parentFile, targetFile.name + ".tmp")
        try {
            okHttpClient.newCall(req).execute().use { resp ->
                if (resp.code == 401) return@withContext ApiResult.Unauthorized
                if (!resp.isSuccessful) return@withContext ApiResult.Error("文件下载失败 (${resp.code})", resp.code)
                val body = resp.body ?: return@withContext ApiResult.Error("文件为空")
                val totalLen = body.contentLength()
                targetFile.parentFile?.mkdirs()
                var readSum = 0L
                val buf = ByteArray(16 * 1024)
                body.byteStream().use { input ->
                    tmp.outputStream().use { out ->
                        while (true) {
                            currentCoroutineContext().ensureActive()
                            val n = input.read(buf)
                            if (n <= 0) break
                            out.write(buf, 0, n)
                            readSum += n
                            if (totalLen > 0L) {
                                onProgress((readSum.toFloat() / totalLen.toFloat()).coerceIn(0.05f, 0.96f))
                            }
                        }
                    }
                }
                currentCoroutineContext().ensureActive()
                if (!tmp.renameTo(targetFile)) {
                    tmp.copyTo(targetFile, overwrite = true)
                    tmp.delete()
                }
                onProgress(1f)
                ApiResult.Success(targetFile)
            }
        } catch (ce: CancellationException) {
            tmp.delete()
            throw ce
        } catch (_: Exception) {
            tmp.delete()
            ApiResult.Error("文件下载失败，请检查网络后重试")
        }
    }

    suspend fun fetchRawBytes(absoluteOrRelativeUrl: String): Pair<String, ByteArray>? = withContext(Dispatchers.IO) {
        val fullUrl = resolveAssetUrl(absoluteOrRelativeUrl)
        if (fullUrl.isBlank()) return@withContext null
        try {
            okHttpClient.newCall(Request.Builder().url(fullUrl).get().build()).execute().use { resp ->
                if (!resp.isSuccessful) return@withContext null
                val mime = resp.header("Content-Type") ?: "application/octet-stream"
                val bytes = resp.body?.bytes() ?: return@withContext null
                mime.substringBefore(";") to bytes
            }
        } catch (_: Exception) {
            null
        }
    }

    suspend fun getLatestAppRelease(): ApiResult<AppLatestResp> =
        executeJson("/api/app/latest")

    suspend fun downloadApkRelease(
        targetFile: File,
        expectedSha256: String,
        onProgress: (Float) -> Unit,
    ): ApiResult<File> = downloadApkRelease(targetFile, expectedSha256, 0L) { prog, _, _ -> onProgress(prog) }

    suspend fun downloadApkRelease(
        targetFile: File,
        expectedSha256: String,
        expectedSize: Long = 0L,
        onProgress: (Float, Long, Long) -> Unit,
    ): ApiResult<File> = withContext(Dispatchers.IO) {
        val client = okHttpClient.newBuilder().readTimeout(180, TimeUnit.SECONDS).build()
        val req = Request.Builder().url("$activeServerUrl/api/app/download").get()
            .header("Accept-Encoding", "identity")
            .build()
        val tmp = File(targetFile.parentFile, targetFile.name + ".tmp")
        try {
            client.newCall(req).execute().use { resp ->
                if (resp.code == 401) return@withContext ApiResult.Unauthorized
                if (!resp.isSuccessful) return@withContext ApiResult.Error("安装包下载失败 (${resp.code})", resp.code)
                val body = resp.body ?: return@withContext ApiResult.Error("安装包内容为空")
                val headerLen = resp.header("Content-Length")?.toLongOrNull() ?: -1L
                val xFileLen = resp.header("X-File-Size")?.toLongOrNull() ?: -1L
                val totalLen = body.contentLength().takeIf { it > 0L }
                    ?: headerLen.takeIf { it > 0L }
                    ?: xFileLen.takeIf { it > 0L }
                    ?: expectedSize.takeIf { it > 0L }
                    ?: -1L
                targetFile.parentFile?.mkdirs()
                val digest = MessageDigest.getInstance("SHA-256")
                var readSum = 0L
                var lastEmitNs = 0L
                var firstChunkEmitted = false
                val buf = ByteArray(32 * 1024)
                body.byteStream().use { input ->
                    tmp.outputStream().use { out ->
                        while (true) {
                            currentCoroutineContext().ensureActive()
                            val n = input.read(buf)
                            if (n <= 0) break
                            out.write(buf, 0, n)
                            digest.update(buf, 0, n)
                            readSum += n
                            val now = System.nanoTime()
                            if (!firstChunkEmitted || now - lastEmitNs >= 60_000_000L) {
                                firstChunkEmitted = true
                                lastEmitNs = now
                                val prog = if (totalLen > 0L) {
                                    (readSum.toFloat() / totalLen.toFloat()).coerceIn(0.02f, 0.98f)
                                } else {
                                    -1f
                                }
                                onProgress(prog, readSum, totalLen)
                            }
                        }
                    }
                }
                currentCoroutineContext().ensureActive()
                val expected = expectedSha256.trim().lowercase()
                if (expected.isNotBlank()) {
                    val actualHex = digest.digest().joinToString("") { "%02x".format(it) }
                    if (actualHex != expected) {
                        tmp.delete()
                        return@withContext ApiResult.Error("安装包校验失败，请重试")
                    }
                }
                if (!tmp.renameTo(targetFile)) {
                    tmp.copyTo(targetFile, overwrite = true)
                    tmp.delete()
                }
                onProgress(1f, readSum, if (totalLen > 0L) totalLen else readSum)
                ApiResult.Success(targetFile)
            }
        } catch (ce: CancellationException) {
            tmp.delete()
            throw ce
        } catch (_: Exception) {
            tmp.delete()
            ApiResult.Error("安装包下载失败，请检查网络后重试")
        }
    }

    suspend fun downloadOfflineBundle(
        bookId: String,
        targetZip: File,
        onProgress: (Float) -> Unit,
    ): ApiResult<File> = withContext(Dispatchers.IO) {
        val client = okHttpClient.newBuilder().readTimeout(180, TimeUnit.SECONDS).build()
        val req = Request.Builder().url("$activeServerUrl/api/reader/books/${enc(bookId)}/offline-bundle").get()
            .header("Accept-Encoding", "identity")
            .build()
        val tmp = File(targetZip.parentFile, targetZip.name + ".tmp")
        try {
            client.newCall(req).execute().use { resp ->
                if (resp.code == 401) return@withContext ApiResult.Unauthorized
                if (!resp.isSuccessful) return@withContext ApiResult.Error("离线包下载失败 (${resp.code})", resp.code)
                val body = resp.body ?: return@withContext ApiResult.Error("离线包内容为空")
                val totalLen = body.contentLength().takeIf { it > 0L }
                    ?: resp.header("Content-Length")?.toLongOrNull()?.takeIf { it > 0L }
                    ?: resp.header("X-File-Size")?.toLongOrNull()?.takeIf { it > 0L }
                    ?: -1L
                targetZip.parentFile?.mkdirs()
                var readSum = 0L
                var lastEmitNs = 0L
                var firstChunkEmitted = false
                val buf = ByteArray(32 * 1024)
                body.byteStream().use { input ->
                    tmp.outputStream().use { out ->
                        while (true) {
                            currentCoroutineContext().ensureActive()
                            val n = input.read(buf)
                            if (n <= 0) break
                            out.write(buf, 0, n)
                            readSum += n
                            val now = System.nanoTime()
                            if (!firstChunkEmitted || now - lastEmitNs >= 60_000_000L) {
                                firstChunkEmitted = true
                                lastEmitNs = now
                                if (totalLen > 0L) {
                                    onProgress((readSum.toFloat() / totalLen.toFloat()).coerceIn(0.02f, 0.98f))
                                }
                            }
                        }
                    }
                }
                currentCoroutineContext().ensureActive()
                if (!tmp.renameTo(targetZip)) {
                    tmp.copyTo(targetZip, overwrite = true)
                    tmp.delete()
                }
                onProgress(1f)
                ApiResult.Success(targetZip)
            }
        } catch (ce: CancellationException) {
            tmp.delete()
            throw ce
        } catch (_: Exception) {
            tmp.delete()
            ApiResult.Error("离线包下载失败，请检查网络后重试")
        }
    }
}
