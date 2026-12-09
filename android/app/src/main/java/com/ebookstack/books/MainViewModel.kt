package com.ebookstack.books

import android.app.Application
import android.net.Uri
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.ebookstack.books.data.*
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import java.io.File
import java.time.DayOfWeek
import java.time.LocalDate
import java.time.format.DateTimeFormatter
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min

enum class BooksTab { HOME, LIBRARY, SEARCH }

data class StreakDayUi(
    val label: String,
    val dateKey: String,
    val minutes: Int,
    val metGoal: Boolean,
    val isToday: Boolean,
    val isFuture: Boolean,
)

data class GoalSummaryUi(
    val todaySeconds: Int = 0,
    val todayMinutes: Int = 0,
    val targetMins: Int = 30,
    val ratio: Float = 0f,
    val currentStreak: Int = 0,
    val bestStreak: Int = 0,
    val weekDays: List<StreakDayUi> = emptyList(),
)

data class LibraryFilterState(
    val status: String = "",
    val ext: String = "",
    val query: String = "",
    val collectionId: String = "",
    val downloadedOnly: Boolean = false,
    val title: String = "书库",
    val navOrigin: String = "root", // root | collections
    val sort: String = "recent", // recent | title | author | manual
    val viewMode: String = "grid", // grid | list
    val inCollectionsView: Boolean = false,
    val colEditMode: Boolean = false,
    val selectMode: Boolean = false,
    val selectedBookIds: Set<String> = emptySet(),
)

data class ReaderUiState(
    val isOpen: Boolean = false,
    val bookId: String = "",
    val loading: Boolean = false,
    val error: String = "",
    val meta: ReaderMetaResp? = null,
    val currentChapterIdx: Int = 0,
    val currentChapter: ChapterResp? = null,
    val scrollRatio: Double = 0.0,
    val navNonce: Int = 0,
    val chapterTurnDirection: Int = 0,
    val totalPagesInChapter: Int = 1,
    val currentPageInChapter: Int = 0,
    val pdfFile: File? = null,
    val pdfPageIdx: Int = 0,
    val pdfPageCount: Int = 1,
    val searchHits: List<ReaderSearchHit> = emptyList(),
    val searchLoading: Boolean = false,
)

data class AppUiState(
    val serverUrl: String = SessionStore.DEFAULT_SERVER_URL,
    val isDarkTheme: Boolean = true,
    val authMe: AuthMeResp? = null,
    val authLoading: Boolean = true,
    val serverError: String = "",
    val activeTab: BooksTab = BooksTab.HOME,
    val homeBooks: List<BookItem> = emptyList(),
    val continueReading: List<BookItem> = emptyList(),
    val counts: LibraryCounts = LibraryCounts(),
    val collections: List<CollectionItem> = emptyList(),
    val libraryBooks: List<BookItem> = emptyList(),
    val libraryLoading: Boolean = false,
    val libFilter: LibraryFilterState = LibraryFilterState(),
    val sources: List<SourceItem> = emptyList(),
    val activeSource: String = "auto",
    val activeRecCatId: String = CATEGORY_RECOMMENDATIONS.first().id,
    val searchQuery: String = "",
    val searchExt: String = "",
    val searchItems: List<SearchResultItem> = emptyList(),
    val searchPage: Int = 1,
    val searchHasMore: Boolean = false,
    val searchLoading: Boolean = false,
    val searchError: String = "",
    val searchHistory: List<String> = emptyList(),
    val userJobs: List<UserJobItem> = emptyList(),
    val readingGoal: ReadingGoalData = ReadingGoalData(),
    val goalSummary: GoalSummaryUi = GoalSummaryUi(),
    val readerPrefs: ReaderPrefs = ReaderPrefs(),
    val downloadedBookIds: Set<String> = emptySet(),
    val downloadingProgress: Map<String, Float> = emptyMap(),
    val reader: ReaderUiState = ReaderUiState(),
    val showAccountSheet: Boolean = false,
    val loginError: String = "",
    val loginBusy: Boolean = false,
    val showPasswordDialog: Boolean = false,
    val showGoalDialog: Boolean = false,
    val toastMessage: String? = null,
    val appUpdateInfo: AppLatestResp? = null,
    val appUpdateChecking: Boolean = false,
    val appUpdateDownloading: Boolean = false,
    val appUpdateProgress: Float = 0f,
    val appUpdateDownloadedBytes: Long = 0L,
    val appUpdateTotalBytes: Long = 0L,
    val appUpdateError: String = "",
    val pendingInstallApkPath: String? = null,
) {
    val isLoggedIn: Boolean
        get() = authMe?.authenticated == true && authMe.user != null

    val currentUserId: String
        get() = authMe?.user?.id.orEmpty()

    val hasAppUpdate: Boolean
        get() = appUpdateInfo?.let { it.available && it.versionCode > BuildConfig.VERSION_CODE } == true
}

// Reader navigation exposes chapterTurnDirection; chapterCache and prefetchAdjacentChapters
// keep adjacent chapter content ready for zero-flash in-place WebView swaps.
class MainViewModel(application: Application) : AndroidViewModel(application) {
    private val sessionStore = SessionStore(application)
    val apiClient = ZwebApiClient(application, sessionStore)
    val offlineManager = OfflineBookManager(application, sessionStore)

    private val _state = MutableStateFlow(AppUiState())
    val state: StateFlow<AppUiState> = _state.asStateFlow()

    private var sessionEpoch = 0
    private var jobPollJob: Job? = null
    private var goalSyncJob: Job? = null
    private var progressSaveJob: Job? = null
    private var appUpdateJob: Job? = null
    private val downloadJobs = mutableMapOf<String, Job>()
    private var pendingProgressToFlush: LocalProgressRecord? = null
    private var currentBookBaseServerTs: Double = 0.0
    private var restoredScrollTarget: Pair<Int, Double>? = null
    private var lastResumeSyncAt = 0L
    private var lastProfileSyncAt = 0L
    private var searchDebounceJob: Job? = null
    private var lastToastTime = 0L

    private val dateFmt = DateTimeFormatter.ofPattern("yyyy-MM-dd")

    init {
        viewModelScope.launch {
            val serverUrl = apiClient.restoreFromStore()
            val dark = sessionStore.getDarkTheme()
            val rPrefs = sessionStore.getReaderPrefs()
            _state.update {
                it.copy(
                    serverUrl = serverUrl,
                    isDarkTheme = dark,
                    readerPrefs = rPrefs,
                    searchHistory = emptyList(),
                    goalSummary = buildGoalSummary(ReadingGoalData()),
                )
            }
            bootstrapAuthAndData()
        }
    }

    fun showToast(msg: String) {
        _state.update { it.copy(toastMessage = msg) }
        lastToastTime = System.currentTimeMillis()
    }

    fun clearToast() {
        _state.update { it.copy(toastMessage = null) }
    }

    fun toggleTheme() {
        val next = !_state.value.isDarkTheme
        _state.update { it.copy(isDarkTheme = next) }
        viewModelScope.launch { sessionStore.setDarkTheme(next) }
    }

    fun setTab(tab: BooksTab) {
        _state.update {
            it.copy(
                activeTab = tab,
                libFilter = if (tab != BooksTab.LIBRARY) it.libFilter.copy(selectMode = false, selectedBookIds = emptySet()) else it.libFilter,
            )
        }
        if (tab == BooksTab.LIBRARY && _state.value.isLoggedIn) {
            loadFilteredLibrary()
        } else if (tab == BooksTab.SEARCH && _state.value.isLoggedIn) {
            if (_state.value.sources.isEmpty()) loadSources()
            val now = System.currentTimeMillis()
            if (now - lastProfileSyncAt > 2500L) {
                val epoch = sessionEpoch
                viewModelScope.launch { syncProfileFromServer(epoch, fallbackLocalOnOffline = false) }
            }
        }
    }

    fun openAccountSheet() {
        _state.update { it.copy(showAccountSheet = true) }
    }

    fun closeAccountSheet() {
        _state.update { it.copy(showAccountSheet = false) }
    }

    fun openGoalDialog() {
        if (!_state.value.isLoggedIn) return
        _state.update { it.copy(showGoalDialog = true) }
    }

    fun closeGoalDialog() {
        _state.update { it.copy(showGoalDialog = false) }
    }

    fun openPasswordDialog() {
        _state.update { it.copy(showPasswordDialog = true) }
    }

    fun closePasswordDialog() {
        _state.update { it.copy(showPasswordDialog = false) }
    }

    fun switchServerUrl(newUrl: String) {
        viewModelScope.launch {
            if (_state.value.isLoggedIn && pendingProgressToFlush != null) {
                runCatching { flushPendingProgressNow(sessionEpoch) }
            }
            sessionEpoch += 1
            progressSaveJob?.cancel()
            progressSaveJob = null
            goalSyncJob?.cancel()
            goalSyncJob = null
            jobPollJob?.cancel()
            jobPollJob = null
            searchDebounceJob?.cancel()
            searchDebounceJob = null
            downloadJobs.values.forEach { it.cancel() }
            downloadJobs.clear()
            pendingProgressToFlush = null
            currentBookBaseServerTs = 0.0
            lastProfileSyncAt = 0L
            val clean = apiClient.switchServer(newUrl)
            _state.update {
                it.copy(
                    serverUrl = clean,
                    authMe = null,
                    authLoading = true,
                    activeTab = BooksTab.HOME,
                    homeBooks = emptyList(),
                    continueReading = emptyList(),
                    libraryBooks = emptyList(),
                    collections = emptyList(),
                    counts = LibraryCounts(),
                    libFilter = LibraryFilterState(),
                    sources = emptyList(),
                    activeSource = "auto",
                    userJobs = emptyList(),
                    searchQuery = "",
                    searchExt = "",
                    searchItems = emptyList(),
                    searchPage = 1,
                    searchHasMore = false,
                    searchLoading = false,
                    searchError = "",
                    searchHistory = emptyList(),
                    readingGoal = ReadingGoalData(),
                    goalSummary = buildGoalSummary(ReadingGoalData()),
                    downloadedBookIds = emptySet(),
                    downloadingProgress = emptyMap(),
                    reader = ReaderUiState(),
                    showAccountSheet = false,
                    showGoalDialog = false,
                    showPasswordDialog = false,
                )
            }
            bootstrapAuthAndData()
            showToast("已切换服务器：$clean")
        }
    }

