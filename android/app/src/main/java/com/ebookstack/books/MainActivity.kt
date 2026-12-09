package com.ebookstack.books

import android.app.Activity
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.OpenableColumns
import android.provider.Settings
import android.view.KeyEvent
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.viewModels
import androidx.core.content.FileProvider
import java.io.File
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.LibraryBooks
import androidx.compose.material.icons.outlined.Home
import androidx.compose.material.icons.outlined.Search
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.view.WindowCompat
import com.ebookstack.books.data.BookItem
import com.ebookstack.books.ui.account.AccountSheetModal
import com.ebookstack.books.ui.account.ChangePasswordDialog
import com.ebookstack.books.ui.account.FullScreenLoginGate
import com.ebookstack.books.ui.components.BookContextMenuSheet
import com.ebookstack.books.ui.components.PickCollectionDialog
import com.ebookstack.books.ui.components.TextInputDialog
import com.ebookstack.books.ui.home.HomeScreen
import com.ebookstack.books.ui.home.ReadingGoalDialog
import com.ebookstack.books.ui.library.LibraryScreen
import com.ebookstack.books.ui.reader.ReaderScreen
import com.ebookstack.books.ui.search.SearchScreen
import com.ebookstack.books.ui.theme.AppleBooksTheme
import com.ebookstack.books.ui.theme.LocalAppleColors
import kotlinx.coroutines.delay

class MainActivity : ComponentActivity() {
    private val vm: MainViewModel by viewModels()

    private var volumeSignal by mutableIntStateOf(0)
    private var volumeDirection by mutableIntStateOf(0)
    private var pendingApkPathForRetry: String? = null

    private val unknownSourcesLauncher = registerForActivityResult(ActivityResultContracts.StartActivityForResult()) {
        val retryPath = pendingApkPathForRetry
        pendingApkPathForRetry = null
        if (retryPath != null && (Build.VERSION.SDK_INT < Build.VERSION_CODES.O || packageManager.canRequestPackageInstalls())) {
            launchApkInstaller(retryPath)
        } else if (retryPath != null) {
            vm.showToast("未授权安装未知来源应用，请开启权限后重试")
        }
    }

