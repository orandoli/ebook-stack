package com.ebookstack.books

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.ebookstack.books.data.*
import kotlinx.coroutines.Job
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
    val reader: ReaderUiState = ReaderUiState(),
    val showAccountSheet: Boolean = false,
    val showLoginDialog: Boolean = false,
    val loginError: String = "",
    val loginBusy: Boolean = false,
    val showPasswordDialog: Boolean = false,
    val showGoalDialog: Boolean = false,
    val toastMessage: String? = null,
) {
    val isLoggedIn: Boolean
        get() = authMe?.authenticated == true && authMe.user != null

    val currentUserId: String
        get() = authMe?.user?.id.orEmpty()
}

class MainViewModel(application: Application) : AndroidViewModel(application) {
    private val sessionStore = SessionStore(application)
    val apiClient = ZwebApiClient(application, sessionStore)

    private val _state = MutableStateFlow(AppUiState())
    val state: StateFlow<AppUiState> = _state.asStateFlow()

    private var sessionEpoch = 0
    private var jobPollJob: Job? = null
    private var goalSyncJob: Job? = null
    private var searchDebounceJob: Job? = null
    private var pendingPostLoginAction: (() -> Unit)? = null
    private var lastToastTime = 0L

    private val dateFmt = DateTimeFormatter.ofPattern("yyyy-MM-dd")

    init {
        viewModelScope.launch {
            val serverUrl = sessionStore.getServerUrl()
            val dark = sessionStore.getDarkTheme()
            val rPrefs = sessionStore.getReaderPrefs()
            val guestHist = sessionStore.getSearchHistory(serverUrl, "guest")
            _state.update {
                it.copy(
                    serverUrl = serverUrl,
                    isDarkTheme = dark,
                    readerPrefs = rPrefs,
                    searchHistory = guestHist,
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
        } else if (tab == BooksTab.SEARCH && _state.value.sources.isEmpty()) {
            loadSources()
        }
    }

    fun openAccountSheet() {
        _state.update { it.copy(showAccountSheet = true) }
    }

    fun closeAccountSheet() {
        _state.update { it.copy(showAccountSheet = false) }
    }

    fun openLoginDialog(reason: String? = null, onAfterLogin: (() -> Unit)? = null) {
        pendingPostLoginAction = onAfterLogin
        if (!reason.isNullOrBlank()) showToast(reason)
        _state.update { it.copy(showLoginDialog = true, loginError = "", loginBusy = false) }
    }

    fun dismissLoginDialog() {
        pendingPostLoginAction = null
        _state.update { it.copy(showLoginDialog = false, loginError = "", loginBusy = false) }
    }

    fun openGoalDialog() {
        if (!_state.value.isLoggedIn) {
            openLoginDialog("登录后即可设置并同步每日阅读目标") { openGoalDialog() }
            return
        }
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
            val clean = apiClient.switchServer(newUrl)
            sessionEpoch += 1
            pendingPostLoginAction = null
            jobPollJob?.cancel()
            val guestHist = sessionStore.getSearchHistory(clean, "guest")
            _state.update {
                it.copy(
                    serverUrl = clean,
                    authMe = null,
                    authLoading = true,
                    homeBooks = emptyList(),
                    continueReading = emptyList(),
                    libraryBooks = emptyList(),
                    collections = emptyList(),
                    counts = LibraryCounts(),
                    userJobs = emptyList(),
                    searchItems = emptyList(),
                    searchHistory = guestHist,
                    readingGoal = ReadingGoalData(),
                    goalSummary = buildGoalSummary(ReadingGoalData()),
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
                        enterGuestState(myEpoch)
                    }
                }
                is ApiResult.Error -> {
                    if (myEpoch != sessionEpoch) return@launch
                    _state.update { it.copy(authLoading = false, serverError = meRes.message) }
                    enterGuestState(myEpoch)
                }
                ApiResult.Unauthorized -> {
                    if (myEpoch != sessionEpoch) return@launch
                    _state.update { it.copy(authLoading = false) }
                    enterGuestState(myEpoch)
                }
            }
        }
    }