    fun bootstrapAuthAndData() {
        val myEpoch = ++sessionEpoch
        viewModelScope.launch {
            _state.update { it.copy(authLoading = true, serverError = "") }
            when (val meRes = apiClient.getMe()) {
                is ApiResult.Success -> {
                    if (myEpoch != sessionEpoch) return@launch
                    val me = meRes.data
                    _state.update { it.copy(authMe = me, authLoading = false, serverError = "") }
                    if (me.authenticated && me.user != null) {
                        bootAuthenticatedUser(myEpoch, me.user.id)
                    } else {
                        clearSessionState(myEpoch)
                    }
                }
                is ApiResult.Error -> {
                    if (myEpoch != sessionEpoch) return@launch
                    _state.update { it.copy(authLoading = false, serverError = meRes.message) }
                    clearSessionState(myEpoch)
                }
                ApiResult.Unauthorized -> {
                    if (myEpoch != sessionEpoch) return@launch
                    _state.update { it.copy(authLoading = false) }
                    clearSessionState(myEpoch)
                }
            }
        }
    }

    private fun cancelActiveSessionJobs() {
        jobPollJob?.cancel()
        jobPollJob = null
        goalSyncJob?.cancel()
        goalSyncJob = null
        searchDebounceJob?.cancel()
        searchDebounceJob = null
        progressSaveJob?.cancel()
        progressSaveJob = null
        appUpdateJob?.cancel()
        appUpdateJob = null
        downloadJobs.values.forEach { it.cancel() }
        downloadJobs.clear()
        pendingProgressToFlush = null
        currentBookBaseServerTs = 0.0
        lastProfileSyncAt = 0L
    }

    private fun clearSessionState(myEpoch: Int) {
        if (myEpoch != sessionEpoch) return
        cancelActiveSessionJobs()
        _state.update { st ->
            st.copy(
                activeTab = BooksTab.HOME,
                homeBooks = emptyList(),
                continueReading = emptyList(),
                libraryBooks = emptyList(),
                collections = emptyList(),
                counts = LibraryCounts(),
                libFilter = LibraryFilterState(),
                sources = emptyList(),
                activeSource = "auto",
                userJobs = emptyList(),
                searchQuery = "",
                searchExt = "",
                searchItems = emptyList(),
                searchPage = 1,
                searchHasMore = false,
                searchLoading = false,
                searchError = "",
                searchHistory = emptyList(),
                readingGoal = ReadingGoalData(),
                goalSummary = buildGoalSummary(ReadingGoalData()),
                downloadedBookIds = emptySet(),
                downloadingProgress = emptyMap(),
                reader = ReaderUiState(),
                showAccountSheet = false,
                showGoalDialog = false,
                showPasswordDialog = false,
                toastMessage = null,
                appUpdateInfo = null,
                appUpdateChecking = false,
                appUpdateDownloading = false,
                appUpdateProgress = 0f,
                appUpdateDownloadedBytes = 0L,
                appUpdateTotalBytes = 0L,
                appUpdateError = "",
                pendingInstallApkPath = null,
            )
        }
    }

    private suspend fun syncProfileFromServer(myEpoch: Int, fallbackLocalOnOffline: Boolean) {
        val srvUrl = _state.value.serverUrl
        val uid = _state.value.currentUserId
        if (uid.isBlank() || !_state.value.isLoggedIn) return
        val localGoal = sessionStore.getReadingGoal(srvUrl, uid)
        val localHist = sessionStore.getSearchHistory(srvUrl, uid)

        when (val profRes = apiClient.getProfile()) {
            is ApiResult.Success -> {
                if (myEpoch != sessionEpoch) return
                lastProfileSyncAt = System.currentTimeMillis()
                val srvGoal = profRes.data.readingGoal
                val mergedGoal = mergeGoals(localGoal, srvGoal)
                sessionStore.setReadingGoal(srvUrl, uid, mergedGoal)
                if (mergedGoal != srvGoal) {
                    apiClient.updateProfile(readingGoal = mergedGoal)
                }
                val srvHist = profRes.data.searchHistory
                sessionStore.setSearchHistory(srvUrl, uid, srvHist)
                if (myEpoch != sessionEpoch) return
                _state.update {
                    it.copy(
                        searchHistory = srvHist,
                        readingGoal = mergedGoal,
                        goalSummary = buildGoalSummary(mergedGoal),
                    )
                }
            }
            ApiResult.Unauthorized -> handleUnauthorized(myEpoch)
            else -> {
                if (fallbackLocalOnOffline && myEpoch == sessionEpoch) {
                    _state.update {
                        it.copy(
                            searchHistory = localHist,
                            readingGoal = localGoal,
                            goalSummary = buildGoalSummary(localGoal),
                        )
                    }
                }
            }
        }
    }

    private suspend fun bootAuthenticatedUser(myEpoch: Int, userId: String) {
        val srvUrl = _state.value.serverUrl
        val dlIds = offlineManager.listDownloadedBookIds(srvUrl, userId)
        if (myEpoch != sessionEpoch) return
        _state.update { it.copy(downloadedBookIds = dlIds) }

        syncProfileFromServer(myEpoch, fallbackLocalOnOffline = true)
        if (myEpoch != sessionEpoch) return

        loadSources()
        refreshAllLibrary()
        pollUserJobsOnce()
        checkAppUpdate(manual = false)
        if (_state.value.searchQuery.isNotBlank()) {
            runSourceSearch(page = 1, append = false)
        }
    }

    fun submitLogin(username: String, password: String) {
        if (username.isBlank() || password.isBlank()) {
            _state.update { it.copy(loginError = "请输入用户名和密码") }
            return
        }
        viewModelScope.launch {
            _state.update { it.copy(loginBusy = true, loginError = "") }
            when (val res = apiClient.login(username, password)) {
                is ApiResult.Success -> {
                    _state.update { it.copy(loginBusy = false, showAccountSheet = false) }
                    showToast("欢迎回来，${username.trim()}")
                    bootstrapAuthAndData()
                }
                is ApiResult.Error -> {
                    _state.update { it.copy(loginBusy = false, loginError = res.message) }
                }
                ApiResult.Unauthorized -> {
                    _state.update { it.copy(loginBusy = false, loginError = "用户名或密码错误") }
                }
            }
        }
    }

    fun logout() {
        viewModelScope.launch {
            if (_state.value.isLoggedIn && pendingProgressToFlush != null) {
                runCatching { flushPendingProgressNow(sessionEpoch) }
            }
            val nextEpoch = ++sessionEpoch
            cancelActiveSessionJobs()
            apiClient.logout()
            val prevMe = _state.value.authMe
            _state.update {
                it.copy(
                    authMe = prevMe?.copy(authenticated = false, user = null) ?: AuthMeResp(ok = true, authenticated = false),
                    showAccountSheet = false,
                )
            }
            clearSessionState(nextEpoch)
            showToast("已退出登录")
        }
    }

    fun changePassword(oldPwd: String, newPwd: String) {
        val myEpoch = sessionEpoch
        viewModelScope.launch {
            when (val res = apiClient.changePassword(oldPwd, newPwd)) {
                is ApiResult.Success -> {
                    if (myEpoch != sessionEpoch) return@launch
                    closePasswordDialog()
                    showToast("登录密码已更新")
                }
                is ApiResult.Error -> if (myEpoch == sessionEpoch) showToast(res.message)
                ApiResult.Unauthorized -> handleUnauthorized(myEpoch)
            }
        }
    }

    private fun handleUnauthorized(epoch: Int) {
        if (epoch != sessionEpoch) return
        val wasLogged = _state.value.isLoggedIn
        val nextEpoch = ++sessionEpoch
        cancelActiveSessionJobs()
        viewModelScope.launch {
            apiClient.clearSessionAndCaches()
            if (nextEpoch != sessionEpoch) return@launch
            _state.update {
                it.copy(authMe = it.authMe?.copy(authenticated = false, user = null))
            }
            clearSessionState(nextEpoch)
            if (wasLogged) showToast("登录已过期，请重新登录")
        }
    }

    // ==================== Sources & Search ====================
    fun loadSources() {
        val myEpoch = sessionEpoch
        viewModelScope.launch {
            when (val res = apiClient.getSources()) {
                is ApiResult.Success -> {
                    if (myEpoch != sessionEpoch) return@launch
                    _state.update { st ->
                        val online = res.data.sources.filter { it.kind == "online" }
                        val nextSrc = if (online.size < 2) "auto" else st.activeSource
                        st.copy(sources = res.data.sources, activeSource = nextSrc)
                    }
                }
                ApiResult.Unauthorized -> handleUnauthorized(myEpoch)
                else -> {}
            }
        }
    }

    fun selectRecCategory(catId: String) {
        _state.update { it.copy(activeRecCatId = catId) }
    }

    fun setSearchQueryText(q: String) {
        _state.update {
            it.copy(
                searchQuery = q,
                searchItems = if (q.isBlank()) emptyList() else it.searchItems,
                searchError = if (q.isBlank()) "" else it.searchError,
            )
        }
    }

    fun setSearchExt(ext: String) {
        _state.update { it.copy(searchExt = ext) }
        if (_state.value.searchQuery.isNotBlank()) {
            runSourceSearch(page = 1, append = false)
        }
    }

    fun triggerSearch(keyword: String) {
        val clean = keyword.trim()
        _state.update { it.copy(searchQuery = clean, activeTab = BooksTab.SEARCH) }
        if (clean.isBlank()) return
        pushSearchHistory(clean)
        runSourceSearch(page = 1, append = false)
    }