    private val uploadPicker = registerForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri == null) return@registerForActivityResult
        val filename = resolveFilename(uri) ?: "upload.epub"
        vm.uploadBookUri(filename, uri)
    }

    private fun launchApkInstaller(apkPath: String) {
        val file = File(apkPath)
        if (!file.isFile) {
            vm.showToast("安装包文件不存在")
            return
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O && !packageManager.canRequestPackageInstalls()) {
            pendingApkPathForRetry = apkPath
            vm.showToast("请允许安装来自此来源的应用")
            runCatching {
                unknownSourcesLauncher.launch(
                    Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:$packageName"))
                )
            }.onFailure {
                pendingApkPathForRetry = null
                vm.showToast("无法打开安装权限设置页")
            }
            return
        }
        runCatching {
            val contentUri = FileProvider.getUriForFile(this, "$packageName.fileprovider", file)
            val intent = Intent(Intent.ACTION_VIEW).apply {
                setDataAndType(contentUri, "application/vnd.android.package-archive")
                addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            }
            startActivity(intent)
        }.onFailure {
            vm.showToast("无法启动系统安装程序")
        }
    }

    private fun resolveFilename(uri: android.net.Uri): String? {
        contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { c ->
            if (c.moveToFirst()) {
                val idx = c.getColumnIndex(OpenableColumns.DISPLAY_NAME)
                if (idx >= 0) return c.getString(idx)
            }
        }
        return uri.lastPathSegment?.substringAfterLast('/')
    }

    override fun dispatchKeyEvent(event: KeyEvent): Boolean {
        if (vm.state.value.reader.isOpen) {
            if (event.keyCode == KeyEvent.KEYCODE_VOLUME_DOWN && event.action == KeyEvent.ACTION_DOWN) {
                volumeDirection = 1
                volumeSignal += 1
                return true
            }
            if (event.keyCode == KeyEvent.KEYCODE_VOLUME_UP && event.action == KeyEvent.ACTION_DOWN) {
                volumeDirection = -1
                volumeSignal += 1
                return true
            }
        }
        return super.dispatchKeyEvent(event)
    }

    override fun onResume() {
        super.onResume()
        vm.onAppResume()
    }

    override fun onPause() {
        super.onPause()
        vm.onAppPause()
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContent {
            val state by vm.state.collectAsState()
            val c_dark = state.isDarkTheme

            // Match system status bar icon contrast with theme
            val view = LocalView.current
            if (!view.isInEditMode) {
                SideEffect {
                    val window = (view.context as? Activity)?.window ?: return@SideEffect
                    val controller = WindowCompat.getInsetsController(window, view)
                    val lightBg = if (state.reader.isOpen) state.readerPrefs.appearance == "light" else !c_dark
                    controller.isAppearanceLightStatusBars = lightBg
                    controller.isAppearanceLightNavigationBars = lightBg
                }
            }

            AppleBooksTheme(darkTheme = state.isDarkTheme) {
                val c = LocalAppleColors.current
                var contextMenuTarget by remember { mutableStateOf<Pair<BookItem, Boolean>?>(null) }
                var pickColBookTarget by remember { mutableStateOf<BookItem?>(null) }
                var pickColBatchMode by remember { mutableStateOf(false) }
                var renameBookTarget by remember { mutableStateOf<BookItem?>(null) }

                LaunchedEffect(state.currentUserId, state.isLoggedIn) {
                    contextMenuTarget = null
                    pickColBookTarget = null
                    pickColBatchMode = false
                    renameBookTarget = null
                }

                LaunchedEffect(state.toastMessage) {
                    if (state.toastMessage != null) {
                        delay(2800)
                        vm.clearToast()
                    }
                }

                LaunchedEffect(state.pendingInstallApkPath) {
                    val path = state.pendingInstallApkPath
                    if (!path.isNullOrBlank()) {
                        vm.consumePendingInstallApk()
                        launchApkInstaller(path)
                    }
                }

                Box(modifier = Modifier.fillMaxSize().background(c.bg)) {
                    if (!state.isLoggedIn) {
                        if (state.authLoading) {
                            Column(
                                modifier = Modifier.fillMaxSize().background(c.bg),
                                verticalArrangement = Arrangement.Center,
                                horizontalAlignment = Alignment.CenterHorizontally,
                            ) {
                                Text("云书房", color = c.text, fontSize = 26.sp, fontWeight = FontWeight.ExtraBold)
                                Spacer(Modifier.height(14.dp))
                                CircularProgressIndicator(color = c.blue, modifier = Modifier.size(26.dp), strokeWidth = 2.5.dp)
                            }
                        } else {
                            FullScreenLoginGate(
                                serverError = state.serverError,
                                error = state.loginError,
                                busy = state.loginBusy,
                                onLogin = { u, p -> vm.submitLogin(u, p) },
                            )
                        }
                    } else if (state.reader.isOpen) {
                        ReaderScreen(
                            state = state,
                            apiClient = vm.apiClient,
                            imageLoader = vm.apiClient.imageLoader,
                            volumeSignal = volumeSignal,
                            volumeDirection = volumeDirection,
                            onClose = { vm.closeReader() },
                            onLoadChapter = { idx, sr, dir -> vm.loadChapter(idx, sr, persistProgress = true, turnDirection = dir) },
                            onFlowPageStats = { p, t, r -> vm.updateFlowPageStats(p, t, r) },
                            onPdfProgress = { p, t, persist -> vm.updatePdfProgress(p, t, persist) },
                            onSearchInBook = { q -> vm.searchInBook(q) },
                            onAddBookmark = { ex -> vm.addCurrentBookmark(ex) },
                            onDeleteBookmark = { id -> vm.deleteBookmark(id) },
                            onAddAnnotation = { q, col, n -> vm.addAnnotation(q, col, n) },
                            onDeleteAnnotation = { id -> vm.deleteAnnotation(id) },
                            onUpdatePrefs = { tr -> vm.updateReaderPrefs(tr) },
                            onReadingPulse = { secs -> vm.recordReadingSeconds(secs) },
                            onFetchOfflineAsset = { url ->
                                vm.offlineManager.getOfflineAssetBlocking(
                                    state.serverUrl,
                                    state.currentUserId,
                                    state.reader.bookId,
                                    url,
                                )
                            },
                        )
                    } else {
                        Scaffold(
                            containerColor = c.bg,
                            contentColor = c.text,
                            bottomBar = {
                                AppleBooksBottomBar(
                                    activeTab = state.activeTab,
                                    onSelect = { vm.setTab(it) },
                                )
                            },
                        ) { innerPad ->
                            Column(modifier = Modifier.fillMaxSize().padding(innerPad)) {
                                // Active Fetch Jobs Banner (no Z-Library leaks!)
                                val activeJobs = state.userJobs.filter { it.status == "queued" || it.status == "running" }
                                if (activeJobs.isNotEmpty()) {
                                    Row(
                                        modifier = Modifier
                                            .fillMaxWidth()
                                            .padding(horizontal = 16.dp, vertical = 6.dp)
                                            .clip(RoundedCornerShape(12.dp))
                                            .background(c.surface)
                                            .border(1.dp, c.line, RoundedCornerShape(12.dp))
                                            .padding(horizontal = 12.dp, vertical = 8.dp),
                                        verticalAlignment = Alignment.CenterVertically,
                                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                                    ) {
                                        Box(modifier = Modifier.size(8.dp).clip(CircleShape).background(c.blue))
                                        Text(
                                            "正在获取入库《${activeJobs.first().title.ifBlank { "图书" }}》…",
                                            color = c.text,
                                            fontSize = 12.5.sp,
                                            modifier = Modifier.weight(1f),
                                        )
                                        Text("${activeJobs.size} 项", color = c.muted, fontSize = 12.sp)
                                    }
                                }

                                Box(modifier = Modifier.weight(1f).fillMaxWidth()) {
                                    when (state.activeTab) {
                                        BooksTab.HOME -> HomeScreen(
                                            state = state,
                                            imageLoader = vm.apiClient.imageLoader,
                                            resolveUrl = { vm.apiClient.resolveAssetUrl(it) },
                                            onToggleTheme = { vm.toggleTheme() },
                                            onOpenAccount = { vm.openAccountSheet() },
                                            onGoSearch = { vm.setTab(BooksTab.SEARCH) },
                                            onGoLibrary = { vm.setTab(BooksTab.LIBRARY) },
                                            onUploadClick = { uploadPicker.launch(arrayOf("*/*")) },
                                            onOpenGoal = { vm.openGoalDialog() },
                                            onOpenBook = { bid -> vm.openBook(bid) },
                                            onOpenBookMenu = { b, inCont -> contextMenuTarget = b to inCont },
                                            onDownloadBook = { b -> vm.downloadBookOffline(b) },
                                        )
                                        BooksTab.LIBRARY -> LibraryScreen(
                                            state = state,
                                            imageLoader = vm.apiClient.imageLoader,
                                            resolveUrl = { vm.apiClient.resolveAssetUrl(it) },
                                            onGoSearch = { vm.setTab(BooksTab.SEARCH) },
                                            onUploadClick = { uploadPicker.launch(arrayOf("*/*")) },
                                            onUpdateFilter = { tr, rel -> vm.updateLibFilter(tr, rel) },
                                            onToggleSelectBook = { vm.toggleBookSelection(it) },
                                            onSelectAllOrClear = { vm.selectAllOrClear() },
                                            onBatchAction = { act, cid -> vm.batchUpdateSelected(act, cid) },
                                            onOpenBatchCollections = { pickColBatchMode = true },
                                            onCreateCollection = { name -> vm.createCollection(name) },
                                            onRenameCollection = { id, name -> vm.renameCollection(id, name) },
                                            onDeleteCollection = { id -> vm.deleteCollection(id) },
                                            onMoveCollection = { i, d -> vm.moveCollection(i, d) },
                                            onOpenBook = { bid -> vm.openBook(bid) },
                                            onOpenBookMenu = { b -> contextMenuTarget = b to false },
                                            onDownloadBook = { b -> vm.downloadBookOffline(b) },
                                            onRemoveAllDownloads = { vm.removeAllOfflineDownloads() },
                                            onMarkBookReading = { bid -> vm.patchBookMeta(bid, status = "reading", toastMsg = "已恢复为在读") },
                                        )
                                        BooksTab.SEARCH -> SearchScreen(
                                            state = state,
                                            imageLoader = vm.apiClient.imageLoader,
                                            resolveUrl = { vm.apiClient.resolveAssetUrl(it) },
                                            onQueryChange = { vm.setSearchQueryText(it) },
                                            onSubmitSearch = { vm.triggerSearch(it) },
                                            onExtChange = { vm.setSearchExt(it) },
                                            onSelectRecCategory = { vm.selectRecCategory(it) },
                                            onClearHistory = { vm.clearSearchHistory() },
                                            onFetchBook = { item -> vm.fetchSearchItemToLibrary(item) },
                                            onOpenBook = { bid -> vm.openBook(bid) },
                                            onLoadMore = { vm.runSourceSearch(page = state.searchPage + 1, append = true) },
                                        )
                                    }
                                }
                            }
                        }
                    }

                    // Floating Toast Pill
                    state.toastMessage?.let { msg ->
                        Surface(
                            color = Color(0xEB222226),
                            contentColor = Color.White,
                            shape = CircleShape,
                            tonalElevation = 6.dp,
                            modifier = Modifier
                                .align(Alignment.BottomCenter)
                                .navigationBarsPadding()
                                .padding(bottom = if (state.reader.isOpen) 72.dp else 76.dp, start = 20.dp, end = 20.dp),
                        ) {
                            Text(msg, fontSize = 13.5.sp, modifier = Modifier.padding(horizontal = 18.dp, vertical = 10.dp))
                        }
                    }
                }

                // Modals & Bottom Sheets (only when signed in)
                if (state.isLoggedIn) {
                    contextMenuTarget?.let { (book, inCont) ->
                        BookContextMenuSheet(
                            book = book,
                            inContinue = inCont,
                            isDownloaded = state.downloadedBookIds.contains(book.id),
                            isDownloading = state.downloadingProgress.containsKey(book.id),
                            onDismiss = { contextMenuTarget = null },
                            onDownloadOffline = { vm.downloadBookOffline(book) },
                            onRemoveOfflineDownload = { vm.removeOfflineDownload(book.id, book.title) },
                            onToggleWant = {
                                vm.patchBookMeta(
                                    book.id,
                                    wantToRead = !book.wantToRead,
                                    toastMsg = if (book.wantToRead) "已移出欲读清单" else "已添加到欲读清单",
                                )
                            },
                            onAddToCollection = { pickColBatchMode = false; pickColBookTarget = book },
                            onToggleFinished = {
                                val next = if (book.status == "finished") "reading" else "finished"
                                vm.patchBookMeta(book.id, status = next, toastMsg = if (next == "finished") "已标记为已读完" else "已恢复为在读")
                            },
                            onRename = { renameBookTarget = book },
                            onHideFromContinue = {
                                vm.patchBookMeta(book.id, hiddenFromContinue = true, toastMsg = "已从“继续阅读”移除")
                            },
                            onDelete = { vm.deleteBook(book.id) },
                        )
                    }

                    if (pickColBookTarget != null || pickColBatchMode) {
                        val b = pickColBookTarget
                        val latestBook = b?.let { target ->
                            state.libraryBooks.firstOrNull { it.id == target.id } ?: state.homeBooks.firstOrNull { it.id == target.id } ?: target
                        }
                        PickCollectionDialog(
                            title = if (pickColBatchMode) "已选 ${state.libFilter.selectedBookIds.size} 本图书" else "《${latestBook?.title.orEmpty()}》",
                            collections = state.collections,
                            selectedColIds = latestBook?.collectionIds.orEmpty(),
                            isBatch = pickColBatchMode,
                            onToggleCollection = { col, currentlyIn ->
                                if (pickColBatchMode) {
                                    pickColBatchMode = false
                                    vm.batchUpdateSelected("add_collection", col.id)
                                } else if (latestBook != null) {
                                    vm.toggleBookInCollection(col.id, latestBook.id, currentlyIn)
                                }
                            },
                            onCreateAndAdd = { newName ->
                                if (pickColBatchMode) {
                                    val ids = state.libFilter.selectedBookIds.toList()
                                    pickColBatchMode = false
                                    vm.createCollection(newName, batchIds = ids)
                                } else if (latestBook != null) {
                                    vm.createCollection(newName, addBookId = latestBook.id)
                                }
                            },
                            onDismiss = { pickColBookTarget = null; pickColBatchMode = false },
                        )
                    }

                    renameBookTarget?.let { b ->
                        TextInputDialog(
                            title = "重新命名图书",
                            initialValue = b.title,
                            placeholder = "输入新名称",
                            onConfirm = { newTitle ->
                                renameBookTarget = null
                                vm.patchBookMeta(b.id, title = newTitle, toastMsg = "书名已更新")
                            },
                            onDismiss = { renameBookTarget = null },
                        )
                    }

                    if (state.showGoalDialog) {
                        ReadingGoalDialog(
                            currentTargetMins = state.readingGoal.targetMins,
                            onSave = { mins -> vm.setDailyReadingGoal(mins) },
                            onDismiss = { vm.closeGoalDialog() },
                        )
                    }

                    if (state.showAccountSheet) {
                        AccountSheetModal(
                            state = state,
                            onDismiss = { vm.closeAccountSheet() },
                            onOpenPassword = { vm.openPasswordDialog() },
                            onLogout = { vm.logout() },
                            onCheckAppUpdate = { vm.checkAppUpdate(manual = true) },
                            onDownloadAppUpdate = { vm.downloadAndInstallAppUpdate() },
                        )
                    }

                    if (state.showPasswordDialog) {
                        ChangePasswordDialog(
                            onSave = { oldP, newP -> vm.changePassword(oldP, newP) },
                            onDismiss = { vm.closePasswordDialog() },
                        )
                    }
                }
            }
        }
    }
}