    private suspend fun enterGuestState(myEpoch: Int) {
        jobPollJob?.cancel()
        val guestHist = sessionStore.getSearchHistory(_state.value.serverUrl, "guest")
        _state.update { st ->
            st.copy(
                homeBooks = emptyList(),
                continueReading = emptyList(),
                libraryBooks = emptyList(),
                collections = emptyList(),
                counts = LibraryCounts(),
                userJobs = emptyList(),
                searchHistory = guestHist,
                readingGoal = ReadingGoalData(),
                goalSummary = buildGoalSummary(ReadingGoalData()),
                searchItems = st.searchItems.map { it.copy(inLibraryBookId = "") },
                reader = ReaderUiState(),
            )
        }
        if (myEpoch == sessionEpoch) {
            loadSources()
        }
    }

    private suspend fun bootAuthenticatedUser(myEpoch: Int, userId: String) {
        val srvUrl = _state.value.serverUrl
        val localGoal = sessionStore.getReadingGoal(srvUrl, userId)
        val localHist = sessionStore.getSearchHistory(srvUrl, userId)

        when (val profRes = apiClient.getProfile()) {
            is ApiResult.Success -> {
                if (myEpoch != sessionEpoch) return
                val srvGoal = profRes.data.readingGoal
                val mergedGoal = mergeGoals(localGoal, srvGoal)
                sessionStore.setReadingGoal(srvUrl, userId, mergedGoal)
                val mergedHist = if (profRes.data.searchHistory.isNotEmpty()) profRes.data.searchHistory else localHist
                sessionStore.setSearchHistory(srvUrl, userId, mergedHist)
                _state.update {
                    it.copy(
                        searchHistory = mergedHist,
                        readingGoal = mergedGoal,
                        goalSummary = buildGoalSummary(mergedGoal),
                    )
                }
            }
            else -> {
                _state.update {
                    it.copy(
                        searchHistory = localHist,
                        readingGoal = localGoal,
                        goalSummary = buildGoalSummary(localGoal),
                    )
                }
            }
        }

        loadSources()
        refreshAllLibrary()
        pollUserJobsOnce()
        if (_state.value.searchQuery.isNotBlank()) {
            runSourceSearch(page = 1, append = false)
        }
        val act = pendingPostLoginAction
        pendingPostLoginAction = null
        act?.invoke()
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
                    _state.update { it.copy(loginBusy = false, showLoginDialog = false, showAccountSheet = false) }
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
            pendingPostLoginAction = null
            jobPollJob?.cancel()
            apiClient.logout()
            sessionEpoch += 1
            val prevMe = _state.value.authMe
            _state.update {
                it.copy(
                    authMe = prevMe?.copy(authenticated = false, user = null) ?: AuthMeResp(ok = true, authenticated = false),
                    showAccountSheet = false,
                )
            }
            enterGuestState(sessionEpoch)
            showToast("已退出登录")
        }
    }

    fun changePassword(oldPwd: String, newPwd: String) {
        viewModelScope.launch {
            when (val res = apiClient.changePassword(oldPwd, newPwd)) {
                is ApiResult.Success -> {
                    closePasswordDialog()
                    showToast("登录密码已更新")
                }
                is ApiResult.Error -> showToast(res.message)
                ApiResult.Unauthorized -> handleUnauthorized()
            }
        }
    }

    private fun handleUnauthorized() {
        val wasLogged = _state.value.isLoggedIn
        sessionEpoch += 1
        jobPollJob?.cancel()
        viewModelScope.launch {
            apiClient.clearSessionAndCaches()
            _state.update {
                it.copy(authMe = it.authMe?.copy(authenticated = false, user = null))
            }
            enterGuestState(sessionEpoch)
            if (wasLogged) openLoginDialog("登录已过期，请重新登录")
        }
    }

    // ==================== Sources & Search ====================
    fun loadSources() {
        viewModelScope.launch {
            when (val res = apiClient.getSources()) {
                is ApiResult.Success -> {
                    _state.update { st ->
                        val online = res.data.sources.filter { it.kind == "online" }
                        val nextSrc = if (online.size < 2) "auto" else st.activeSource
                        st.copy(sources = res.data.sources, activeSource = nextSrc)
                    }
                }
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
        val cur = _state.value.searchHistory
        val next = (listOf(q) + cur.filter { !it.equals(q, ignoreCase = true) }).take(12)
        _state.update { it.copy(searchHistory = next) }
        val srv = _state.value.serverUrl
        val uid = _state.value.currentUserId
        viewModelScope.launch {
            sessionStore.setSearchHistory(srv, uid, next)
            if (_state.value.isLoggedIn) {
                apiClient.updateProfile(searchHistory = next)
            }
        }
    }

    fun clearSearchHistory() {
        _state.update { it.copy(searchHistory = emptyList()) }
        val srv = _state.value.serverUrl
        val uid = _state.value.currentUserId
        viewModelScope.launch {
            sessionStore.setSearchHistory(srv, uid, emptyList())
            if (_state.value.isLoggedIn) {
                apiClient.updateProfile(searchHistory = emptyList())
            }
        }
    }

    fun runSourceSearch(page: Int = 1, append: Boolean = false) {
        val q = _state.value.searchQuery.trim()
        if (q.isBlank()) return
        searchDebounceJob?.cancel()
        searchDebounceJob = viewModelScope.launch {
            _state.update { it.copy(searchLoading = true, searchError = "") }
            when (val res = apiClient.searchSources(q, _state.value.activeSource, _state.value.searchExt, page, 20)) {
                is ApiResult.Success -> {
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
                    _state.update { it.copy(searchLoading = false, searchError = res.message) }
                }
                ApiResult.Unauthorized -> {
                    _state.update { it.copy(searchLoading = false) }
                }
            }
        }
    }

    fun fetchSearchItemToLibrary(item: SearchResultItem) {
        if (!_state.value.isLoggedIn) {
            openLoginDialog("登录后即可将图书入库到个人书架") { fetchSearchItemToLibrary(item) }
            return
        }
        viewModelScope.launch {
            showToast("正在请求获取《${item.title.ifBlank { "图书" }}》…")
            when (val res = apiClient.fetchBook(item.id, item.source, item.title, item.author, item.ext)) {
                is ApiResult.Success -> {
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
                is ApiResult.Error -> showToast(res.message)
                ApiResult.Unauthorized -> handleUnauthorized()
            }
        }
    }

    // ==================== Library & Collections ====================
    fun refreshAllLibrary() {
        val myEpoch = sessionEpoch
        if (!_state.value.isLoggedIn) return
        viewModelScope.launch {
            when (val res = apiClient.getLibrary(sort = "recent")) {
                is ApiResult.Success -> {
                    if (myEpoch != sessionEpoch) return@launch
                    _state.update { st ->
                        val lf = st.libFilter
                        val isDefaultView = lf.status.isBlank() && lf.ext.isBlank() && lf.query.isBlank() && lf.collectionId.isBlank() && lf.sort == "recent"
                        st.copy(
                            homeBooks = res.data.books,
                            continueReading = res.data.continueReading,
                            collections = res.data.collections,
                            counts = res.data.counts,
                            libraryBooks = if (isDefaultView) res.data.books else st.libraryBooks,
                        )
                    }
                    if (!(_state.value.libFilter.status.isBlank() && _state.value.libFilter.ext.isBlank() && _state.value.libFilter.query.isBlank() && _state.value.libFilter.collectionId.isBlank() && _state.value.libFilter.sort == "recent")) {
                        loadFilteredLibrary()
                    }
                }
                ApiResult.Unauthorized -> handleUnauthorized()
                is ApiResult.Error -> {}
            }
        }
    }

    fun loadFilteredLibrary() {
        val myEpoch = sessionEpoch
        if (!_state.value.isLoggedIn) return
        val f = _state.value.libFilter
        viewModelScope.launch {
            _state.update { it.copy(libraryLoading = true) }
            when (val res = apiClient.getLibrary(f.status, f.ext, f.query, f.collectionId, f.sort)) {
                is ApiResult.Success -> {
                    if (myEpoch != sessionEpoch) return@launch
                    _state.update {
                        it.copy(
                            libraryLoading = false,
                            libraryBooks = res.data.books,
                            collections = res.data.collections,
                            counts = res.data.counts,
                        )
                    }
                }
                ApiResult.Unauthorized -> handleUnauthorized()
                is ApiResult.Error -> {
                    _state.update { it.copy(libraryLoading = false) }
                    showToast(res.message)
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

    fun uploadBookBytes(filename: String, bytes: ByteArray) {
        if (!_state.value.isLoggedIn) {
            openLoginDialog("登录后即可上传图书") { uploadBookBytes(filename, bytes) }
            return
        }
        viewModelScope.launch {
            showToast("正在上传《$filename》…")
            when (val res = apiClient.uploadBook(filename, bytes)) {
                is ApiResult.Success -> {
                    showToast("上传成功，已入库")
                    refreshAllLibrary()
                }
                is ApiResult.Error -> showToast(res.message)
                ApiResult.Unauthorized -> handleUnauthorized()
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
        viewModelScope.launch {
            when (val res = apiClient.patchBook(bookId, title, wantToRead, hiddenFromContinue, status)) {
                is ApiResult.Success -> {
                    if (toastMsg != null) showToast(toastMsg)
                    refreshAllLibrary()
                }
                is ApiResult.Error -> showToast(res.message)
                ApiResult.Unauthorized -> handleUnauthorized()
            }
        }
    }

    fun deleteBook(bookId: String) {
        viewModelScope.launch {
            when (val res = apiClient.deleteBook(bookId)) {
                is ApiResult.Success -> {
                    showToast("已从云书库移除")
                    _state.update { st ->
                        st.copy(searchItems = st.searchItems.map { if (it.inLibraryBookId == bookId) it.copy(inLibraryBookId = "") else it })
                    }
                    refreshAllLibrary()
                }
                is ApiResult.Error -> showToast(res.message)
                ApiResult.Unauthorized -> handleUnauthorized()
            }
        }
    }

    fun batchUpdateSelected(action: String, collectionId: String = "") {
        val ids = _state.value.libFilter.selectedBookIds.toList()
        if (ids.isEmpty()) return
        viewModelScope.launch {
            when (val res = apiClient.batchBooks(ids, action, collectionId)) {
                is ApiResult.Success -> {
                    val label = when (action) {
                        "mark_finished" -> "已标记为已读完"
                        "delete" -> "已移除 ${ids.size} 本图书"
                        else -> "已添加到藏书"
                    }
                    showToast(label)
                    updateLibFilter({ it.copy(selectMode = false, selectedBookIds = emptySet()) }, reload = false)
                    refreshAllLibrary()
                }
                is ApiResult.Error -> showToast(res.message)
                ApiResult.Unauthorized -> handleUnauthorized()
            }
        }
    }

    fun createCollection(name: String, addBookId: String? = null, batchIds: List<String> = emptyList()) {
        val clean = name.trim()
        if (clean.isBlank()) return
        viewModelScope.launch {
            when (val res = apiClient.createCollection(clean)) {
                is ApiResult.Success -> {
                    val col = res.data.collection
                    if (col != null && batchIds.isNotEmpty()) {
                        apiClient.batchBooks(batchIds, "add_collection", col.id)
                        updateLibFilter({ it.copy(selectMode = false, selectedBookIds = emptySet()) }, reload = false)
                        showToast("已创建藏书「$clean」并加入 ${batchIds.size} 本")
                    } else if (col != null && !addBookId.isNullOrBlank()) {
                        apiClient.addBookToCollection(col.id, addBookId)
                        showToast("已创建藏书「$clean」并加入")
                    } else {
                        showToast("藏书「$clean」已创建")
                    }
                    refreshAllLibrary()
                }
                is ApiResult.Error -> showToast(res.message)
                ApiResult.Unauthorized -> handleUnauthorized()
            }
        }
    }

    fun renameCollection(collectionId: String, newName: String) {
        val clean = newName.trim()
        if (clean.isBlank()) return
        viewModelScope.launch {
            when (val res = apiClient.renameCollection(collectionId, clean)) {
                is ApiResult.Success -> {
                    if (_state.value.libFilter.collectionId == collectionId) {
                        updateLibFilter({ it.copy(title = clean) }, reload = false)
                    }
                    showToast("藏书名称已更新")
                    refreshAllLibrary()
                }
                is ApiResult.Error -> showToast(res.message)
                ApiResult.Unauthorized -> handleUnauthorized()
            }
        }
    }

    fun deleteCollection(collectionId: String) {
        viewModelScope.launch {
            when (val res = apiClient.deleteCollection(collectionId)) {
                is ApiResult.Success -> {
                    if (_state.value.libFilter.collectionId == collectionId) {
                        updateLibFilter({ it.copy(collectionId = "", title = "书库", inCollectionsView = true) }, reload = false)
                    }
                    showToast("藏书已删除（图书仍在书库中）")
                    refreshAllLibrary()
                }
                is ApiResult.Error -> showToast(res.message)
                ApiResult.Unauthorized -> handleUnauthorized()
            }
        }
    }

    fun moveCollection(idx: Int, delta: Int) {
        val cols = _state.value.collections.toMutableList()
        val target = idx + delta
        if (idx !in cols.indices || target !in cols.indices) return
        val tmp = cols[idx]
        cols[idx] = cols[target]
        cols[target] = tmp
        _state.update { it.copy(collections = cols) }
        viewModelScope.launch {
            when (val res = apiClient.reorderCollections(cols.map { it.id })) {
                is ApiResult.Success -> {
                    res.data.collections?.let { next -> _state.update { it.copy(collections = next) } }
                }
                is ApiResult.Error -> {
                    showToast(res.message)
                    refreshAllLibrary()
                }
                ApiResult.Unauthorized -> handleUnauthorized()
            }
        }
    }

    fun toggleBookInCollection(collectionId: String, bookId: String, currentlyIn: Boolean) {
        viewModelScope.launch {
            val res = if (currentlyIn) {
                apiClient.removeBookFromCollection(collectionId, bookId)
            } else {
                apiClient.addBookToCollection(collectionId, bookId)
            }
            when (res) {
                is ApiResult.Success -> {
                    showToast(if (currentlyIn) "已从藏书移出" else "已添加到藏书")
                    refreshAllLibrary()
                }
                is ApiResult.Error -> showToast(res.message)
                ApiResult.Unauthorized -> handleUnauthorized()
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
                        handleUnauthorized()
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
        val srv = _state.value.serverUrl
        val uid = _state.value.currentUserId
        if (uid.isBlank()) return
        goalSyncJob?.cancel()
        goalSyncJob = viewModelScope.launch {
            sessionStore.setReadingGoal(srv, uid, goal)
            if (!immediate) delay(1500)
            if (_state.value.isLoggedIn) {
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
        if (!_state.value.isLoggedIn) {
            openLoginDialog("登录后即可阅读图书") { openBook(bookId) }
            return
        }
        viewModelScope.launch {
            _state.update {
                it.copy(
                    reader = ReaderUiState(isOpen = true, bookId = bookId, loading = true),
                )
            }
            when (val res = apiClient.getReaderMeta(bookId)) {
                is ApiResult.Success -> {
                    val meta = res.data
                    val ext = meta.book.ext.trim().lowercase()
                    val prog = meta.book.progress
                    if (meta.renderMode == "pdf" || ext == "pdf") {
                        when (val pdfRes = apiClient.downloadBookFileToCache(bookId, "pdf", _state.value.currentUserId)) {
                            is ApiResult.Success -> {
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
                            is ApiResult.Error -> _state.update { it.copy(reader = it.reader.copy(loading = false, error = pdfRes.message)) }
                            ApiResult.Unauthorized -> handleUnauthorized()
                        }
                    } else if (meta.renderMode == "flow") {
                        val chIdx = max(0, prog?.chapterIdx ?: 0)
                        val sr = prog?.scrollRatio ?: 0.0
                        _state.update {
                            it.copy(reader = it.reader.copy(meta = meta, currentChapterIdx = chIdx, scrollRatio = sr))
                        }
                        loadChapter(chIdx, restoreScroll = sr)
                    } else {
                        val reason = meta.unsupportedReason.ifBlank { "暂不支持在线排版该格式（.${meta.book.ext}）" }
                        _state.update { it.copy(reader = it.reader.copy(loading = false, meta = meta, error = reason)) }
                    }
                }
                is ApiResult.Error -> _state.update { it.copy(reader = it.reader.copy(loading = false, error = res.message)) }
                ApiResult.Unauthorized -> handleUnauthorized()
            }
        }
    }

    fun closeReader() {
        _state.update { it.copy(reader = ReaderUiState()) }
        refreshAllLibrary()
    }

    fun loadChapter(chapterIdx: Int, restoreScroll: Double = 0.0) {
        val bid = _state.value.reader.bookId
        if (bid.isBlank()) return
        viewModelScope.launch {
            _state.update { it.copy(reader = it.reader.copy(loading = true, error = "")) }
            when (val res = apiClient.getChapter(bid, chapterIdx, _state.value.currentUserId)) {
                is ApiResult.Success -> {
                    _state.update {
                        it.copy(
                            reader = it.reader.copy(
                                loading = false,
                                currentChapterIdx = res.data.index,
                                currentChapter = res.data,
                                scrollRatio = restoreScroll,
                            ),
                        )
                    }
                    val totalCh = max(1, res.data.totalChapters)
                    val pct = min(100.0, max(0.0, ((res.data.index + restoreScroll) / totalCh.toDouble()) * 100.0))
                    saveReaderProgress(res.data.index, res.data.title, restoreScroll, pct)
                }
                is ApiResult.Error -> _state.update { it.copy(reader = it.reader.copy(loading = false, error = res.message)) }
                ApiResult.Unauthorized -> handleUnauthorized()
            }
        }
    }

    fun updateFlowPageStats(pageIdx: Int, totalPages: Int, scrollRatio: Double) {
        val r = _state.value.reader
        val ch = r.currentChapter ?: return
        val totalCh = max(1, ch.totalChapters)
        val pct = min(100.0, max(0.0, ((ch.index + scrollRatio) / totalCh.toDouble()) * 100.0))
        _state.update {
            it.copy(reader = it.reader.copy(currentPageInChapter = pageIdx, totalPagesInChapter = max(1, totalPages), scrollRatio = scrollRatio))
        }
        saveReaderProgress(ch.index, ch.title, scrollRatio, pct)
    }

    fun updatePdfProgress(pageIdx: Int, pageCount: Int) {
        val total = max(1, pageCount)
        val pct = min(100.0, max(0.0, ((pageIdx + 1).toDouble() / total.toDouble()) * 100.0))
        _state.update { it.copy(reader = it.reader.copy(pdfPageIdx = pageIdx, pdfPageCount = total)) }
        saveReaderProgress(pageIdx, "第 ${pageIdx + 1} 页", 0.0, pct)
    }

    private fun saveReaderProgress(chIdx: Int, chTitle: String, scrollRatio: Double, percent: Double) {
        val bid = _state.value.reader.bookId
        if (bid.isBlank() || !_state.value.isLoggedIn) return
        viewModelScope.launch {
            apiClient.saveProgress(bid, chIdx, chTitle, scrollRatio, percent)
        }
    }

    fun searchInBook(q: String) {
        val bid = _state.value.reader.bookId
        val clean = q.trim()
        if (bid.isBlank() || clean.isBlank()) {
            _state.update { it.copy(reader = it.reader.copy(searchHits = emptyList(), searchLoading = false)) }
            return
        }
        viewModelScope.launch {
            _state.update { it.copy(reader = it.reader.copy(searchLoading = true)) }
            when (val res = apiClient.searchInBook(bid, clean)) {
                is ApiResult.Success -> _state.update {
                    it.copy(reader = it.reader.copy(searchHits = res.data.hits, searchLoading = false))
                }
                else -> _state.update { it.copy(reader = it.reader.copy(searchLoading = false)) }
            }
        }
    }

    fun addCurrentBookmark(excerpt: String = "") {
        val r = _state.value.reader
        val meta = r.meta ?: return
        val isPdf = meta.renderMode == "pdf" || meta.book.ext.equals("pdf", ignoreCase = true)
        val chIdx = if (isPdf) r.pdfPageIdx else r.currentChapterIdx
        val chTitle = if (isPdf) "第 ${r.pdfPageIdx + 1} 页" else (r.currentChapter?.title ?: "第 ${chIdx + 1} 章")
        viewModelScope.launch {
            when (val res = apiClient.addBookmark(r.bookId, chIdx, chTitle, r.scrollRatio, excerpt)) {
                is ApiResult.Success -> {
                    val bm = res.data.bookmark ?: return@launch
                    _state.update { st ->
                        val curMeta = st.reader.meta ?: return@update st
                        st.copy(reader = st.reader.copy(meta = curMeta.copy(bookmarks = listOf(bm) + curMeta.bookmarks)))
                    }
                    showToast("已添加书签")
                }
                is ApiResult.Error -> showToast(res.message)
                ApiResult.Unauthorized -> handleUnauthorized()
            }
        }
    }

    fun deleteBookmark(bookmarkId: String) {
        val bid = _state.value.reader.bookId
        if (bid.isBlank()) return
        viewModelScope.launch {
            if (apiClient.deleteBookmark(bid, bookmarkId) is ApiResult.Success) {
                _state.update { st ->
                    val curMeta = st.reader.meta ?: return@update st
                    st.copy(reader = st.reader.copy(meta = curMeta.copy(bookmarks = curMeta.bookmarks.filter { it.id != bookmarkId })))
                }
            }
        }
    }

    fun addAnnotation(quote: String, color: String = "sky", note: String = "") {
        val r = _state.value.reader
        val chTitle = r.currentChapter?.title ?: "第 ${r.currentChapterIdx + 1} 章"
        viewModelScope.launch {
            when (val res = apiClient.addAnnotation(r.bookId, r.currentChapterIdx, chTitle, quote, color, note)) {
                is ApiResult.Success -> {
                    val ann = res.data.annotation ?: return@launch
                    _state.update { st ->
                        val curMeta = st.reader.meta ?: return@update st
                        st.copy(reader = st.reader.copy(meta = curMeta.copy(annotations = curMeta.annotations + ann)))
                    }
                    showToast("已保存笔记批注")
                }
                is ApiResult.Error -> showToast(res.message)
                ApiResult.Unauthorized -> handleUnauthorized()
            }
        }
    }

    fun deleteAnnotation(annId: String) {
        val bid = _state.value.reader.bookId
        if (bid.isBlank()) return
        viewModelScope.launch {
            if (apiClient.deleteAnnotation(bid, annId) is ApiResult.Success) {
                _state.update { st ->
                    val curMeta = st.reader.meta ?: return@update st
                    st.copy(reader = st.reader.copy(meta = curMeta.copy(annotations = curMeta.annotations.filter { it.id != annId })))
                }
            }
        }
    }

    fun updateReaderPrefs(transform: (ReaderPrefs) -> ReaderPrefs) {
        val next = transform(_state.value.readerPrefs)
        _state.update { it.copy(readerPrefs = next) }
        viewModelScope.launch { sessionStore.setReaderPrefs(next) }
    }
}