    private fun pushSearchHistory(q: String) {
        val uid = _state.value.currentUserId
        if (!_state.value.isLoggedIn || uid.isBlank()) return
        val cur = _state.value.searchHistory
        val next = (listOf(q) + cur.filter { !it.equals(q, ignoreCase = true) }).take(12)
        _state.update { it.copy(searchHistory = next) }
        val srv = _state.value.serverUrl
        viewModelScope.launch {
            sessionStore.setSearchHistory(srv, uid, next)
            apiClient.updateProfile(searchHistory = next)
        }
    }

    fun clearSearchHistory() {
        val uid = _state.value.currentUserId
        if (!_state.value.isLoggedIn || uid.isBlank()) return
        _state.update { it.copy(searchHistory = emptyList()) }
        val srv = _state.value.serverUrl
        viewModelScope.launch {
            sessionStore.setSearchHistory(srv, uid, emptyList())
            apiClient.updateProfile(searchHistory = emptyList())
        }
    }

    fun runSourceSearch(page: Int = 1, append: Boolean = false) {
        val q = _state.value.searchQuery.trim()
        if (q.isBlank()) return
        val myEpoch = sessionEpoch
        searchDebounceJob?.cancel()
        searchDebounceJob = viewModelScope.launch {
            _state.update { it.copy(searchLoading = true, searchError = "") }
            when (val res = apiClient.searchSources(q, _state.value.activeSource, _state.value.searchExt, page, 20)) {
                is ApiResult.Success -> {
                    if (myEpoch != sessionEpoch) return@launch
                    _state.update { st ->
                        val nextList = if (append) st.searchItems + res.data.items else res.data.items
                        st.copy(
                            searchItems = nextList,
                            searchPage = res.data.page,
                            searchHasMore = res.data.hasMore,
                            searchLoading = false,
                            searchError = "",
                        )
                    }
                }
                is ApiResult.Error -> {
                    if (myEpoch != sessionEpoch) return@launch
                    _state.update { it.copy(searchLoading = false, searchError = res.message) }
                }
                ApiResult.Unauthorized -> {
                    if (myEpoch != sessionEpoch) return@launch
                    _state.update { it.copy(searchLoading = false) }
                    handleUnauthorized(myEpoch)
                }
            }
        }
    }

    fun fetchSearchItemToLibrary(item: SearchResultItem) {
        if (!_state.value.isLoggedIn) return
        val myEpoch = sessionEpoch
        viewModelScope.launch {
            showToast("正在请求获取《${item.title.ifBlank { "图书" }}》…")
            when (val res = apiClient.fetchBook(item.id, item.source, item.title, item.author, item.ext)) {
                is ApiResult.Success -> {
                    if (myEpoch != sessionEpoch) return@launch
                    val readyBook = res.data.book
                    if (res.data.ready && readyBook != null && readyBook.id.isNotBlank()) {
                        _state.update { st ->
                            st.copy(searchItems = st.searchItems.map { if (it.id == item.id) it.copy(inLibraryBookId = readyBook.id) else it })
                        }
                        showToast("已加入云书库，点击「阅读」即可开始")
                        refreshAllLibrary()
                    } else {
                        showToast("已提交后台入库，请稍候…")
                        pollUserJobsOnce(kickRetries = 5)
                    }
                }
                is ApiResult.Error -> if (myEpoch == sessionEpoch) showToast(res.message)
                ApiResult.Unauthorized -> handleUnauthorized(myEpoch)
            }
        }
    }

    // ==================== Library & Collections ====================
    private suspend fun syncPendingProgress(myEpoch: Int, serverBooks: List<BookItem>): Map<String, LocalProgressRecord> {
        val srv = _state.value.serverUrl
        val uid = _state.value.currentUserId
        if (uid.isBlank() || myEpoch != sessionEpoch) return emptyMap()
        val localMap = sessionStore.getLocalProgressMap(srv, uid).toMutableMap()
        if (localMap.isEmpty()) return emptyMap()
        val srvMap = serverBooks.associateBy { it.id }
        for ((bid, rec) in localMap.toMap()) {
            if (myEpoch != sessionEpoch) return localMap
            if (rec.synced) continue
            val srvBook = srvMap[bid]
            val srvUpdated = srvBook?.progress?.updatedAt ?: 0.0
            val serverAdvancedElsewhere = srvUpdated > 0.0 && (
                srvUpdated >= rec.updatedAt ||
                    (rec.baseServerUpdatedAt > 0.0 && srvUpdated > rec.baseServerUpdatedAt + 0.5)
                )
            if (serverAdvancedElsewhere) {
                sessionStore.markProgressSynced(srv, uid, bid, srvUpdated)
                localMap.remove(bid)
            } else {
                when (val sRes = apiClient.saveProgress(bid, rec.chapterIdx, rec.chapterTitle, rec.scrollRatio, rec.percent)) {
                    is ApiResult.Success -> {
                        if (myEpoch != sessionEpoch) return localMap
                        val nextTs = sRes.data.progress?.updatedAt ?: rec.updatedAt
                        sessionStore.markProgressSynced(srv, uid, bid, nextTs)
                        localMap[bid] = rec.copy(synced = true, updatedAt = nextTs, baseServerUpdatedAt = nextTs)
                    }
                    ApiResult.Unauthorized -> {
                        handleUnauthorized(myEpoch)
                        return localMap
                    }
                    else -> Unit
                }
            }
        }
        return localMap
    }

    private fun applyProgressOverlay(books: List<BookItem>, localMap: Map<String, LocalProgressRecord>): List<BookItem> {
        if (localMap.isEmpty()) return books
        return books.map { b ->
            val rec = localMap[b.id] ?: return@map b
            val srvUpdated = b.progress?.updatedAt ?: 0.0
            if (rec.updatedAt > srvUpdated) {
                val nextStatus = if (rec.percent >= 98.5) "finished" else "reading"
                b.copy(
                    status = nextStatus,
                    lastReadAt = max(b.lastReadAt, rec.updatedAt),
                    progress = BookProgress(
                        chapterIdx = rec.chapterIdx,
                        chapterTitle = rec.chapterTitle,
                        scrollRatio = rec.scrollRatio,
                        percent = rec.percent,
                        updatedAt = rec.updatedAt,
                    ),
                )
            } else {
                b
            }
        }
    }

    fun refreshDownloadedIds() {
        val myEpoch = sessionEpoch
        val srv = _state.value.serverUrl
        val uid = _state.value.currentUserId
        if (uid.isBlank()) {
            _state.update { it.copy(downloadedBookIds = emptySet()) }
            return
        }
        viewModelScope.launch {
            val ids = offlineManager.listDownloadedBookIds(srv, uid)
            if (myEpoch != sessionEpoch) return@launch
            _state.update { it.copy(downloadedBookIds = ids) }
        }
    }

    fun downloadBookOffline(book: BookItem) {
        if (!_state.value.isLoggedIn) return
        val myEpoch = sessionEpoch
        val uid = _state.value.currentUserId
        val srv = _state.value.serverUrl
        if (uid.isBlank() || _state.value.downloadingProgress.containsKey(book.id)) return
        if (_state.value.downloadedBookIds.contains(book.id)) {
            showToast("《${book.title}》已下载到本地")
            return
        }
        val job = viewModelScope.launch {
            try {
                _state.update { it.copy(downloadingProgress = it.downloadingProgress + (book.id to 0.03f)) }
                val res = offlineManager.downloadBook(srv, uid, book.id, apiClient) { prog ->
                    if (myEpoch == sessionEpoch) {
                        _state.update { st ->
                            st.copy(downloadingProgress = st.downloadingProgress + (book.id to prog))
                        }
                    }
                }
                if (myEpoch != sessionEpoch) return@launch
                val latestDl = offlineManager.listDownloadedBookIds(srv, uid)
                if (myEpoch != sessionEpoch) return@launch
                _state.update { st ->
                    st.copy(
                        downloadedBookIds = latestDl,
                        downloadingProgress = st.downloadingProgress - book.id,
                    )
                }
                when (res) {
                    is ApiResult.Success -> showToast("《${book.title}》已下载，离线可随时阅读")
                    is ApiResult.Unauthorized -> handleUnauthorized(myEpoch)
                    is ApiResult.Error -> showToast(res.message)
                }
            } finally {
                downloadJobs.remove(book.id)
                if (myEpoch == sessionEpoch) {
                    _state.update { st ->
                        if (book.id in st.downloadingProgress) {
                            st.copy(downloadingProgress = st.downloadingProgress - book.id)
                        } else {
                            st
                        }
                    }
                }
            }
        }
        downloadJobs[book.id] = job
    }

    fun removeOfflineDownload(bookId: String, title: String = "") {
        val srv = _state.value.serverUrl
        val uid = _state.value.currentUserId
        if (uid.isBlank()) return
        viewModelScope.launch {
            offlineManager.deleteDownload(srv, uid, bookId)
            val latestDl = offlineManager.listDownloadedBookIds(srv, uid)
            _state.update { st ->
                val filteredLib = if (st.libFilter.downloadedOnly) st.libraryBooks.filter { it.id in latestDl } else st.libraryBooks
                st.copy(downloadedBookIds = latestDl, libraryBooks = filteredLib)
            }
            val label = if (title.isNotBlank()) "《$title》" else "该书"
            showToast("已移除 $label 本地下载，云端进度保留")
        }
    }

    fun removeAllOfflineDownloads() {
        val srv = _state.value.serverUrl
        val uid = _state.value.currentUserId
        if (uid.isBlank()) return
        viewModelScope.launch {
            offlineManager.deleteAllDownloads(srv, uid)
            _state.update { st ->
                val filteredLib = if (st.libFilter.downloadedOnly) emptyList() else st.libraryBooks
                st.copy(downloadedBookIds = emptySet(), libraryBooks = filteredLib)
            }
            showToast("已清空本地离线下载，云端进度与书库保留")
        }
    }