@Composable
private fun AppleBooksBottomBar(
    activeTab: BooksTab,
    onSelect: (BooksTab) -> Unit,
) {
    val c = LocalAppleColors.current
    Column(
        modifier = Modifier.fillMaxWidth().background(c.glass).navigationBarsPadding(),
    ) {
        HorizontalDivider(color = c.line)
        Row(
            modifier = Modifier.fillMaxWidth().padding(vertical = 6.dp),
            horizontalArrangement = Arrangement.SpaceEvenly,
        ) {
            BottomTabItem(
                label = "主页",
                icon = Icons.Outlined.Home,
                active = activeTab == BooksTab.HOME,
                onClick = { onSelect(BooksTab.HOME) },
            )
            BottomTabItem(
                label = "书库",
                icon = Icons.AutoMirrored.Outlined.LibraryBooks,
                active = activeTab == BooksTab.LIBRARY,
                onClick = { onSelect(BooksTab.LIBRARY) },
            )
            BottomTabItem(
                label = "搜索",
                icon = Icons.Outlined.Search,
                active = activeTab == BooksTab.SEARCH,
                onClick = { onSelect(BooksTab.SEARCH) },
            )
        }
    }
}

@Composable
private fun BottomTabItem(
    label: String,
    icon: ImageVector,
    active: Boolean,
    onClick: () -> Unit,
) {
    val c = LocalAppleColors.current
    val fg = if (active) c.text else c.muted
    Column(
        modifier = Modifier
            .clip(RoundedCornerShape(12.dp))
            .clickable(onClick = onClick)
            .padding(horizontal = 24.dp, vertical = 4.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(2.dp),
    ) {
        Icon(icon, contentDescription = label, tint = fg, modifier = Modifier.size(22.dp))
        Text(
            text = label,
            color = fg,
            fontSize = 11.sp,
            fontWeight = if (active) FontWeight.Bold else FontWeight.Medium,
        )
    }
}
