package com.ebookstack.books.data

import android.content.Context
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.sync.Semaphore
import kotlinx.coroutines.sync.withPermit
import kotlinx.coroutines.withContext
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json
import java.io.File
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.atomic.AtomicInteger
import java.util.zip.ZipInputStream

class OfflineBookManager(
    context: Context,
    private val sessionStore: SessionStore,
) {
    private val appContext = context.applicationContext
    private val json = Json { ignoreUnknownKeys = true; encodeDefaults = true }

    private val imgSrcRegex = Regex("""src\s*=\s*['"]([^'"]+/api/reader/books/[^'"]+/asset/[^'"]+)['"]""", RegexOption.IGNORE_CASE)

    private fun userRoot(serverUrl: String, userId: String): File {
        require(userId.isNotBlank()) { "userId must not be blank" }
        val srvHash = sessionStore.serverScopeHash(serverUrl)
        val usrHash = sessionStore.scopeHash(userId)
        return File(appContext.filesDir, "offline_books/$srvHash/$usrHash")
    }

    private fun bookDir(serverUrl: String, userId: String, bookId: String): File {
        val safeBid = bookId.trim().replace(Regex("[^A-Za-z0-9._-]"), "_")
        return File(userRoot(serverUrl, userId), safeBid)
    }

    private fun completeMarker(dir: File): File = File(dir, ".complete")

    suspend fun listDownloadedBookIds(serverUrl: String, userId: String): Set<String> = withContext(Dispatchers.IO) {
        if (userId.isBlank()) return@withContext emptySet()
        val root = userRoot(serverUrl, userId)
        val dirs = root.listFiles()?.filter { it.isDirectory && completeMarker(it).isFile } ?: return@withContext emptySet()
        dirs.mapNotNull { dir ->
            val bidFile = File(dir, ".book_id")
            if (bidFile.isFile) bidFile.readText().trim().takeIf { it.isNotEmpty() } else dir.name
        }.toSet()
    }

    suspend fun listOfflineMetas(serverUrl: String, userId: String): List<ReaderMetaResp> = withContext(Dispatchers.IO) {
        if (userId.isBlank()) return@withContext emptyList()
        val root = userRoot(serverUrl, userId)
        val dirs = root.listFiles()?.filter { it.isDirectory && completeMarker(it).isFile } ?: return@withContext emptyList()
        dirs.mapNotNull { dir ->
            val f = File(dir, "meta.json")
            if (!f.isFile) null else runCatching { json.decodeFromString<ReaderMetaResp>(f.readText()) }.getOrNull()
        }
    }

    fun isDownloadedBlocking(serverUrl: String, userId: String, bookId: String): Boolean {
        if (userId.isBlank() || bookId.isBlank()) return false
        return completeMarker(bookDir(serverUrl, userId, bookId)).isFile
    }

    suspend fun isDownloaded(serverUrl: String, userId: String, bookId: String): Boolean = withContext(Dispatchers.IO) {
        isDownloadedBlocking(serverUrl, userId, bookId)
    }

    suspend fun getOfflineMeta(serverUrl: String, userId: String, bookId: String): ReaderMetaResp? = withContext(Dispatchers.IO) {
        val dir = bookDir(serverUrl, userId, bookId)
        if (!completeMarker(dir).isFile) return@withContext null
        val f = File(dir, "meta.json")
        if (!f.isFile) return@withContext null
        runCatching { json.decodeFromString<ReaderMetaResp>(f.readText()) }.getOrNull()
    }

    suspend fun saveOfflineMeta(serverUrl: String, userId: String, bookId: String, meta: ReaderMetaResp) = withContext(Dispatchers.IO) {
        val dir = bookDir(serverUrl, userId, bookId)
        if (!completeMarker(dir).isFile) return@withContext
        runCatching {
            File(dir, "meta.json").writeText(json.encodeToString(meta))
        }
    }

    suspend fun getOfflineChapter(serverUrl: String, userId: String, bookId: String, chapterIdx: Int): ChapterResp? = withContext(Dispatchers.IO) {
        val dir = bookDir(serverUrl, userId, bookId)
        if (!completeMarker(dir).isFile) return@withContext null
        val f = File(dir, "ch_$chapterIdx.json")
        if (!f.isFile) return@withContext null
        runCatching { json.decodeFromString<ChapterResp>(f.readText()) }.getOrNull()
    }

    suspend fun getOfflinePdfFile(serverUrl: String, userId: String, bookId: String): File? = withContext(Dispatchers.IO) {
        val dir = bookDir(serverUrl, userId, bookId)
        if (!completeMarker(dir).isFile) return@withContext null
        val pdf = File(dir, "book.pdf")
        if (pdf.isFile && pdf.length() > 64L) pdf else null
    }

    fun getOfflineAssetBlocking(serverUrl: String, userId: String, bookId: String, assetUrl: String): Pair<String, ByteArray>? {
        if (userId.isBlank() || bookId.isBlank() || assetUrl.isBlank()) return null
        val dir = bookDir(serverUrl, userId, bookId)
        if (!completeMarker(dir).isFile) return null
        val relPath = assetUrl.substringAfter("/asset/", missingDelimiterValue = "").substringBefore("?").trimStart('/')
        if (relPath.isBlank()) return null
        val key = sessionStore.scopeHash(relPath)
        val assetsDir = File(dir, "assets")
        val dataFile = File(assetsDir, "$key.bin")
        val mimeFile = File(assetsDir, "$key.mime")
        if (!dataFile.isFile) return null
        val mime = if (mimeFile.isFile) mimeFile.readText().trim().ifBlank { "application/octet-stream" } else "application/octet-stream"
        return runCatching { mime to dataFile.readBytes() }.getOrNull()
    }

    suspend fun deleteDownload(serverUrl: String, userId: String, bookId: String) = withContext(Dispatchers.IO) {
        if (userId.isBlank() || bookId.isBlank()) return@withContext
        bookDir(serverUrl, userId, bookId).deleteRecursively()
    }

    suspend fun deleteAllDownloads(serverUrl: String, userId: String) = withContext(Dispatchers.IO) {
        if (userId.isBlank()) return@withContext
        userRoot(serverUrl, userId).deleteRecursively()
    }

    suspend fun downloadBook(
        serverUrl: String,
        userId: String,
        bookId: String,
        apiClient: ZwebApiClient,
        onProgress: (Float) -> Unit,
    ): ApiResult<Unit> = withContext(Dispatchers.IO) {
        if (userId.isBlank() || bookId.isBlank()) return@withContext ApiResult.Error("请先登录账户")
        val dir = bookDir(serverUrl, userId, bookId)
        dir.deleteRecursively()
        dir.mkdirs()

        onProgress(0.03f)
        val metaRes = apiClient.getReaderMeta(bookId)
        if (metaRes is ApiResult.Unauthorized) {
            dir.deleteRecursively()
            return@withContext ApiResult.Unauthorized
        }
        if (metaRes !is ApiResult.Success) {
            dir.deleteRecursively()
            val msg = (metaRes as? ApiResult.Error)?.message ?: "获取书籍信息失败"
            return@withContext ApiResult.Error(msg)
        }
        val meta = metaRes.data
        val ext = meta.book.ext.trim().lowercase().ifBlank { "bin" }

        try {
            if (meta.renderMode == "pdf" || ext == "pdf") {
                val pdfTarget = File(dir, "book.pdf")
                when (val sRes = apiClient.streamBookFile(bookId, pdfTarget) { p -> onProgress(0.05f + p * 0.90f) }) {
                    is ApiResult.Success -> Unit
                    is ApiResult.Unauthorized -> {
                        dir.deleteRecursively()
                        return@withContext ApiResult.Unauthorized
                    }
                    is ApiResult.Error -> {
                        dir.deleteRecursively()
                        return@withContext ApiResult.Error(sRes.message, sRes.code)
                    }
                }
            } else if (meta.renderMode == "flow") {
                val totalCh = maxOf(meta.toc.size, meta.book.chapterCount, 1)
                val assetsDir = File(dir, "assets")
                val bundleZip = File(dir, ".bundle.zip")
                val bundleRes = apiClient.downloadOfflineBundle(bookId, bundleZip) { p ->
                    onProgress(0.05f + p * 0.70f)
                }
                when (bundleRes) {
                    is ApiResult.Unauthorized -> {
                        dir.deleteRecursively()
                        return@withContext ApiResult.Unauthorized
                    }
                    is ApiResult.Success -> {
                        var assetManifest: Map<String, OfflineBundleAssetEntry> = emptyMap()
                        var unpackedChapters = 0
                        val chapterFileRe = Regex("""ch_\d+\.json""")
                        try {
                            ZipInputStream(bundleZip.inputStream().buffered()).use { zis ->
                                while (true) {
                                    currentCoroutineContext().ensureActive()
                                    val entry = zis.nextEntry ?: break
                                    val name = entry.name.replace('\\', '/')
                                    if (entry.isDirectory || name.contains("..") || name.startsWith("/")) {
                                        zis.closeEntry()
                                        continue
                                    }
                                    when {
                                        name == "assets_manifest.json" -> {
                                            val text = zis.readBytes().toString(Charsets.UTF_8)
                                            assetManifest = runCatching {
                                                json.decodeFromString<Map<String, OfflineBundleAssetEntry>>(text)
                                            }.getOrDefault(emptyMap())
                                        }
                                        name.startsWith("chapters/") -> {
                                            val baseName = name.substringAfter("chapters/")
                                            if (chapterFileRe.matches(baseName)) {
                                                File(dir, baseName).outputStream().use { out -> zis.copyTo(out) }
                                                unpackedChapters += 1
                                                onProgress(0.75f + (unpackedChapters.toFloat() / totalCh.toFloat()).coerceIn(0f, 1f) * 0.22f)
                                            }
                                        }
                                        name.startsWith("assets/") -> {
                                            val metaEntry = assetManifest[name]
                                            val relPath = metaEntry?.relPath?.trim()?.trimStart('/') ?: ""
                                            if (relPath.isNotBlank()) {
                                                assetsDir.mkdirs()
                                                val key = sessionStore.scopeHash(relPath)
                                                File(assetsDir, "$key.mime").writeText(
                                                    metaEntry?.mime?.ifBlank { "application/octet-stream" } ?: "application/octet-stream"
                                                )
                                                File(assetsDir, "$key.bin").outputStream().use { out -> zis.copyTo(out) }
                                            }
                                        }
                                    }
                                    zis.closeEntry()
                                }
                            }
                        } finally {
                            bundleZip.delete()
                        }
                        if (unpackedChapters <= 0) {
                            dir.deleteRecursively()
                            return@withContext ApiResult.Error("离线包内容为空，请重试")
                        }
                    }
                    is ApiResult.Error -> {
                        if (bundleRes.code != 404) {
                            dir.deleteRecursively()
                            return@withContext ApiResult.Error(bundleRes.message, bundleRes.code)
                        }
                        // Fallback for older servers without /offline-bundle: concurrent batch fetch (6x concurrency)
                        val cachedAssets = ConcurrentHashMap.newKeySet<String>()
                        val completed = AtomicInteger(0)
                        val semaphore = Semaphore(6)
                        val chapterResults = coroutineScope {
                            (0 until totalCh).map { i ->
                                async {
                                    semaphore.withPermit {
                                        currentCoroutineContext().ensureActive()
                                        val chRes = apiClient.fetchChapterDirect(bookId, i)
                                        if (chRes !is ApiResult.Success || !chRes.data.ok) {
                                            return@withPermit chRes
                                        }
                                        val ch = chRes.data
                                        File(dir, "ch_$i.json").writeText(json.encodeToString(ch))
                                        imgSrcRegex.findAll(ch.html).forEach { m ->
                                            currentCoroutineContext().ensureActive()
                                            val url = m.groupValues.getOrNull(1).orEmpty()
                                            val relPath = url.substringAfter("/asset/", missingDelimiterValue = "")
                                                .substringBefore("?").trimStart('/')
                                            if (relPath.isNotBlank() && cachedAssets.add(relPath)) {
                                                val asset = apiClient.fetchRawBytes(url)
                                                if (asset != null) {
                                                    assetsDir.mkdirs()
                                                    val key = sessionStore.scopeHash(relPath)
                                                    File(assetsDir, "$key.mime").writeText(asset.first)
                                                    File(assetsDir, "$key.bin").writeBytes(asset.second)
                                                }
                                            }
                                        }
                                        val done = completed.incrementAndGet()
                                        onProgress(0.05f + (done.toFloat() / totalCh.toFloat()) * 0.92f)
                                        chRes
                                    }
                                }
                            }.awaitAll()
                        }
                        val firstUnauth = chapterResults.firstOrNull { it is ApiResult.Unauthorized }
                        if (firstUnauth != null) {
                            dir.deleteRecursively()
                            return@withContext ApiResult.Unauthorized
                        }
                        val firstErr = chapterResults.firstOrNull { it !is ApiResult.Success || !it.data.ok }
                        if (firstErr != null) {
                            dir.deleteRecursively()
                            val msg = (firstErr as? ApiResult.Error)?.message ?: "下载章节失败，请重试"
                            return@withContext ApiResult.Error(msg)
                        }
                    }
                }
            } else {
                val rawTarget = File(dir, "book.$ext")
                when (val sRes = apiClient.streamBookFile(bookId, rawTarget) { p -> onProgress(0.05f + p * 0.90f) }) {
                    is ApiResult.Success -> Unit
                    is ApiResult.Unauthorized -> {
                        dir.deleteRecursively()
                        return@withContext ApiResult.Unauthorized
                    }
                    is ApiResult.Error -> {
                        dir.deleteRecursively()
                        return@withContext ApiResult.Error(sRes.message, sRes.code)
                    }
                }
            }

            File(dir, "meta.json").writeText(json.encodeToString(meta))
            File(dir, ".book_id").writeText(bookId)
            completeMarker(dir).writeText("1")
            onProgress(1f)
            ApiResult.Success(Unit)
        } catch (ce: CancellationException) {
            dir.deleteRecursively()
            throw ce
        } catch (_: Exception) {
            dir.deleteRecursively()
            ApiResult.Error("下载失败，请检查网络后重试")
        }
    }
}