    fun onAppResume() {
        if (!_state.value.isLoggedIn) return
        val now = System.currentTimeMillis()
        if (now - lastResumeSyncAt < 2500L) return
        lastResumeSyncAt = now
        refreshDownloadedIds()
        if (!_state.value.reader.isOpen) {
            refreshAllLibrary()
            val epoch = sessionEpoch
            viewModelScope.launch {
                syncProfileFromServer(epoch, fallbackLocalOnOffline = false)
            }
        }
    }

    fun onAppPause() {
        if (_state.value.reader.isOpen) {
            val myEpoch = sessionEpoch
            viewModelScope.launch { flushPendingProgressNow(myEpoch) }
        }
    }

    fun refreshAllLibrary() {
        val myEpoch = sessionEpoch
        if (!_state.value.isLoggedIn) return
        viewModelScope.launch {
            val srv = _state.value.serverUrl
            val uid = _state.value.currentUserId
            val dlIds = offlineManager.listDownloadedBookIds(srv, uid)
            if (myEpoch != sessionEpoch) return@launch
            _state.update { it.copy(downloadedBookIds = dlIds) }

            when (val res = apiClient.getLibrary(sort = "recent")) {
                is ApiResult.Success -> {
                    if (myEpoch != sessionEpoch) return@launch
                    val localMap = syncPendingProgress(myEpoch, res.data.books)
                    if (myEpoch != sessionEpoch) return@launch
                    val mergedBooks = applyProgressOverlay(res.data.books, localMap)
                    val mergedCont = applyProgressOverlay(res.data.continueReading, localMap)
                    _state.update { st ->
                        val lf = st.libFilter
                        val isDefaultView = !lf.downloadedOnly && lf.status.isBlank() && lf.ext.isBlank() && lf.query.isBlank() && lf.collectionId.isBlank() && lf.sort == "recent"
                        st.copy(
                            homeBooks = mergedBooks,
                            continueReading = mergedCont,
                            collections = res.data.collections,
                            counts = res.data.counts,
                            libraryBooks = if (isDefaultView) mergedBooks else st.libraryBooks,
                        )
                    }
                    val lf = _state.value.libFilter
                    if (lf.downloadedOnly || lf.status.isNotBlank() || lf.ext.isNotBlank() || lf.query.isNotBlank() || lf.collectionId.isNotBlank() || lf.sort != "recent") {
                        loadFilteredLibrary()
                    }
                }
                ApiResult.Unauthorized -> handleUnauthorized(myEpoch)
                is ApiResult.Error -> {
                    if (myEpoch != sessionEpoch) return@launch
                    val localMap = sessionStore.getLocalProgressMap(srv, uid)
                    val offlineMetas = offlineManager.listOfflineMetas(srv, uid)
                    if (myEpoch != sessionEpoch) return@launch
                    if (offlineMetas.isNotEmpty()) {
                        val offlineBooks = applyProgressOverlay(offlineMetas.map { it.book }, localMap)
                        _state.update { st ->
                            st.copy(
                                homeBooks = if (st.homeBooks.isEmpty()) offlineBooks else applyProgressOverlay(st.homeBooks, localMap),
                                continueReading = if (st.continueReading.isEmpty()) offlineBooks.filter { it.status == "reading" } else applyProgressOverlay(st.continueReading, localMap),
                                libraryBooks = if (st.libFilter.downloadedOnly || st.libraryBooks.isEmpty()) offlineBooks else applyProgressOverlay(st.libraryBooks, localMap),
                            )
                        }
                    }
                }
            }
        }
    }

    fun loadFilteredLibrary() {
        val myEpoch = sessionEpoch
        if (!_state.value.isLoggedIn) return
        val f = _state.value.libFilter
        val srv = _state.value.serverUrl
        val uid = _state.value.currentUserId
        viewModelScope.launch {
            _state.update { it.copy(libraryLoading = true) }
            val dlIds = offlineManager.listDownloadedBookIds(srv, uid)
            if (myEpoch != sessionEpoch) return@launch
            _state.update { it.copy(downloadedBookIds = dlIds) }

            val reqStatus = if (f.downloadedOnly) "" else f.status
            val reqExt = if (f.downloadedOnly) "" else f.ext
            val reqCol = if (f.downloadedOnly) "" else f.collectionId
            when (val res = apiClient.getLibrary(reqStatus, reqExt, f.query, reqCol, f.sort)) {
                is ApiResult.Success -> {
                    if (myEpoch != sessionEpoch) return@launch
                    val localMap = syncPendingProgress(myEpoch, res.data.books)
                    if (myEpoch != sessionEpoch) return@launch
                    var list = applyProgressOverlay(res.data.books, localMap)
                    if (f.downloadedOnly) {
                        list = list.filter { it.id in dlIds }
                    }
                    _state.update {
                        it.copy(
                            libraryLoading = false,
                            libraryBooks = list,
                            collections = res.data.collections,
                            counts = res.data.counts,
                        )
                    }
                }
                ApiResult.Unauthorized -> handleUnauthorized(myEpoch)
                is ApiResult.Error -> {
                    if (myEpoch != sessionEpoch) return@launch
                    val localMap = sessionStore.getLocalProgressMap(srv, uid)
                    val offlineMetas = offlineManager.listOfflineMetas(srv, uid)
                    if (myEpoch != sessionEpoch) return@launch
                    if (offlineMetas.isNotEmpty()) {
                        val qLower = f.query.trim().lowercase()
                        var list = applyProgressOverlay(offlineMetas.map { it.book }, localMap)
                        if (qLower.isNotBlank()) {
                            list = list.filter { it.title.lowercase().contains(qLower) || it.author.lowercase().contains(qLower) }
                        }
                        list = when (f.sort) {
                            "title" -> list.sortedBy { it.title.lowercase() }
                            "author" -> list.sortedBy { it.author.lowercase() }
                            else -> list.sortedByDescending { max(it.lastReadAt, it.addedAt) }
                        }
                        _state.update { it.copy(libraryLoading = false, libraryBooks = list) }
                    } else {
                        _state.update { it.copy(libraryLoading = false) }
                        showToast(res.message)
                    }
                }
            }
        }
    }

    fun updateLibFilter(transform: (LibraryFilterState) -> LibraryFilterState, reload: Boolean = true) {
        _state.update { it.copy(libFilter = transform(it.libFilter)) }
        if (reload && _state.value.isLoggedIn) loadFilteredLibrary()
    }

    fun toggleBookSelection(bookId: String) {
        _state.update { st ->
            val cur = st.libFilter.selectedBookIds.toMutableSet()
            if (!cur.add(bookId)) cur.remove(bookId)
            st.copy(libFilter = st.libFilter.copy(selectedBookIds = cur))
        }
    }

    fun selectAllOrClear() {
        _state.update { st ->
            val allIds = st.libraryBooks.map { it.id }.toSet()
            val next = if (allIds.isNotEmpty() && st.libFilter.selectedBookIds.size == allIds.size) emptySet() else allIds
            st.copy(libFilter = st.libFilter.copy(selectedBookIds = next))
        }
    }

    fun uploadBookUri(filename: String, uri: Uri) {
        if (!_state.value.isLoggedIn) return
        val myEpoch = sessionEpoch
        viewModelScope.launch {
            showToast("正在上传《$filename》…")
            when (val res = apiClient.uploadBookUri(filename, uri)) {
                is ApiResult.Success -> {
                    if (myEpoch != sessionEpoch) return@launch
                    showToast("上传成功，已入库")
                    refreshAllLibrary()
                }
                is ApiResult.Error -> if (myEpoch == sessionEpoch) showToast(res.message)
                ApiResult.Unauthorized -> handleUnauthorized(myEpoch)
            }
        }
    }

    fun patchBookMeta(
        bookId: String,
        title: String? = null,
        wantToRead: Boolean? = null,
        hiddenFromContinue: Boolean? = null,
        status: String? = null,
        toastMsg: String? = null,
    ) {
        val myEpoch = sessionEpoch
        viewModelScope.launch {
            when (val res = apiClient.patchBook(bookId, title, wantToRead, hiddenFromContinue, status)) {
                is ApiResult.Success -> {
                    if (myEpoch != sessionEpoch) return@launch
                    if (toastMsg != null) showToast(toastMsg)
                    refreshAllLibrary()
                }
                is ApiResult.Error -> if (myEpoch == sessionEpoch) showToast(res.message)
                ApiResult.Unauthorized -> handleUnauthorized(myEpoch)
            }
        }
    }

    fun deleteBook(bookId: String) {
        val myEpoch = sessionEpoch
        val srv = _state.value.serverUrl
        val uid = _state.value.currentUserId
        viewModelScope.launch {
            when (val res = apiClient.deleteBook(bookId)) {
                is ApiResult.Success -> {
                    offlineManager.deleteDownload(srv, uid, bookId)
                    sessionStore.removeLocalProgress(srv, uid, bookId)
                    if (myEpoch != sessionEpoch) return@launch
                    val dlIds = offlineManager.listDownloadedBookIds(srv, uid)
                    if (myEpoch != sessionEpoch) return@launch
                    showToast("已从云书库移除")
                    _state.update { st ->
                        st.copy(
                            downloadedBookIds = dlIds,
                            searchItems = st.searchItems.map { if (it.inLibraryBookId == bookId) it.copy(inLibraryBookId = "") else it },
                        )
                    }
                    refreshAllLibrary()
                }
                is ApiResult.Error -> if (myEpoch == sessionEpoch) showToast(res.message)
                ApiResult.Unauthorized -> handleUnauthorized(myEpoch)
            }
        }
    }

    fun batchUpdateSelected(action: String, collectionId: String = "") {
        val ids = _state.value.libFilter.selectedBookIds.toList()
        if (ids.isEmpty()) return
        val myEpoch = sessionEpoch
        val srv = _state.value.serverUrl
        val uid = _state.value.currentUserId
        viewModelScope.launch {
            when (val res = apiClient.batchBooks(ids, action, collectionId)) {
                is ApiResult.Success -> {
                    if (action == "delete") {
                        ids.forEach { bid ->
                            offlineManager.deleteDownload(srv, uid, bid)
                            sessionStore.removeLocalProgress(srv, uid, bid)
                        }
                        if (myEpoch != sessionEpoch) return@launch
                        val dlIds = offlineManager.listDownloadedBookIds(srv, uid)
                        if (myEpoch != sessionEpoch) return@launch
                        _state.update { it.copy(downloadedBookIds = dlIds) }
                    }
                    if (myEpoch != sessionEpoch) return@launch
                    val label = when (action) {
                        "mark_finished" -> "已标记为已读完"
                        "delete" -> "已移除 ${ids.size} 本图书"
                        else -> "已添加到藏书"
                    }
                    showToast(label)
                    updateLibFilter({ it.copy(selectMode = false, selectedBookIds = emptySet()) }, reload = false)
                    refreshAllLibrary()
                }
                is ApiResult.Error -> if (myEpoch == sessionEpoch) showToast(res.message)
                ApiResult.Unauthorized -> handleUnauthorized(myEpoch)
            }
        }
    }

    fun createCollection(name: String, addBookId: String? = null, batchIds: List<String> = emptyList()) {
        val clean = name.trim()
        if (clean.isBlank()) return
        val myEpoch = sessionEpoch
        viewModelScope.launch {
            when (val res = apiClient.createCollection(clean)) {
                is ApiResult.Success -> {
                    if (myEpoch != sessionEpoch) return@launch
                    val col = res.data.collection
                    if (col != null && batchIds.isNotEmpty()) {
                        apiClient.batchBooks(batchIds, "add_collection", col.id)
                        if (myEpoch != sessionEpoch) return@launch
                        updateLibFilter({ it.copy(selectMode = false, selectedBookIds = emptySet()) }, reload = false)
                        showToast("已创建藏书「$clean」并加入 ${batchIds.size} 本")
                    } else if (col != null && !addBookId.isNullOrBlank()) {
                        apiClient.addBookToCollection(col.id, addBookId)
                        if (myEpoch != sessionEpoch) return@launch
                        showToast("已创建藏书「$clean」并加入")
                    } else {
                        showToast("藏书「$clean」已创建")
                    }
                    refreshAllLibrary()
                }
                is ApiResult.Error -> if (myEpoch == sessionEpoch) showToast(res.message)
                ApiResult.Unauthorized -> handleUnauthorized(myEpoch)
            }
        }
    }

    fun renameCollection(collectionId: String, newName: String) {
        val clean = newName.trim()
        if (clean.isBlank()) return
        val myEpoch = sessionEpoch
        viewModelScope.launch {
            when (val res = apiClient.renameCollection(collectionId, clean)) {
                is ApiResult.Success -> {
                    if (myEpoch != sessionEpoch) return@launch
                    if (_state.value.libFilter.collectionId == collectionId) {
                        updateLibFilter({ it.copy(title = clean) }, reload = false)
                    }
                    showToast("藏书名称已更新")
                    refreshAllLibrary()
                }
                is ApiResult.Error -> if (myEpoch == sessionEpoch) showToast(res.message)
                ApiResult.Unauthorized -> handleUnauthorized(myEpoch)
            }
        }
    }

    fun deleteCollection(collectionId: String) {
        val myEpoch = sessionEpoch
        viewModelScope.launch {
            when (val res = apiClient.deleteCollection(collectionId)) {
                is ApiResult.Success -> {
                    if (myEpoch != sessionEpoch) return@launch
                    if (_state.value.libFilter.collectionId == collectionId) {
                        updateLibFilter({ it.copy(collectionId = "", title = "书库", inCollectionsView = true) }, reload = false)
                    }
                    showToast("藏书已删除（图书仍在书库中）")
                    refreshAllLibrary()
                }
                is ApiResult.Error -> if (myEpoch == sessionEpoch) showToast(res.message)
                ApiResult.Unauthorized -> handleUnauthorized(myEpoch)
            }
        }
    }

    fun moveCollection(idx: Int, delta: Int) {
        val cols = _state.value.collections.toMutableList()
        val target = idx + delta
        if (idx !in cols.indices || target !in cols.indices) return
        val myEpoch = sessionEpoch
        val tmp = cols[idx]
        cols[idx] = cols[target]
        cols[target] = tmp
        _state.update { it.copy(collections = cols) }
        viewModelScope.launch {
            when (val res = apiClient.reorderCollections(cols.map { it.id })) {
                is ApiResult.Success -> {
                    if (myEpoch != sessionEpoch) return@launch
                    res.data.collections?.let { next -> _state.update { it.copy(collections = next) } }
                }
                is ApiResult.Error -> {
                    if (myEpoch != sessionEpoch) return@launch
                    showToast(res.message)
                    refreshAllLibrary()
                }
                ApiResult.Unauthorized -> handleUnauthorized(myEpoch)
            }
        }
    }

    fun toggleBookInCollection(collectionId: String, bookId: String, currentlyIn: Boolean) {
        val myEpoch = sessionEpoch
        viewModelScope.launch {
            val res = if (currentlyIn) {
                apiClient.removeBookFromCollection(collectionId, bookId)
            } else {
                apiClient.addBookToCollection(collectionId, bookId)
            }
            when (res) {
                is ApiResult.Success -> {
                    if (myEpoch != sessionEpoch) return@launch
                    showToast(if (currentlyIn) "已从藏书移出" else "已添加到藏书")
                    refreshAllLibrary()
                }
                is ApiResult.Error -> if (myEpoch == sessionEpoch) showToast(res.message)
                ApiResult.Unauthorized -> handleUnauthorized(myEpoch)
            }
        }
    }

    private fun pollUserJobsOnce(kickRetries: Int = 0) {
        val myEpoch = sessionEpoch
        jobPollJob?.cancel()
        if (!_state.value.isLoggedIn) return
        jobPollJob = viewModelScope.launch {
            var remaining = kickRetries
            while (myEpoch == sessionEpoch && _state.value.isLoggedIn) {
                when (val res = apiClient.getUserJobs()) {
                    is ApiResult.Success -> {
                        if (myEpoch != sessionEpoch) break
                        val prevActive = _state.value.userJobs.filter { it.status == "queued" || it.status == "running" }.map { it.id }.toSet()
                        val nextJobs = res.data.jobs
                        _state.update { it.copy(userJobs = nextJobs) }
                        var finishedLibraryJob = false
                        nextJobs.forEach { j ->
                            if (j.id in prevActive && j.status == "done" && j.mode == "library" && j.bookId.isNotBlank()) {
                                finishedLibraryJob = true
                                _state.update { st ->
                                    st.copy(searchItems = st.searchItems.map { if (it.id == j.ref) it.copy(inLibraryBookId = j.bookId) else it })
                                }
                                showToast("《${j.title.ifBlank { "图书" }}》已入库，点击即可阅读")
                            } else if (j.id in prevActive && j.status == "error") {
                                showToast(j.error.ifBlank { "获取失败" })
                            }
                        }
                        if (finishedLibraryJob) refreshAllLibrary()
                        val hasActive = nextJobs.any { it.status == "queued" || it.status == "running" }
                        if (!hasActive && remaining <= 0) break
                        if (!hasActive) remaining -= 1
                    }
                    ApiResult.Unauthorized -> {
                        handleUnauthorized(myEpoch)
                        break
                    }
                    is ApiResult.Error -> {
                        if (remaining <= 0) break
                        remaining -= 1
                    }
                }
                delay(2200)
            }
        }
    }

    // ==================== Reading Goal & Stats ====================
    fun setDailyReadingGoal(targetMins: Int) {
        val clean = targetMins.coerceIn(5, 480)
        val cur = _state.value.readingGoal
        val next = cur.copy(targetMins = clean)
        val summary = buildGoalSummary(next)
        val withBest = next.copy(bestStreak = max(next.bestStreak, summary.bestStreak))
        _state.update { it.copy(readingGoal = withBest, goalSummary = buildGoalSummary(withBest)) }
        persistGoalToStoreAndServer(withBest, immediate = true)
        showToast("每日阅读目标已设为 $clean 分钟")
    }

    fun recordReadingSeconds(deltaSec: Int) {
        if (deltaSec <= 0 || !_state.value.isLoggedIn) return
        val today = LocalDate.now().format(dateFmt)
        val cur = _state.value.readingGoal
        val nextHist = cur.history.toMutableMap()
        nextHist[today] = (nextHist[today] ?: 0) + deltaSec
        val pruned = nextHist.entries.sortedBy { it.key }.takeLast(90).associate { it.key to it.value }
        val preliminary = cur.copy(history = pruned)
        val summary = buildGoalSummary(preliminary)
        val updated = preliminary.copy(bestStreak = max(cur.bestStreak, summary.bestStreak))
        _state.update { it.copy(readingGoal = updated, goalSummary = buildGoalSummary(updated)) }
        persistGoalToStoreAndServer(updated, immediate = false)
    }

    private fun persistGoalToStoreAndServer(goal: ReadingGoalData, immediate: Boolean) {
        val myEpoch = sessionEpoch
        val srv = _state.value.serverUrl
        val uid = _state.value.currentUserId
        if (uid.isBlank()) return
        goalSyncJob?.cancel()
        goalSyncJob = viewModelScope.launch {
            sessionStore.setReadingGoal(srv, uid, goal)
            if (!immediate) delay(1500)
            if (myEpoch == sessionEpoch && _state.value.isLoggedIn && _state.value.currentUserId == uid) {
                apiClient.updateProfile(readingGoal = goal)
            }
        }
    }

    private fun mergeGoals(a: ReadingGoalData, b: ReadingGoalData): ReadingGoalData {
        val merged = mutableMapOf<String, Int>()
        a.history.forEach { (k, v) -> merged[k] = max(merged[k] ?: 0, v) }
        b.history.forEach { (k, v) -> merged[k] = max(merged[k] ?: 0, v) }
        val pruned = merged.entries.sortedBy { it.key }.takeLast(90).associate { it.key to it.value }
        val target = if (b.targetMins in 5..480) b.targetMins else a.targetMins.coerceIn(5, 480)
        return ReadingGoalData(targetMins = target, history = pruned, bestStreak = max(a.bestStreak, b.bestStreak))
    }

    private fun buildGoalSummary(goal: ReadingGoalData): GoalSummaryUi {
        val now = LocalDate.now()
        val todayKey = now.format(dateFmt)
        val todaySecs = goal.history[todayKey] ?: 0
        val targetMins = goal.targetMins.coerceIn(5, 480)
        val targetSecs = targetMins * 60
        val ratio = (todaySecs.toFloat() / targetSecs.toFloat()).coerceIn(0f, 1f)

        val dowSundayZero = if (now.dayOfWeek == DayOfWeek.SUNDAY) 0 else now.dayOfWeek.value
        val labels = listOf("周日", "周一", "周二", "周三", "周四", "周五", "周六")
        val weekDays = labels.mapIndexed { idx, label ->
            val d = now.plusDays((idx - dowSundayZero).toLong())
            val key = d.format(dateFmt)
            val secs = goal.history[key] ?: 0
            StreakDayUi(
                label = label,
                dateKey = key,
                minutes = secs / 60,
                metGoal = !d.isAfter(now) && secs >= targetSecs,
                isToday = d == now,
                isFuture = d.isAfter(now),
            )
        }
        val todayMet = todaySecs >= targetSecs
        var streak = 0
        var checkDay = if (todayMet) now else now.minusDays(1)
        for (i in 0 until 90) {
            val key = checkDay.format(dateFmt)
            if ((goal.history[key] ?: 0) >= targetSecs) {
                streak += 1
                checkDay = checkDay.minusDays(1)
            } else {
                break
            }
        }
        val best = max(goal.bestStreak, streak)
        return GoalSummaryUi(
            todaySeconds = todaySecs,
            todayMinutes = todaySecs / 60,
            targetMins = targetMins,
            ratio = ratio,
            currentStreak = streak,
            bestStreak = best,
            weekDays = weekDays,
        )
    }

    // ==================== Reader ====================
    fun openBook(bookId: String) {
        if (!_state.value.isLoggedIn) return
        val myEpoch = sessionEpoch
        val srv = _state.value.serverUrl
        val uid = _state.value.currentUserId
        if (uid.isBlank()) return
        currentBookBaseServerTs = 0.0
        viewModelScope.launch {
            _state.update {
                it.copy(
                    reader = ReaderUiState(isOpen = true, bookId = bookId, loading = true),
                )
            }
            val localRec = sessionStore.getLocalProgressMap(srv, uid)[bookId]
            val isOfflineReady = offlineManager.isDownloaded(srv, uid, bookId)
            if (myEpoch != sessionEpoch || _state.value.reader.bookId != bookId) return@launch

            val meta: ReaderMetaResp
            val resolvedProg: BookProgress?
            when (val res = apiClient.getReaderMeta(bookId)) {
                is ApiResult.Success -> {
                    if (myEpoch != sessionEpoch || _state.value.reader.bookId != bookId) return@launch
                    val fetched = res.data
                    val srvProg = fetched.book.progress
                    val srvTs = srvProg?.updatedAt ?: 0.0
                    currentBookBaseServerTs = srvTs
                    val localWins = localRec != null && !localRec.synced && localRec.updatedAt > srvTs &&
                        (localRec.baseServerUpdatedAt <= 0.0 || srvTs <= localRec.baseServerUpdatedAt + 0.5)
                    if (localWins && localRec != null) {
                        resolvedProg = BookProgress(
                            chapterIdx = localRec.chapterIdx,
                            chapterTitle = localRec.chapterTitle,
                            scrollRatio = localRec.scrollRatio,
                            percent = localRec.percent,
                            updatedAt = localRec.updatedAt,
                        )
                        when (val sRes = apiClient.saveProgress(bookId, localRec.chapterIdx, localRec.chapterTitle, localRec.scrollRatio, localRec.percent)) {
                            is ApiResult.Success -> {
                                val nextTs = sRes.data.progress?.updatedAt ?: localRec.updatedAt
                                currentBookBaseServerTs = nextTs
                                sessionStore.markProgressSynced(srv, uid, bookId, nextTs)
                            }
                            ApiResult.Unauthorized -> {
                                handleUnauthorized(myEpoch)
                                return@launch
                            }
                            else -> Unit
                        }
                    } else {
                        resolvedProg = srvProg
                        if (localRec != null && srvProg != null && srvTs > 0.0) {
                            sessionStore.markProgressSynced(srv, uid, bookId, srvTs)
                        }
                    }
                    if (myEpoch != sessionEpoch || _state.value.reader.bookId != bookId) return@launch
                    meta = if (resolvedProg != null) fetched.copy(book = fetched.book.copy(progress = resolvedProg)) else fetched
                    if (isOfflineReady) {
                        offlineManager.saveOfflineMeta(srv, uid, bookId, meta)
                    }
                }
                ApiResult.Unauthorized -> {
                    handleUnauthorized(myEpoch)
                    return@launch
                }
                is ApiResult.Error -> {
                    if (myEpoch != sessionEpoch || _state.value.reader.bookId != bookId) return@launch
                    if (isOfflineReady) {
                        val offMeta = offlineManager.getOfflineMeta(srv, uid, bookId)
                        if (myEpoch != sessionEpoch || _state.value.reader.bookId != bookId) return@launch
                        if (offMeta == null) {
                            _state.update { it.copy(reader = it.reader.copy(loading = false, error = "本地离线副本不完整，请重新下载")) }
                            return@launch
                        }
                        val srvTs = offMeta.book.progress?.updatedAt ?: 0.0
                        currentBookBaseServerTs = srvTs
                        resolvedProg = if (localRec != null && localRec.updatedAt > srvTs) {
                            BookProgress(
                                chapterIdx = localRec.chapterIdx,
                                chapterTitle = localRec.chapterTitle,
                                scrollRatio = localRec.scrollRatio,
                                percent = localRec.percent,
                                updatedAt = localRec.updatedAt,
                            )
                        } else {
                            offMeta.book.progress
                        }
                        meta = if (resolvedProg != null) offMeta.copy(book = offMeta.book.copy(progress = resolvedProg)) else offMeta
                        showToast("离线模式：已从本地副本打开，联网后自动同步进度")
                    } else {
                        _state.update {
                            it.copy(
                                reader = it.reader.copy(
                                    loading = false,
                                    error = if (res.message.contains("无法连接") || res.message.contains("timeout", true)) {
                                        "当前离线且未下载本地副本，请联网后点击云朵图标下载"
                                    } else {
                                        res.message
                                    },
                                ),
                            )
                        }
                        return@launch
                    }
                }
            }

            if (myEpoch != sessionEpoch || _state.value.reader.bookId != bookId) return@launch
            val ext = meta.book.ext.trim().lowercase()
            val prog = meta.book.progress
            if (meta.renderMode == "pdf" || ext == "pdf") {
                val offPdf = offlineManager.getOfflinePdfFile(srv, uid, bookId)
                if (myEpoch != sessionEpoch || _state.value.reader.bookId != bookId) return@launch
                if (offPdf != null) {
                    val startPage = max(0, prog?.chapterIdx ?: 0)
                    _state.update {
                        it.copy(
                            reader = it.reader.copy(
                                loading = false,
                                meta = meta,
                                pdfFile = offPdf,
                                pdfPageIdx = startPage,
                            ),
                        )
                    }
                } else {
                    when (val pdfRes = apiClient.downloadBookFileToCache(bookId, "pdf", uid)) {
                        is ApiResult.Success -> {
                            if (myEpoch != sessionEpoch || _state.value.reader.bookId != bookId) return@launch
                            val startPage = max(0, prog?.chapterIdx ?: 0)
                            _state.update {
                                it.copy(
                                    reader = it.reader.copy(
                                        loading = false,
                                        meta = meta,
                                        pdfFile = pdfRes.data,
                                        pdfPageIdx = startPage,
                                    ),
                                )
                            }
                        }
                        is ApiResult.Error -> {
                            if (myEpoch == sessionEpoch && _state.value.reader.bookId == bookId) {
                                _state.update { it.copy(reader = it.reader.copy(loading = false, error = pdfRes.message)) }
                            }
                        }
                        ApiResult.Unauthorized -> handleUnauthorized(myEpoch)
                    }
                }
            } else if (meta.renderMode == "flow") {
                val chIdx = max(0, prog?.chapterIdx ?: 0)
                val sr = prog?.scrollRatio ?: 0.0
                _state.update {
                    it.copy(reader = it.reader.copy(meta = meta, currentChapterIdx = chIdx, scrollRatio = sr))
                }
                loadChapter(chIdx, restoreScroll = sr, persistProgress = false)
            } else {
                val reason = meta.unsupportedReason.ifBlank { "暂不支持在线排版该格式（.${meta.book.ext}）" }
                _state.update { it.copy(reader = it.reader.copy(loading = false, meta = meta, error = reason)) }
            }
        }
    }

    private val chapterCacheLock = Any()
    private val chapterCache = object : LinkedHashMap<String, ChapterResp>(24, 0.75f, true) {
        override fun removeEldestEntry(eldest: MutableMap.MutableEntry<String, ChapterResp>?): Boolean = size > 18
    }
    private var prefetchJob: Job? = null

    private fun chapterCacheKey(srv: String, uid: String, bid: String, idx: Int) = "$srv|$uid|$bid|$idx"

    private fun prefetchAdjacentChapters(myEpoch: Int, srv: String, uid: String, bid: String, currentIdx: Int, totalChapters: Int) {
        prefetchJob?.cancel()
        prefetchJob = viewModelScope.launch(Dispatchers.IO) {
            for (idx in listOf(currentIdx + 1, currentIdx - 1, currentIdx + 2)) {
                if (idx !in 0 until totalChapters) continue
                if (myEpoch != sessionEpoch || _state.value.reader.bookId != bid) return@launch
                val key = chapterCacheKey(srv, uid, bid, idx)
                if (synchronized(chapterCacheLock) { chapterCache.containsKey(key) }) continue
                val offlineCh = offlineManager.getOfflineChapter(srv, uid, bid, idx)
                val ch: ChapterResp? = if (offlineCh != null && offlineCh.ok) offlineCh else {
                    when (val res = apiClient.getChapter(bid, idx, uid)) {
                        is ApiResult.Success -> res.data
                        else -> null
                    }
                }
                if (ch != null && myEpoch == sessionEpoch) {
                    synchronized(chapterCacheLock) { chapterCache[key] = ch }
                }
            }
        }
    }

    fun closeReader() {
        prefetchJob?.cancel()
        synchronized(chapterCacheLock) { chapterCache.clear() }
        val myEpoch = sessionEpoch
        viewModelScope.launch {
            flushPendingProgressNow(myEpoch)
            if (myEpoch != sessionEpoch) return@launch
            currentBookBaseServerTs = 0.0
            _state.update { it.copy(reader = ReaderUiState()) }
            refreshAllLibrary()
        }
    }

    fun loadChapter(chapterIdx: Int, restoreScroll: Double = 0.0, persistProgress: Boolean = false, turnDirection: Int = 0) {
        val myEpoch = sessionEpoch
        val bid = _state.value.reader.bookId
        if (bid.isBlank()) return
        val srv = _state.value.serverUrl
        val uid = _state.value.currentUserId
        if (uid.isBlank()) return
        val cached = synchronized(chapterCacheLock) { chapterCache[chapterCacheKey(srv, uid, bid, chapterIdx)] }
        if (cached != null) {
            val totalCh = maxOf(
                cached.totalChapters,
                _state.value.reader.meta?.toc?.size ?: 1,
                _state.value.reader.meta?.book?.chapterCount ?: 1,
                1,
            )
            restoredScrollTarget = cached.index to restoreScroll
            _state.update { st ->
                st.copy(
                    reader = st.reader.copy(
                        loading = false,
                        currentChapterIdx = cached.index,
                        currentChapter = cached,
                        scrollRatio = restoreScroll,
                        chapterTurnDirection = turnDirection,
                        navNonce = st.reader.navNonce + 1,
                    ),
                )
            }
            prefetchAdjacentChapters(myEpoch, srv, uid, bid, cached.index, totalCh)
            if (persistProgress) {
                val pct = min(100.0, max(0.0, ((cached.index + restoreScroll) / totalCh.toDouble()) * 100.0))
                saveReaderProgress(cached.index, cached.title, restoreScroll, pct, immediate = true)
            }
            return
        }
        viewModelScope.launch {
            _state.update { it.copy(reader = it.reader.copy(loading = true, error = "")) }
            val offlineCh = offlineManager.getOfflineChapter(srv, uid, bid, chapterIdx)
            val res: ApiResult<ChapterResp> = if (offlineCh != null && offlineCh.ok) {
                ApiResult.Success(offlineCh)
            } else {
                apiClient.getChapter(bid, chapterIdx, uid)
            }
            if (myEpoch != sessionEpoch || _state.value.reader.bookId != bid) return@launch
            when (res) {
                is ApiResult.Success -> {
                    restoredScrollTarget = res.data.index to restoreScroll
                    _state.update { st ->
                        val curMeta = st.reader.meta
                        val patchedMeta = if (curMeta != null && curMeta.book.id == bid && res.data.title.isNotBlank()) {
                            var changed = false
                            val nextToc = curMeta.toc.map { item ->
                                if (item.index == res.data.index && (item.title.isBlank() || Regex("^第 \\d+ 节$").matches(item.title)) && item.title != res.data.title) {
                                    changed = true
                                    item.copy(title = res.data.title)
                                } else {
                                    item
                                }
                            }
                            if (changed) curMeta.copy(toc = nextToc) else curMeta
                        } else {
                            curMeta
                        }
                        st.copy(
                            reader = st.reader.copy(
                                loading = false,
                                meta = patchedMeta,
                                currentChapterIdx = res.data.index,
                                currentChapter = res.data,
                                scrollRatio = restoreScroll,
                                chapterTurnDirection = turnDirection,
                                navNonce = st.reader.navNonce + 1,
                            ),
                        )
                    }
                    synchronized(chapterCacheLock) { chapterCache[chapterCacheKey(srv, uid, bid, res.data.index)] = res.data }
                    val totalChForPrefetch = maxOf(
                        res.data.totalChapters,
                        _state.value.reader.meta?.toc?.size ?: 1,
                        _state.value.reader.meta?.book?.chapterCount ?: 1,
                        1,
                    )
                    prefetchAdjacentChapters(myEpoch, srv, uid, bid, res.data.index, totalChForPrefetch)
                    if (persistProgress) {
                        val totalCh = maxOf(
                            res.data.totalChapters,
                            _state.value.reader.meta?.toc?.size ?: 1,
                            _state.value.reader.meta?.book?.chapterCount ?: 1,
                            1,
                        )
                        val pct = min(100.0, max(0.0, ((res.data.index + restoreScroll) / totalCh.toDouble()) * 100.0))
                        saveReaderProgress(res.data.index, res.data.title, restoreScroll, pct, immediate = true)
                    }
                }
                is ApiResult.Error -> _state.update { it.copy(reader = it.reader.copy(loading = false, error = res.message)) }
                ApiResult.Unauthorized -> handleUnauthorized(myEpoch)
            }
        }
    }

    fun updateFlowPageStats(pageIdx: Int, totalPages: Int, scrollRatio: Double) {
        val r = _state.value.reader
        val ch = r.currentChapter ?: return
        val target = restoredScrollTarget
        if (target != null && target.first == ch.index) {
            restoredScrollTarget = null
            _state.update {
                it.copy(reader = it.reader.copy(currentPageInChapter = pageIdx, totalPagesInChapter = max(1, totalPages)))
            }
            if (abs(scrollRatio - target.second) <= 0.04) {
                return
            }
        }
        val totalCh = maxOf(
            ch.totalChapters,
            r.meta?.toc?.size ?: 1,
            r.meta?.book?.chapterCount ?: 1,
            1,
        )
        val pct = min(100.0, max(0.0, ((ch.index + scrollRatio) / totalCh.toDouble()) * 100.0))
        _state.update {
            it.copy(reader = it.reader.copy(currentPageInChapter = pageIdx, totalPagesInChapter = max(1, totalPages), scrollRatio = scrollRatio))
        }
        saveReaderProgress(ch.index, ch.title, scrollRatio, pct, immediate = false)
    }

    fun updatePdfProgress(pageIdx: Int, pageCount: Int, persist: Boolean = true) {
        val total = max(1, pageCount)
        _state.update { it.copy(reader = it.reader.copy(pdfPageIdx = pageIdx, pdfPageCount = total)) }
        if (!persist) return
        val pct = min(100.0, max(0.0, ((pageIdx + 1).toDouble() / total.toDouble()) * 100.0))
        saveReaderProgress(pageIdx, "第 ${pageIdx + 1} 页", 0.0, pct, immediate = false)
    }

    private fun saveReaderProgress(
        chIdx: Int,
        chTitle: String,
        scrollRatio: Double,
        percent: Double,
        immediate: Boolean = false,
    ) {
        val bid = _state.value.reader.bookId
        if (bid.isBlank() || !_state.value.isLoggedIn) return
        val myEpoch = sessionEpoch
        val srv = _state.value.serverUrl
        val uid = _state.value.currentUserId
        if (uid.isBlank()) return
        val nowSec = System.currentTimeMillis() / 1000.0
        val record = LocalProgressRecord(
            bookId = bid,
            chapterIdx = chIdx,
            chapterTitle = chTitle,
            scrollRatio = scrollRatio,
            percent = percent,
            updatedAt = nowSec,
            synced = false,
            baseServerUpdatedAt = currentBookBaseServerTs,
        )
        pendingProgressToFlush = record

        val progObj = BookProgress(
            chapterIdx = chIdx,
            chapterTitle = chTitle,
            scrollRatio = scrollRatio,
            percent = percent,
            updatedAt = nowSec,
        )
        val nextStatus = if (percent >= 98.5) "finished" else "reading"
        _state.update { st ->
            fun patchList(list: List<BookItem>): List<BookItem> = list.map { b ->
                if (b.id == bid) b.copy(status = nextStatus, lastReadAt = nowSec, progress = progObj) else b
            }
            st.copy(
                homeBooks = patchList(st.homeBooks),
                continueReading = patchList(st.continueReading),
                libraryBooks = patchList(st.libraryBooks),
                reader = st.reader.copy(
                    meta = st.reader.meta?.let { m ->
                        if (m.book.id == bid) m.copy(book = m.book.copy(progress = progObj)) else m
                    },
                ),
            )
        }

        progressSaveJob?.cancel()
        progressSaveJob = viewModelScope.launch {
            sessionStore.upsertLocalProgress(srv, uid, record)
            if (!immediate) delay(650L)
            flushPendingProgressNow(myEpoch)
        }
    }

    private suspend fun flushPendingProgressNow(expectedEpoch: Int = sessionEpoch) {
        val rec = pendingProgressToFlush ?: return
        if (expectedEpoch != sessionEpoch) return
        val srv = _state.value.serverUrl
        val uid = _state.value.currentUserId
        if (uid.isBlank() || !_state.value.isLoggedIn) return
        val self = currentCoroutineContext()[Job]
        if (progressSaveJob !== self) {
            progressSaveJob?.cancel()
            progressSaveJob = null
        }
        try {
            when (val res = apiClient.saveProgress(rec.bookId, rec.chapterIdx, rec.chapterTitle, rec.scrollRatio, rec.percent)) {
                is ApiResult.Success -> {
                    if (expectedEpoch != sessionEpoch) return
                    if (pendingProgressToFlush?.updatedAt == rec.updatedAt && pendingProgressToFlush?.bookId == rec.bookId) {
                        pendingProgressToFlush = null
                    }
                    val srvTs = res.data.progress?.updatedAt ?: rec.updatedAt
                    currentBookBaseServerTs = max(currentBookBaseServerTs, srvTs)
                    sessionStore.markProgressSynced(srv, uid, rec.bookId, srvTs)
                }
                ApiResult.Unauthorized -> handleUnauthorized(expectedEpoch)
                else -> Unit
            }
        } finally {
            if (progressSaveJob === self) {
                progressSaveJob = null
            }
        }
    }

    fun searchInBook(q: String) {
        val myEpoch = sessionEpoch
        val bid = _state.value.reader.bookId
        val clean = q.trim()
        if (bid.isBlank() || clean.isBlank()) {
            _state.update { it.copy(reader = it.reader.copy(searchHits = emptyList(), searchLoading = false)) }
            return
        }
        viewModelScope.launch {
            _state.update { it.copy(reader = it.reader.copy(searchLoading = true)) }
            when (val res = apiClient.searchInBook(bid, clean)) {
                is ApiResult.Success -> {
                    if (myEpoch != sessionEpoch || _state.value.reader.bookId != bid) return@launch
                    _state.update {
                        it.copy(reader = it.reader.copy(searchHits = res.data.hits, searchLoading = false))
                    }
                }
                ApiResult.Unauthorized -> handleUnauthorized(myEpoch)
                else -> {
                    if (myEpoch == sessionEpoch && _state.value.reader.bookId == bid) {
                        _state.update { it.copy(reader = it.reader.copy(searchLoading = false)) }
                    }
                }
            }
        }
    }

    fun addCurrentBookmark(excerpt: String = "") {
        val myEpoch = sessionEpoch
        val r = _state.value.reader
        val meta = r.meta ?: return
        val bid = r.bookId
        val isPdf = meta.renderMode == "pdf" || meta.book.ext.equals("pdf", ignoreCase = true)
        val chIdx = if (isPdf) r.pdfPageIdx else r.currentChapterIdx
        val chTitle = if (isPdf) "第 ${r.pdfPageIdx + 1} 页" else (r.currentChapter?.title ?: "第 ${chIdx + 1} 章")
        viewModelScope.launch {
            when (val res = apiClient.addBookmark(bid, chIdx, chTitle, r.scrollRatio, excerpt)) {
                is ApiResult.Success -> {
                    if (myEpoch != sessionEpoch || _state.value.reader.bookId != bid) return@launch
                    val bm = res.data.bookmark ?: return@launch
                    _state.update { st ->
                        val curMeta = st.reader.meta ?: return@update st
                        st.copy(reader = st.reader.copy(meta = curMeta.copy(bookmarks = listOf(bm) + curMeta.bookmarks)))
                    }
                    showToast("已添加书签")
                }
                is ApiResult.Error -> if (myEpoch == sessionEpoch) showToast(res.message)
                ApiResult.Unauthorized -> handleUnauthorized(myEpoch)
            }
        }
    }

    fun deleteBookmark(bookmarkId: String) {
        val myEpoch = sessionEpoch
        val bid = _state.value.reader.bookId
        if (bid.isBlank()) return
        viewModelScope.launch {
            when (apiClient.deleteBookmark(bid, bookmarkId)) {
                is ApiResult.Success -> {
                    if (myEpoch != sessionEpoch || _state.value.reader.bookId != bid) return@launch
                    _state.update { st ->
                        val curMeta = st.reader.meta ?: return@update st
                        st.copy(reader = st.reader.copy(meta = curMeta.copy(bookmarks = curMeta.bookmarks.filter { it.id != bookmarkId })))
                    }
                }
                ApiResult.Unauthorized -> handleUnauthorized(myEpoch)
                else -> Unit
            }
        }
    }

    fun addAnnotation(quote: String, color: String = "sky", note: String = "") {
        val myEpoch = sessionEpoch
        val r = _state.value.reader
        val bid = r.bookId
        val chTitle = r.currentChapter?.title ?: "第 ${r.currentChapterIdx + 1} 章"
        viewModelScope.launch {
            when (val res = apiClient.addAnnotation(bid, r.currentChapterIdx, chTitle, quote, color, note)) {
                is ApiResult.Success -> {
                    if (myEpoch != sessionEpoch || _state.value.reader.bookId != bid) return@launch
                    val ann = res.data.annotation ?: return@launch
                    _state.update { st ->
                        val curMeta = st.reader.meta ?: return@update st
                        st.copy(reader = st.reader.copy(meta = curMeta.copy(annotations = curMeta.annotations + ann)))
                    }
                    showToast("已保存笔记批注")
                }
                is ApiResult.Error -> if (myEpoch == sessionEpoch) showToast(res.message)
                ApiResult.Unauthorized -> handleUnauthorized(myEpoch)
            }
        }
    }

    fun deleteAnnotation(annId: String) {
        val myEpoch = sessionEpoch
        val bid = _state.value.reader.bookId
        if (bid.isBlank()) return
        viewModelScope.launch {
            when (apiClient.deleteAnnotation(bid, annId)) {
                is ApiResult.Success -> {
                    if (myEpoch != sessionEpoch || _state.value.reader.bookId != bid) return@launch
                    _state.update { st ->
                        val curMeta = st.reader.meta ?: return@update st
                        st.copy(reader = st.reader.copy(meta = curMeta.copy(annotations = curMeta.annotations.filter { it.id != annId })))
                    }
                }
                ApiResult.Unauthorized -> handleUnauthorized(myEpoch)
                else -> Unit
            }
        }
    }

    fun updateReaderPrefs(transform: (ReaderPrefs) -> ReaderPrefs) {
        val next = transform(_state.value.readerPrefs)
        _state.update { it.copy(readerPrefs = next) }
        viewModelScope.launch { sessionStore.setReaderPrefs(next) }
    }

    fun checkAppUpdate(manual: Boolean) {
        val myEpoch = sessionEpoch
        if (!_state.value.isLoggedIn) return
        if (_state.value.appUpdateChecking && !manual) return
        viewModelScope.launch {
            _state.update { it.copy(appUpdateChecking = true, appUpdateError = "") }
            when (val res = apiClient.getLatestAppRelease()) {
                is ApiResult.Success -> {
                    if (myEpoch != sessionEpoch) return@launch
                    val info = res.data
                    val hasNew = info.available && info.versionCode > BuildConfig.VERSION_CODE
                    _state.update {
                        it.copy(
                            appUpdateInfo = info,
                            appUpdateChecking = false,
                            appUpdateError = "",
                        )
                    }
                    if (manual) {
                        if (hasNew) {
                            showToast("发现新版本 v${info.versionName}")
                        } else {
                            showToast("当前已是最新版本 (v${BuildConfig.VERSION_NAME})")
                        }
                    }
                }
                ApiResult.Unauthorized -> {
                    _state.update { it.copy(appUpdateChecking = false) }
                    handleUnauthorized(myEpoch)
                }
                is ApiResult.Error -> {
                    if (myEpoch != sessionEpoch) return@launch
                    val msg = if (res.code == 404) "服务端暂未开启客户端更新" else res.message
                    _state.update {
                        it.copy(
                            appUpdateChecking = false,
                            appUpdateError = if (manual) msg else "",
                        )
                    }
                    if (manual) showToast(msg)
                }
            }
        }
    }

    fun downloadAndInstallAppUpdate() {
        val myEpoch = sessionEpoch
        if (!_state.value.isLoggedIn || _state.value.appUpdateDownloading) return
        val info = _state.value.appUpdateInfo ?: return
        if (!info.available || info.versionCode <= BuildConfig.VERSION_CODE) {
            showToast("当前已是最新版本")
            return
        }
        appUpdateJob?.cancel()
        appUpdateJob = viewModelScope.launch {
            _state.update {
                it.copy(
                    appUpdateDownloading = true,
                    appUpdateProgress = 0.01f,
                    appUpdateDownloadedBytes = 0L,
                    appUpdateTotalBytes = info.size.coerceAtLeast(0L),
                    appUpdateError = "",
                )
            }
            val cacheDir = File(getApplication<Application>().cacheDir, "apk_updates")
            cacheDir.mkdirs()
            val target = File(cacheDir, "cloudbooks-v${info.versionCode}.apk")
            when (val res = apiClient.downloadApkRelease(target, info.sha256, info.size) { p, downloaded, total ->
                if (myEpoch == sessionEpoch) {
                    _state.update { st ->
                        st.copy(
                            appUpdateProgress = p,
                            appUpdateDownloadedBytes = downloaded,
                            appUpdateTotalBytes = if (total > 0L) total else st.appUpdateTotalBytes,
                        )
                    }
                }
            }) {
                is ApiResult.Success -> {
                    if (myEpoch != sessionEpoch) return@launch
                    val finalBytes = target.length().takeIf { it > 0L } ?: info.size.coerceAtLeast(0L)
                    _state.update {
                        it.copy(
                            appUpdateDownloading = false,
                            appUpdateProgress = 1f,
                            appUpdateDownloadedBytes = finalBytes,
                            appUpdateTotalBytes = finalBytes,
                            appUpdateError = "",
                            pendingInstallApkPath = target.absolutePath,
                        )
                    }
                }
                ApiResult.Unauthorized -> {
                    if (myEpoch == sessionEpoch) {
                        _state.update {
                            it.copy(
                                appUpdateDownloading = false,
                                appUpdateDownloadedBytes = 0L,
                                appUpdateTotalBytes = 0L,
                            )
                        }
                    }
                    handleUnauthorized(myEpoch)
                }
                is ApiResult.Error -> {
                    if (myEpoch != sessionEpoch) return@launch
                    _state.update {
                        it.copy(
                            appUpdateDownloading = false,
                            appUpdateProgress = 0f,
                            appUpdateDownloadedBytes = 0L,
                            appUpdateTotalBytes = 0L,
                            appUpdateError = res.message,
                        )
                    }
                    showToast(res.message)
                }
            }
        }
    }

    fun consumePendingInstallApk() {
        _state.update { it.copy(pendingInstallApkPath = null) }
    }
}
