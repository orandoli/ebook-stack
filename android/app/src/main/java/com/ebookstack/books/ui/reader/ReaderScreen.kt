package com.ebookstack.books.ui.reader

import android.annotation.SuppressLint
import android.graphics.Bitmap
import android.graphics.pdf.PdfRenderer
import android.os.ParcelFileDescriptor
import android.webkit.JavascriptInterface
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.rememberTransformableState
import androidx.compose.foundation.gestures.transformable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.pager.HorizontalPager
import androidx.compose.foundation.pager.rememberPagerState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.List
import androidx.compose.material.icons.outlined.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.compose.ui.window.Dialog
import coil.ImageLoader
import com.ebookstack.books.AppUiState
import com.ebookstack.books.data.ReaderPrefs
import com.ebookstack.books.data.ZwebApiClient
import com.ebookstack.books.ui.components.BookCoverArt
import com.ebookstack.books.ui.theme.LocalAppleColors
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import java.io.ByteArrayInputStream
import java.io.File
import java.net.URLEncoder
import java.util.UUID
import kotlin.math.max
import kotlin.math.roundToInt

private enum class ReaderSheet { NONE, TOC, SEARCH, THEME, CUSTOM }

private data class ReaderPresetPalette(
    val key: String,
    val label: String,
    val darkBg: String,
    val darkFg: String,
    val lightBg: String,
    val lightFg: String,
    val bgDarkColor: Color,
    val fgDarkColor: Color,
    val bgLightColor: Color,
    val fgLightColor: Color,
    val defaultBold: Boolean = false,
)

private val READER_PRESETS = listOf(
    ReaderPresetPalette("original", "原始", "#000000", "#F2F2F7", "#FFFFFF", "#111114", Color(0xFF000000), Color(0xFFF2F2F7), Color(0xFFFFFFFF), Color(0xFF111114)),
    ReaderPresetPalette("quiet", "安静", "#0B0C0E", "#D1D5DB", "#F4F5F7", "#1F2937", Color(0xFF0B0C0E), Color(0xFFD1D5DB), Color(0xFFF4F5F7), Color(0xFF1F2937)),
    ReaderPresetPalette("paper", "纸质", "#1C1D21", "#E5E7EB", "#EDF1F7", "#1E293B", Color(0xFF1C1D21), Color(0xFFE5E7EB), Color(0xFFEDF1F7), Color(0xFF1E293B)),
    ReaderPresetPalette("bold", "粗体", "#000000", "#FFFFFF", "#FFFFFF", "#000000", Color(0xFF000000), Color(0xFFFFFFFF), Color(0xFFFFFFFF), Color(0xFF000000), defaultBold = true),
    ReaderPresetPalette("calm", "平静", "#222731", "#E2E8F0", "#E6ECF5", "#1E293B", Color(0xFF222731), Color(0xFFE2E8F0), Color(0xFFE6ECF5), Color(0xFF1E293B)),
    ReaderPresetPalette("focus", "专注", "#0F1A17", "#D1FAE5", "#E9F2EE", "#064E3B", Color(0xFF0F1A17), Color(0xFFD1FAE5), Color(0xFFE9F2EE), Color(0xFF064E3B)),
)

@Composable
fun ReaderScreen(
    state: AppUiState,
    apiClient: ZwebApiClient,
    imageLoader: ImageLoader,
    volumeSignal: Int, // positive increment = next page, negative = prev page via timestamp/counter
    volumeDirection: Int,
    onClose: () -> Unit,
    onLoadChapter: (Int, Double, Int) -> Unit,
    onFlowPageStats: (Int, Int, Double) -> Unit,
    onPdfProgress: (Int, Int, Boolean) -> Unit,
    onSearchInBook: (String) -> Unit,
    onAddBookmark: (String) -> Unit,
    onDeleteBookmark: (String) -> Unit,
    onAddAnnotation: (String, String, String) -> Unit,
    onDeleteAnnotation: (String) -> Unit,
    onUpdatePrefs: ((ReaderPrefs) -> ReaderPrefs) -> Unit,
    onReadingPulse: (Int) -> Unit,
    onFetchOfflineAsset: (String) -> Pair<String, ByteArray>? = { null },
) {
    val c = LocalAppleColors.current
    val r = state.reader
    val meta = r.meta
    val prefs = state.readerPrefs
    val isDarkReader = prefs.appearance == "dark"
    val preset = READER_PRESETS.firstOrNull { it.key == prefs.preset } ?: READER_PRESETS[1]
    val canvasBgColor = if (isDarkReader) preset.bgDarkColor else preset.bgLightColor
    val canvasFgColor = if (isDarkReader) preset.fgDarkColor else preset.fgLightColor

    var hudVisible by remember { mutableStateOf(true) }
    var stackExpanded by remember { mutableStateOf(false) }
    var activeSheet by remember { mutableStateOf(ReaderSheet.NONE) }
    var webViewRef by remember { mutableStateOf<WebView?>(null) }
    var pendingSelectionQuote by remember { mutableStateOf("") }
    var showNoteDialog by remember { mutableStateOf(false) }

    BackHandler {
        when {
            activeSheet != ReaderSheet.NONE -> activeSheet = ReaderSheet.NONE
            stackExpanded -> stackExpanded = false
            else -> onClose()
        }
    }

    // 15s active reading pulse ticker
    LaunchedEffect(r.bookId, r.isOpen) {
        while (isActive && r.isOpen) {
            delay(15_000L)
            onReadingPulse(15)
        }
    }

    val isPdf = meta?.renderMode == "pdf" || meta?.book?.ext?.equals("pdf", ignoreCase = true) == true

    // Volume key page turning signal (ignore initial/stale counter on reader entry)
    var lastHandledVolumeSignal by remember { mutableIntStateOf(volumeSignal) }
    LaunchedEffect(volumeSignal) {
        if (volumeSignal != lastHandledVolumeSignal) {
            lastHandledVolumeSignal = volumeSignal
            if (volumeDirection != 0 && !isPdf) {
                webViewRef?.evaluateJavascript("window.goPageDelta && window.goPageDelta($volumeDirection);", null)
            }
        }
    }

    Box(modifier = Modifier.fillMaxSize().background(canvasBgColor)) {
        // Main Reading Canvas
        when {
            r.loading && r.currentChapter == null && r.pdfFile == null -> {
                Box(modifier = Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                    CircularProgressIndicator(color = c.blue)
                }
            }
            r.error.isNotBlank() -> {
                Box(modifier = Modifier.fillMaxSize().padding(28.dp), contentAlignment = Alignment.Center) {
                    Column(horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(12.dp)) {
                        Text(r.error, color = canvasFgColor, fontSize = 15.sp)
                        Button(onClick = onClose, shape = CircleShape) { Text("返回书库") }
                    }
                }
            }
            isPdf && r.pdfFile != null -> {
                PdfBookPager(
                    file = r.pdfFile,
                    initialPage = r.pdfPageIdx,
                    volumeSignal = volumeSignal,
                    volumeDirection = volumeDirection,
                    onTapCenter = { hudVisible = !hudVisible; stackExpanded = false },
                    onClose = onClose,
                    onPageChanged = onPdfProgress,
                )
            }
            r.currentChapter != null -> {
                val readerContext = androidx.compose.ui.platform.LocalContext.current
                val reduceMotion = remember(readerContext) {
                    runCatching {
                        android.provider.Settings.Global.getFloat(
                            readerContext.contentResolver,
                            android.provider.Settings.Global.ANIMATOR_DURATION_SCALE,
                            1f,
                        ) == 0f
                    }.getOrDefault(false)
                }
                FlowChapterWebView(
                    serverUrl = apiClient.currentServerUrl(),
                    bookId = r.bookId,
                    navNonce = r.navNonce,
                    chapterHtml = r.currentChapter.html,
                    chapterIdx = r.currentChapter.index,
                    totalChapters = r.currentChapter.totalChapters,
                    initialScrollRatio = r.scrollRatio,
                    prefs = prefs,
                    preset = preset,
                    pageTurn = prefs.pageTurn,
                    chapterTurnDirection = r.chapterTurnDirection,
                    reduceMotion = reduceMotion,
                    apiClient = apiClient,
                    onWebViewReady = { webViewRef = it },
                    onFetchOfflineAsset = onFetchOfflineAsset,
                    onTapZone = { zone ->
                        when (zone) {
                            "center" -> { hudVisible = !hudVisible; stackExpanded = false }
                            "prev" -> webViewRef?.evaluateJavascript("window.goPageDelta && window.goPageDelta(-1);", null)
                            "next" -> webViewRef?.evaluateJavascript("window.goPageDelta && window.goPageDelta(1);", null)
                        }
                    },
                    onPageStats = onFlowPageStats,
                    onBoundaryNav = { delta ->
                        if (r.loading) return@FlowChapterWebView
                        val nextIdx = r.currentChapterIdx + delta
                        if (nextIdx in 0 until max(1, r.currentChapter.totalChapters)) {
                            onLoadChapter(nextIdx, if (delta < 0) 1.0 else 0.0, delta)
                        }
                    },
                    onSelection = { quote ->
                        pendingSelectionQuote = quote
                    },
                )
            }
        }

        // Brightness Dim Overlay (never touches hardware system settings, pure Compose overlay!)
        val dimAlpha = ((100 - prefs.brightness.coerceIn(45, 100)) / 100f) * 0.72f
        if (dimAlpha > 0.01f) {
            Box(modifier = Modifier.fillMaxSize().background(Color.Black.copy(alpha = dimAlpha)))
        }

        // Top Floating Title & Circular × Close (1:1 Apple Books)
        if (hudVisible) {
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .align(Alignment.TopCenter)
                    .statusBarsPadding()
                    .padding(horizontal = 16.dp, vertical = 10.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.SpaceBetween,
            ) {
                Spacer(Modifier.size(34.dp))
                Column(
                    modifier = Modifier.weight(1f).padding(horizontal = 12.dp),
                    horizontalAlignment = Alignment.CenterHorizontally,
                ) {
                    Text(
                        text = meta?.book?.title.orEmpty(),
                        color = canvasFgColor.copy(alpha = 0.72f),
                        fontSize = 13.5.sp,
                        fontWeight = FontWeight.Medium,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                        textAlign = androidx.compose.ui.text.style.TextAlign.Center,
                    )
                    val topChapter = if (isPdf) "" else r.currentChapter?.title.orEmpty().trim()
                    if (topChapter.isNotBlank()) {
                        Text(
                            text = topChapter,
                            color = canvasFgColor.copy(alpha = 0.48f),
                            fontSize = 11.5.sp,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                            textAlign = androidx.compose.ui.text.style.TextAlign.Center,
                        )
                    }
                }
                Box(
                    modifier = Modifier
                        .size(34.dp)
                        .clip(CircleShape)
                        .background(Color(0xB82C2C2E))
                        .clickable(onClick = onClose),
                    contentAlignment = Alignment.Center,
                ) {
                    Icon(Icons.Outlined.Close, contentDescription = "关闭阅读", tint = Color.White, modifier = Modifier.size(18.dp))
                }
            }
        }

        // Bottom Page Footer + Floating `≡` Stack Button
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .align(Alignment.BottomCenter)
                .navigationBarsPadding()
                .padding(horizontal = 18.dp, vertical = 14.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.SpaceBetween,
        ) {
            Spacer(Modifier.size(38.dp))
            val footerText = if (isPdf) {
                "${r.pdfPageIdx + 1}/${max(1, r.pdfPageCount)}页"
            } else {
                val curCh = r.currentChapter?.index ?: r.currentChapterIdx
                val totCh = maxOf(
                    r.currentChapter?.totalChapters ?: 1,
                    meta?.toc?.size ?: 1,
                    meta?.book?.chapterCount ?: 1,
                )
                "第 ${curCh + 1}/$totCh 章 · ${r.currentPageInChapter + 1}/${max(1, r.totalPagesInChapter)}页"
            }
            Text(footerText, color = canvasFgColor.copy(alpha = 0.56f), fontSize = 12.sp)

            Box(
                modifier = Modifier
                    .size(40.dp)
                    .clip(RoundedCornerShape(12.dp))
                    .background(Color(0xCC2C2C2E))
                    .border(0.8.dp, Color.White.copy(alpha = 0.14f), RoundedCornerShape(12.dp))
                    .clickable { stackExpanded = !stackExpanded },
                contentAlignment = Alignment.Center,
            ) {
                Icon(Icons.AutoMirrored.Outlined.List, contentDescription = "阅读菜单", tint = Color.White, modifier = Modifier.size(21.dp))
            }
        }

        // Apple Books Floating Stack Menu above `≡`
        if (stackExpanded) {
            Column(
                modifier = Modifier
                    .align(Alignment.BottomEnd)
                    .navigationBarsPadding()
                    .padding(end = 18.dp, bottom = 64.dp)
                    .width(204.dp)
                    .clip(RoundedCornerShape(16.dp))
                    .background(Color(0xEB252528))
                    .border(0.8.dp, Color.White.copy(alpha = 0.14f), RoundedCornerShape(16.dp)),
            ) {
                val menuTocLabel = if (isPdf) {
                    "目录与书签"
                } else {
                    val totMenu = maxOf(r.currentChapter?.totalChapters ?: 1, meta?.toc?.size ?: 1, meta?.book?.chapterCount ?: 1)
                    val curMenu = r.currentChapter?.index ?: r.currentChapterIdx
                    val pctMenu = kotlin.math.round(((curMenu + r.scrollRatio.coerceIn(0.0, 1.0)) / totMenu.toDouble()) * 100.0).toInt().coerceIn(0, 100)
                    "目录与书签 · ${pctMenu}%"
                }
                StackMenuItem(menuTocLabel, Icons.AutoMirrored.Outlined.List) {
                    stackExpanded = false; activeSheet = ReaderSheet.TOC
                }
                HorizontalDivider(color = Color.White.copy(alpha = 0.10f))
                StackMenuItem("书内搜索", Icons.Outlined.Search) {
                    stackExpanded = false; activeSheet = ReaderSheet.SEARCH
                }
                HorizontalDivider(color = Color.White.copy(alpha = 0.10f))
                StackMenuItem("主题与设置", Icons.Outlined.FormatSize) {
                    stackExpanded = false; activeSheet = ReaderSheet.THEME
                }
                HorizontalDivider(color = Color.White.copy(alpha = 0.10f))
                StackMenuItem("添加书签", Icons.Outlined.BookmarkAdd) {
                    stackExpanded = false; onAddBookmark("")
                }
            }
        }

        // Selection Annotation Bar
        if (pendingSelectionQuote.isNotBlank()) {
            Row(
                modifier = Modifier
                    .align(Alignment.BottomCenter)
                    .navigationBarsPadding()
                    .padding(bottom = 72.dp)
                    .clip(CircleShape)
                    .background(Color(0xEB1C1C1E))
                    .border(1.dp, Color.White.copy(alpha = 0.16f), CircleShape)
                    .padding(horizontal = 14.dp, vertical = 6.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                Text(
                    "划线批注",
                    color = Color(0xFF0A84FF),
                    fontSize = 13.5.sp,
                    fontWeight = FontWeight.SemiBold,
                    modifier = Modifier.clickable { showNoteDialog = true }.padding(4.dp),
                )
                Text(
                    "收起",
                    color = Color.White.copy(alpha = 0.7f),
                    fontSize = 13.sp,
                    modifier = Modifier.clickable { pendingSelectionQuote = "" }.padding(4.dp),
                )
            }
        }
    }

    // 1:1 Apple Books Reader Sheets
    when (activeSheet) {
        ReaderSheet.TOC -> TocAndNotesSheet(
            state = state,
            imageLoader = imageLoader,
            coverUrl = meta?.book?.coverUrl?.let { apiClient.resolveAssetUrl(it) }.orEmpty(),
            isPdf = isPdf,
            onDismiss = { activeSheet = ReaderSheet.NONE },
            onSelectChapter = { idx ->
                activeSheet = ReaderSheet.NONE
                if (!isPdf) onLoadChapter(idx, 0.0, 0)
            },
            onSelectBookmark = { bm ->
                activeSheet = ReaderSheet.NONE
                if (!isPdf) onLoadChapter(bm.chapterIdx, bm.scrollRatio, 0)
            },
            onDeleteBookmark = onDeleteBookmark,
            onSelectAnnotation = { ann ->
                activeSheet = ReaderSheet.NONE
                if (!isPdf) onLoadChapter(ann.chapterIdx, 0.0, 0)
            },
            onDeleteAnnotation = onDeleteAnnotation,
        )
        ReaderSheet.SEARCH -> InBookSearchSheet(
            hits = r.searchHits,
            loading = r.searchLoading,
            onSearch = onSearchInBook,
            onHitClick = { hit ->
                activeSheet = ReaderSheet.NONE
                onLoadChapter(hit.chapterIdx, 0.0, 0)
            },
            onDismiss = { activeSheet = ReaderSheet.NONE },
        )
        ReaderSheet.THEME -> ThemeSettingsSheet(
            prefs = prefs,
            onUpdatePrefs = onUpdatePrefs,
            onOpenCustom = { activeSheet = ReaderSheet.CUSTOM },
            onDismiss = { activeSheet = ReaderSheet.NONE },
        )
        ReaderSheet.CUSTOM -> CustomTypographySheet(
            prefs = prefs,
            onUpdatePrefs = onUpdatePrefs,
            onDone = { activeSheet = ReaderSheet.NONE },
            onCancel = { activeSheet = ReaderSheet.THEME },
        )
        ReaderSheet.NONE -> {}
    }

    if (showNoteDialog && pendingSelectionQuote.isNotBlank()) {
        var noteText by remember { mutableStateOf("") }
        Dialog(onDismissRequest = { showNoteDialog = false }) {
            Surface(color = Color(0xFF1C1C1E), contentColor = Color.White, shape = RoundedCornerShape(18.dp)) {
                Column(modifier = Modifier.padding(18.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                    Text("添加批注笔记", fontSize = 17.sp, fontWeight = FontWeight.Bold)
                    Text(
                        "“${pendingSelectionQuote.take(90)}”",
                        color = Color(0xFF98989F),
                        fontSize = 13.sp,
                        maxLines = 3,
                        overflow = TextOverflow.Ellipsis,
                    )
                    OutlinedTextField(
                        value = noteText,
                        onValueChange = { noteText = it },
                        placeholder = { Text("写下你的想法（可选）") },
                        modifier = Modifier.fillMaxWidth(),
                    )
                    Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.End) {
                        TextButton(onClick = { showNoteDialog = false; pendingSelectionQuote = "" }) {
                            Text("取消", color = Color(0xFF98989F))
                        }
                        Button(
                            onClick = {
                                val q = pendingSelectionQuote
                                pendingSelectionQuote = ""
                                showNoteDialog = false
                                onAddAnnotation(q, "sky", noteText.trim())
                            },
                            shape = CircleShape,
                        ) { Text("保存批注") }
                    }
                }
            }
        }
    }
}

@Composable
private fun StackMenuItem(label: String, icon: androidx.compose.ui.graphics.vector.ImageVector, onClick: () -> Unit) {
    Row(
        modifier = Modifier.fillMaxWidth().clickable(onClick = onClick).padding(horizontal = 16.dp, vertical = 13.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.SpaceBetween,
    ) {
        Text(label, color = Color.White, fontSize = 15.sp, fontWeight = FontWeight.Medium)
        Icon(icon, contentDescription = null, tint = Color.White, modifier = Modifier.size(19.dp))
    }
}

@SuppressLint("SetJavaScriptEnabled")
@Composable
private fun FlowChapterWebView(
    serverUrl: String,
    bookId: String,
    navNonce: Int,
    chapterHtml: String,
    chapterIdx: Int,
    totalChapters: Int,
    initialScrollRatio: Double,
    prefs: ReaderPrefs,
    preset: ReaderPresetPalette,
    pageTurn: String,
    chapterTurnDirection: Int,
    reduceMotion: Boolean,
    apiClient: ZwebApiClient,
    onWebViewReady: (WebView) -> Unit,
    onFetchOfflineAsset: (String) -> Pair<String, ByteArray>?,
    onTapZone: (String) -> Unit,
    onPageStats: (Int, Int, Double) -> Unit,
    onBoundaryNav: (Int) -> Unit,
    onSelection: (String) -> Unit,
) {
    val isDark = prefs.appearance == "dark"
    val bgHex = if (isDark) preset.darkBg else preset.lightBg
    val fgHex = if (isDark) preset.darkFg else preset.lightFg
    val fontCss = when (prefs.font) {
        "sans" -> "-apple-system, 'PingFang SC', 'Noto Sans CJK SC', sans-serif"
        "serif" -> "'Noto Serif SC', 'Songti SC', Georgia, serif"
        "kai" -> "'Kaiti SC', KaiTi, serif"
        "round" -> "ui-rounded, 'PingFang SC', sans-serif"
        else -> "Georgia, 'Noto Serif SC', sans-serif"
    }
    val fontWeight = if (prefs.boldText || preset.defaultBold) "600" else "400"
    val paginated = prefs.pageTurn != "scroll"

    val safeChapterHtml = remember(chapterHtml) { sanitizeChapterHtml(chapterHtml) }
    var liveRatio by remember(bookId, chapterIdx, navNonce) { mutableDoubleStateOf(initialScrollRatio) }
    val serverOrigin = remember(serverUrl) { serverUrl.trimEnd('/') }

    val shellKey = listOf(
        bookId, bgHex, fgHex, prefs.font, prefs.boldText.toString(), prefs.fontSize.toString(),
        prefs.lineHeight.toString(), prefs.charSpacing.toString(), prefs.justify.toString(),
        prefs.pageTurn, reduceMotion.toString(), serverOrigin,
    ).joinToString("|")
    val chapterKey = "$chapterIdx|$navNonce"
    val wrappedHtml = remember(shellKey) {
        val cspNonce = UUID.randomUUID().toString().replace("-", "")
        buildFlowHtmlDocument(
            bodyHtml = safeChapterHtml,
            bgHex = bgHex,
            fgHex = fgHex,
            fontCss = fontCss,
            fontWeight = fontWeight,
            fontSizePx = prefs.fontSize,
            lineHeight = prefs.lineHeight,
            charSpacingPct = prefs.charSpacing,
            justify = prefs.justify,
            pageTurn = pageTurn,
            reduceMotion = reduceMotion,
            serverOrigin = serverOrigin,
            cspNonce = cspNonce,
            chapterIdx = chapterIdx,
            totalChapters = totalChapters,
        )
    }

    val latestTap by rememberUpdatedState(onTapZone)
    val latestStats by rememberUpdatedState(onPageStats)
    val latestBoundary by rememberUpdatedState(onBoundaryNav)
    val latestSelection by rememberUpdatedState(onSelection)
    val latestBookId by rememberUpdatedState(bookId)

    AndroidView(
        modifier = Modifier.fillMaxSize().statusBarsPadding().navigationBarsPadding(),
        factory = { ctx ->
            WebView(ctx).apply {
                layoutParams = android.view.ViewGroup.LayoutParams(
                    android.view.ViewGroup.LayoutParams.MATCH_PARENT,
                    android.view.ViewGroup.LayoutParams.MATCH_PARENT,
                )
                setLayerType(android.view.View.LAYER_TYPE_NONE, null)
                overScrollMode = if (paginated) android.view.View.OVER_SCROLL_NEVER else android.view.View.OVER_SCROLL_IF_CONTENT_SCROLLS
                settings.javaScriptEnabled = true
                settings.domStorageEnabled = false
                settings.allowFileAccess = false
                settings.allowContentAccess = false
                settings.mixedContentMode = WebSettings.MIXED_CONTENT_NEVER_ALLOW
                settings.useWideViewPort = false
                isVerticalScrollBarEnabled = !paginated
                isHorizontalScrollBarEnabled = false
                setBackgroundColor(safeColorInt(bgHex))
                addJavascriptInterface(
                    object {
                        @JavascriptInterface
                        fun notifyTap(zone: String) {
                            post { latestTap(zone) }
                        }

                        @JavascriptInterface
                        fun notifyPage(pageIdx: Int, totalPages: Int, ratio: Double) {
                            post {
                                liveRatio = ratio
                                latestStats(pageIdx, totalPages, ratio)
                            }
                        }

                        @JavascriptInterface
                        fun notifyBoundary(delta: Int) {
                            post { latestBoundary(delta) }
                        }

                        @JavascriptInterface
                        fun notifySelection(quote: String) {
                            post { latestSelection(quote) }
                        }
                    },
                    "BooksBridge",
                )
                webViewClient = object : WebViewClient() {
                    override fun shouldOverrideUrlLoading(view: WebView?, request: WebResourceRequest?): Boolean {
                        return true
                    }

                    override fun onPageFinished(view: WebView?, url: String?) {
                        super.onPageFinished(view, url)
                        val loadState = view?.tag as? FlowLoadState ?: return
                        loadState.shellLoaded = true
                        val pendingJs = loadState.pendingSwapJs
                        loadState.pendingSwapJs = null
                        if (pendingJs != null) {
                            view.evaluateJavascript(pendingJs, null)
                        }
                    }

                    override fun shouldInterceptRequest(view: WebView?, request: WebResourceRequest?): WebResourceResponse? {
                        val u = request?.url?.toString().orEmpty()
                        if (u.startsWith("data:", ignoreCase = true)) {
                            return super.shouldInterceptRequest(view, request)
                        }
                        val bid = latestBookId
                        val encodedBid = runCatching { URLEncoder.encode(bid, "UTF-8") }.getOrDefault(bid)
                        val assetPrefixRaw = "$serverOrigin/api/reader/books/$bid/asset/"
                        val assetPrefixEnc = "$serverOrigin/api/reader/books/$encodedBid/asset/"
                        val isAllowedAsset = request?.method.equals("GET", ignoreCase = true) &&
                            bid.isNotBlank() &&
                            (u.startsWith(assetPrefixRaw) || u.startsWith(assetPrefixEnc))
                        if (isAllowedAsset) {
                            val offline = onFetchOfflineAsset(u)
                            if (offline != null) {
                                return WebResourceResponse(offline.first, "utf-8", ByteArrayInputStream(offline.second))
                            }
                            val fetched = runBlocking { apiClient.fetchRawBytes(u) }
                            if (fetched != null) {
                                return WebResourceResponse(fetched.first, "utf-8", ByteArrayInputStream(fetched.second))
                            }
                        }
                        return WebResourceResponse(
                            "text/plain",
                            "utf-8",
                            403,
                            "Forbidden",
                            emptyMap(),
                            ByteArrayInputStream(ByteArray(0)),
                        )
                    }
                }
                onWebViewReady(this)
            }
        },
        update = { wv ->
            wv.isVerticalScrollBarEnabled = !paginated
            wv.overScrollMode = if (paginated) android.view.View.OVER_SCROLL_NEVER else android.view.View.OVER_SCROLL_IF_CONTENT_SCROLLS
            wv.setBackgroundColor(safeColorInt(bgHex))
            val loadState = (wv.tag as? FlowLoadState) ?: FlowLoadState().also { wv.tag = it }
            if (loadState.shellKey != shellKey) {
                loadState.shellKey = shellKey
                loadState.chapterKey = chapterKey
                loadState.shellLoaded = false
                loadState.pendingSwapJs = null
                val initialDoc = wrappedHtml.replace("__INITIAL_RATIO__", liveRatio.coerceIn(0.0, 1.0).toString())
                wv.loadDataWithBaseURL("$serverOrigin/", initialDoc, "text/html", "utf-8", null)
            } else if (loadState.chapterKey != chapterKey) {
                loadState.chapterKey = chapterKey
                val quotedHtml = org.json.JSONObject.quote(safeChapterHtml)
                val swapJs = "window.__swapChapter && window.__swapChapter($quotedHtml, $chapterIdx, $totalChapters, ${liveRatio.coerceIn(0.0, 1.0)}, $chapterTurnDirection);"
                if (loadState.shellLoaded) {
                    wv.evaluateJavascript(swapJs, null)
                } else {
                    loadState.pendingSwapJs = swapJs
                }
            }
        },
        onRelease = { wv ->
            wv.removeJavascriptInterface("BooksBridge")
            wv.stopLoading()
            wv.loadUrl("about:blank")
            wv.destroy()
        },
    )
}

private class FlowLoadState {
    var shellKey: String? = null
    var chapterKey: String? = null
    var shellLoaded: Boolean = false
    var pendingSwapJs: String? = null
}

private fun safeColorInt(hex: String): Int {
    return runCatching { android.graphics.Color.parseColor(hex) }.getOrDefault(android.graphics.Color.BLACK)
}

private val RE_SCRIPT_BLOCK = Regex("""<script\b[^>]*>[\s\S]*?</script>""", RegexOption.IGNORE_CASE)
private val RE_SCRIPT_SELF = Regex("""<script\b[^>]*/?>""", RegexOption.IGNORE_CASE)
private val RE_IFRAME_BLOCK = Regex("""<iframe\b[^>]*>[\s\S]*?</iframe>""", RegexOption.IGNORE_CASE)
private val RE_IFRAME_SELF = Regex("""<iframe\b[^>]*/?>""", RegexOption.IGNORE_CASE)
private val RE_OBJECT_BLOCK = Regex("""<object\b[^>]*>[\s\S]*?</object>""", RegexOption.IGNORE_CASE)
private val RE_EMBED_SELF = Regex("""<embed\b[^>]*/?>""", RegexOption.IGNORE_CASE)
private val RE_ON_HANDLER = Regex("""(?i)(?:[\s/"'`])on[a-z0-9_-]+\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+)""")
private val RE_JS_URI = Regex("""\b(href|src)\s*=\s*(['"])\s*javascript:[^'"]*\2""", RegexOption.IGNORE_CASE)

private fun sanitizeChapterHtml(raw: String): String {
    if (raw.isBlank()) return ""
    var clean = RE_SCRIPT_BLOCK.replace(raw, "")
    clean = RE_SCRIPT_SELF.replace(clean, "")
    clean = RE_IFRAME_BLOCK.replace(clean, "")
    clean = RE_IFRAME_SELF.replace(clean, "")
    clean = RE_OBJECT_BLOCK.replace(clean, "")
    clean = RE_EMBED_SELF.replace(clean, "")
    clean = RE_ON_HANDLER.replace(clean, " ")
    clean = RE_JS_URI.replace(clean, "$1=$2#$2")
    return clean
}

private fun buildFlowHtmlDocument(
    bodyHtml: String,
    bgHex: String,
    fgHex: String,
    fontCss: String,
    fontWeight: String,
    fontSizePx: Int,
    lineHeight: Float,
    charSpacingPct: Int,
    justify: Boolean,
    pageTurn: String,
    reduceMotion: Boolean,
    serverOrigin: String,
    cspNonce: String,
    chapterIdx: Int,
    totalChapters: Int,
): String {
    val paginated = pageTurn != "scroll"
    val letterEm = (charSpacingPct / 100f) * 0.25f
    val align = if (justify) "justify" else "left"
    val layoutCss = if (paginated) {
        """
        html, body { margin:0; padding:0; width:100%; height:100%; overflow:hidden; background:$bgHex; color:$fgHex; touch-action:pan-y; }
        #vp { width:350px; height:640px; margin:56px auto 0; overflow:hidden; position:relative; touch-action:pan-y; }
        #vpUnder, #vpTopWrap { position:absolute; inset:0; overflow:visible; }
        #vpUnder { visibility:hidden; background:$bgHex; }
        #vpTopWrap { will-change:transform,opacity; backface-visibility:hidden; }
        #vpTop { position:absolute; inset:0; overflow:hidden; background:$bgHex; }
        #col, #colUnder { margin:0; padding:0; column-fill:auto; will-change:transform; backface-visibility:hidden; }
        #curlShadow { position:absolute; top:0; bottom:0; left:100%; width:24px; pointer-events:none; opacity:0; background:linear-gradient(90deg, rgba(0,0,0,0.22), rgba(0,0,0,0.06) 45%, transparent); will-change:opacity; }
        #edgeHint { position:absolute; left:0; right:0; bottom:12px; text-align:center; font:12px sans-serif; opacity:0; pointer-events:none; transition:opacity 120ms; }
        """.trimIndent()
    } else {
        """
        html, body { margin:0; padding:0; background:$bgHex; color:$fgHex; -webkit-overflow-scrolling:touch; }
        #vp { width:100%; padding:52px 20px 72px; box-sizing:border-box; -webkit-overflow-scrolling:touch; }
        """.trimIndent()
    }

    return """<!doctype html>
<html><head><meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src $serverOrigin data:; style-src 'unsafe-inline'; script-src 'nonce-$cspNonce'; connect-src 'none'; font-src $serverOrigin data:;">
<style>
$layoutCss
#col, #vp {
  font-family: $fontCss;
  font-weight: $fontWeight;
  font-size: ${fontSizePx}px;
  line-height: $lineHeight;
  letter-spacing: ${letterEm}em;
  text-align: $align;
  color: $fgHex;
  word-break: break-word;
}
img { max-width:100%; height:auto; display:block; margin:12px auto; border-radius:6px; }
h1,h2,h3 { line-height:1.35; margin:0.9em 0 0.5em; }
p { margin:0 0 0.8em; }
</style></head>
<body>
${if (paginated) """<div id="vp"><div id="vpUnder"><div id="colUnder"></div></div><div id="vpTopWrap"><div id="vpTop"><div id="col">$bodyHtml</div></div><div id="curlShadow"></div></div><div id="edgeHint"></div></div>""" else """<div id="vp"><div id="col">$bodyHtml</div></div>"""}
<script nonce="$cspNonce">
(function(){
  var paginated = $paginated;
  var mode = ${org.json.JSONObject.quote(pageTurn)};
  var reduceMotion = $reduceMotion;
  var initialRatio = __INITIAL_RATIO__;
  var chapterIdx = $chapterIdx, totalChapters = $totalChapters;
  var curPage = 0, totalPages = 1, pageStride = 382, colW = 350;
  var scrollRaf = 0, initialized = false, turning = false, turnTimer = 0, turnTarget = 0;
  var vp = document.getElementById('vp'), col = document.getElementById('col');
  var under = document.getElementById('vpUnder'), colUnder = document.getElementById('colUnder');
  var topWrap = document.getElementById('vpTopWrap'), shadow = document.getElementById('curlShadow');
  var edgeHint = document.getElementById('edgeHint');
  var tx = 0, ty = 0, t0 = 0, dragDx = 0, dragging = false, locked = false;
  var samples = [], lastTouchTapAt = 0;
  function selectionActive() { return !!(window.getSelection && window.getSelection().toString().trim()); }
  function notify() {
    var ratio = totalPages > 1 ? curPage / (totalPages - 1) : 0;
    BooksBridge.notifyPage(curPage, totalPages, ratio);
  }
  function transform(el, x) { if (el) el.style.transform = 'translate3d(' + x + 'px,0,0)'; }
  function setUnderPage(p) {
    if (!under || !colUnder) return;
    transform(colUnder, -Math.max(0, Math.min(totalPages - 1, p)) * pageStride);
  }
  function clearTransitions() {
    if (col) col.style.transition = 'none';
    if (topWrap) topWrap.style.transition = 'none';
    if (shadow) shadow.style.transition = 'none';
  }
  function syncUnderContent() {
    if (!colUnder || (mode !== 'curl' && mode !== 'fade')) return;
    var frag = document.createDocumentFragment();
    for (var node = col.firstChild; node; node = node.nextSibling) {
      var cl = node.cloneNode(true);
      if (cl.nodeType === 1) {
        cl.removeAttribute('id');
        cl.querySelectorAll('[id]').forEach(function(n){ n.removeAttribute('id'); });
      }
      frag.appendChild(cl);
    }
    colUnder.innerHTML = '';
    colUnder.appendChild(frag);
  }
  function renderBase() {
    if (!paginated) return;
    transform(col, -curPage * pageStride);
    transform(topWrap, 0);
    topWrap.style.opacity = '1';
    shadow.style.opacity = '0';
    under.style.visibility = 'hidden';
  }
  function applyPage() { renderBase(); notify(); }
  function measure(targetRatio) {
    if (!paginated) {
      var sh0 = Math.max(1, document.documentElement.scrollHeight - window.innerHeight);
      if (typeof targetRatio === 'number') {
        var ratio0 = Math.min(1, Math.max(0, targetRatio));
        window.scrollTo(0, ratio0 > 0 ? Math.round(sh0 * ratio0) : 0);
      }
      BooksBridge.notifyPage(0, 1, Math.min(1, Math.max(0, window.scrollY / sh0)));
      return true;
    }
    var winW = window.innerWidth || document.documentElement.clientWidth || 390;
    var winH = window.innerHeight || document.documentElement.clientHeight || 760;
    if (winW < 100 || winH < 100) return false;
    colW = Math.max(220, Math.floor(winW - 44));
    var availH = Math.max(200, Math.floor(winH - 112));
    var lh = parseFloat(getComputedStyle(col).lineHeight) || (${fontSizePx} * $lineHeight);
    var rows = Math.max(4, Math.floor(availH / lh));
    var snappedH = Math.min(availH, Math.ceil(rows * lh)), gap = 32;
    vp.style.width = colW + 'px'; vp.style.height = snappedH + 'px';
    syncUnderContent();
    var cols = colUnder && (mode === 'curl' || mode === 'fade') ? [col, colUnder] : [col];
    for (var i = 0; i < cols.length; i++) {
      cols[i].style.width = colW + 'px'; cols[i].style.height = snappedH + 'px';
      cols[i].style.columnWidth = colW + 'px'; cols[i].style.columnGap = gap + 'px';
    }
    void col.offsetWidth;
    pageStride = colW + gap;
    totalPages = Math.max(1, Math.round((col.scrollWidth + gap) / pageStride));
    if (typeof targetRatio === 'number') curPage = targetRatio >= 0.999 ? totalPages - 1 : Math.min(totalPages - 1, Math.max(0, Math.round(targetRatio * Math.max(0, totalPages - 1))));
    else if (curPage >= totalPages) curPage = totalPages - 1;
    clearTransitions(); applyPage(); return true;
  }
  function finishTurn() { turning = false; clearTimeout(turnTimer); clearTransitions(); renderBase(); }
  function animateTo(target, velocity, immediate) {
    clearTimeout(turnTimer);
    target = Math.max(0, Math.min(totalPages - 1, target));
    var distance = Math.abs(target - curPage) * pageStride;
    var previousPage = curPage;
    curPage = target; turnTarget = target;
    var duration = immediate || reduceMotion ? 0 : Math.max(120, Math.min(250, Math.round(Math.max(1, distance) / Math.max(1.2, Math.abs(velocity || 0) + 0.9))));
    if (mode === 'fade') {
      transform(topWrap, 0); transform(col, -previousPage * pageStride);
      if (target === previousPage) {
        under.style.visibility = 'hidden';
        topWrap.style.transition = duration ? 'opacity 140ms ease-out' : 'none';
      } else {
        under.style.visibility = 'visible'; setUnderPage(target);
        if (duration > 0) void topWrap.offsetWidth;
        topWrap.style.transition = duration ? 'opacity 140ms ease-out' : 'none'; topWrap.style.opacity = '0';
      }
      turning = duration > 0;
      turnTimer = setTimeout(finishTurn, duration || 0);
    } else if (mode === 'curl') {
      turning = duration > 0;
      var forward = target > previousPage || (target === previousPage && dragDx < 0);
      var topPage = forward ? previousPage : Math.max(0, previousPage - 1);
      transform(col, -topPage * pageStride);
      setUnderPage(forward ? Math.min(totalPages - 1, previousPage + 1) : previousPage);
      under.style.visibility = 'visible';
      shadow.style.opacity = '1';
      if (duration > 0) void topWrap.offsetWidth;
      topWrap.style.transition = duration ? 'transform ' + duration + 'ms cubic-bezier(0.22,1,0.36,1)' : 'none';
      transform(topWrap, forward ? (target === previousPage ? 0 : -colW) : (target === previousPage ? -colW : 0));
      turnTimer = setTimeout(finishTurn, duration + 20);
    } else {
      turning = duration > 0;
      col.style.transition = duration ? 'transform ' + duration + 'ms cubic-bezier(0.22,1,0.36,1)' : 'none';
      transform(col, -target * pageStride);
      turnTimer = setTimeout(finishTurn, duration + 20);
    }
    notify();
  }
  window.goPageDelta = function(d) {
    if (!paginated) {
      if (d < 0 && window.scrollY <= 10) BooksBridge.notifyBoundary(-1);
      else if (d > 0 && window.scrollY + window.innerHeight >= document.documentElement.scrollHeight - 10) BooksBridge.notifyBoundary(1);
      else window.scrollBy({ top:d * window.innerHeight * 0.8, behavior:reduceMotion ? 'auto' : 'smooth' });
      return;
    }
    if (turning) { clearTimeout(turnTimer); curPage = turnTarget; turning = false; clearTransitions(); }
    var n = curPage + d;
    if (n < 0) { BooksBridge.notifyBoundary(-1); return; }
    if (n >= totalPages) { BooksBridge.notifyBoundary(1); return; }
    if (mode === 'curl') {
      dragDx = 0;
      under.style.visibility = 'visible';
      if (d > 0) {
        transform(col, -curPage * pageStride);
        setUnderPage(n);
        transform(topWrap, 0);
      } else {
        transform(col, -n * pageStride);
        setUnderPage(curPage);
        transform(topWrap, -colW);
      }
      shadow.style.opacity = '1';
    }
    animateTo(n, 0, false);
  };
  function dragRender(dx) {
    var forward = dx < 0;
    if (mode === 'curl') {
      under.style.visibility = 'visible'; topWrap.style.opacity = '1';
      if (forward) {
        transform(col, -curPage * pageStride);
        setUnderPage(Math.min(totalPages - 1, curPage + 1));
        transform(topWrap, dx);
      } else {
        transform(col, -Math.max(0, curPage - 1) * pageStride);
        setUnderPage(curPage);
        transform(topWrap, -colW + dx);
      }
      shadow.style.opacity = '1';
    } else if (mode === 'slide') transform(col, -curPage * pageStride + dx);
    else if (mode === 'fade') {
      transform(col, -curPage * pageStride);
      under.style.visibility = 'visible';
      setUnderPage(forward ? Math.min(totalPages - 1, curPage + 1) : Math.max(0, curPage - 1));
      topWrap.style.opacity = String(Math.max(0.15, 1 - Math.abs(dx) / colW));
    }
  }
  function releaseVelocity() {
    var now = Date.now(), recent = samples.filter(function(s){ return now - s.t <= 80; });
    if (recent.length < 2) return 0;
    var a = recent[0], b = recent[recent.length - 1];
    return b.t === a.t ? 0 : (b.x - a.x) / (b.t - a.t);
  }
  document.addEventListener('touchstart', function(e){
    if (e.touches.length !== 1 || selectionActive()) return;
    tx = e.touches[0].clientX; ty = e.touches[0].clientY; t0 = Date.now();
    dragDx = 0; dragging = false; locked = false; samples = [{x:tx,t:t0}]; clearTransitions();
  }, { passive:true });
  document.addEventListener('touchmove', function(e){
    if (!paginated || e.touches.length !== 1 || selectionActive() || !t0) return;
    var x = e.touches[0].clientX, y = e.touches[0].clientY, dx = x - tx, dy = y - ty;
    if (!locked && Math.hypot(dx,dy) > 6 && Math.abs(dx) > Math.abs(dy) * 1.05) { locked = true; dragging = true; if (turning) { curPage = turnTarget; finishTurn(); } }
    if (!locked) return;
    e.preventDefault(); dragDx = dx;
    var bookEdge = (curPage === 0 && dx > 0 && chapterIdx === 0) || (curPage === totalPages - 1 && dx < 0 && chapterIdx >= totalChapters - 1);
    var chapterEdge = (curPage === 0 && dx > 0) || (curPage === totalPages - 1 && dx < 0);
    var shown = bookEdge ? dx * 0.26 : chapterEdge ? dx * 0.52 : dx;
    dragRender(shown);
    edgeHint.style.opacity = chapterEdge && !bookEdge ? '1' : '0';
    edgeHint.textContent = dx < 0 ? '松手进入下一章' : '松手返回上一章';
    samples.push({x:x,t:Date.now()}); if (samples.length > 4) samples.shift();
  }, { passive:false });
  function touchEnd(e) {
    if (!e.changedTouches.length || !t0) return;
    var dx = e.changedTouches[0].clientX - tx, dy = e.changedTouches[0].clientY - ty, dt = Date.now() - t0;
    if (dragging) {
      var vx = releaseVelocity(), effective = dragDx, d = effective < 0 ? 1 : -1;
      var commit = Math.abs(effective) > colW * 0.20 || (Math.abs(vx) > 0.28 && Math.abs(effective) > 14);
      edgeHint.style.opacity = '0';
      if (commit) {
        var n = curPage + d;
        if (n < 0 || n >= totalPages) { renderBase(); BooksBridge.notifyBoundary(d); }
        else animateTo(n, vx, false);
      } else { topWrap.style.opacity = '1'; animateTo(curPage, vx, false); }
    } else if (Math.hypot(dx,dy) < 10 && dt < 320 && !selectionActive()) {
      var rx = e.changedTouches[0].clientX / (window.innerWidth || 390);
      lastTouchTapAt = Date.now();
      if (rx < 0.28) window.goPageDelta(-1);
      else if (rx > 0.72) window.goPageDelta(1);
      else BooksBridge.notifyTap('center');
    }
    t0 = 0; dragging = false; locked = false; samples = [];
  }
  document.addEventListener('touchend', touchEnd, { passive:true });
  document.addEventListener('touchcancel', function(e){
    if (dragging) { edgeHint.style.opacity = '0'; topWrap.style.opacity = '1'; animateTo(curPage, 0, false); }
    t0 = 0; dragging = false; locked = false; samples = [];
  }, { passive:true });
  document.addEventListener('click', function(e){
    if (Date.now() - lastTouchTapAt < 450) return;
    var sel = window.getSelection ? window.getSelection().toString().trim() : '';
    if (sel) { BooksBridge.notifySelection(sel); return; }
    var rx = e.clientX / (window.innerWidth || 390);
    if (rx < 0.28) window.goPageDelta(-1);
    else if (rx > 0.72) window.goPageDelta(1);
    else BooksBridge.notifyTap('center');
  });
  document.addEventListener('selectionchange', function(){ var sel = window.getSelection ? window.getSelection().toString().trim() : ''; if (sel.length >= 2) BooksBridge.notifySelection(sel); });
  window.__swapChapter = function(html, chIdx, totCh, targetRatio, dir) {
    clearTimeout(turnTimer); turning = false; t0 = 0; chapterIdx = chIdx; totalChapters = totCh;
    col.innerHTML = html;
    if (colUnder && (mode === 'curl' || mode === 'fade')) syncUnderContent();
    clearTransitions();
    if (!paginated) {
      var tr = Math.min(1, Math.max(0, targetRatio || 0));
      var applyRatio = function() {
        var sh = Math.max(1, document.documentElement.scrollHeight - window.innerHeight);
        window.scrollTo(0, tr > 0 ? Math.round(sh * tr) : 0);
        BooksBridge.notifyPage(0, 1, Math.min(1, Math.max(0, window.scrollY / sh)));
      };
      requestAnimationFrame(applyRatio);
      var imgs = document.images;
      for (var i = 0; i < imgs.length; i++) {
        imgs[i].addEventListener('load', function(){ if (tr > 0) applyRatio(); }, { once:true });
      }
      return;
    }
    measure(targetRatio);
    if (dir !== 0 && !reduceMotion && mode !== 'fade') {
      if (mode === 'curl') {
        topWrap.style.transition = 'none';
        transform(topWrap, dir > 0 ? colW : -colW);
        requestAnimationFrame(function(){ requestAnimationFrame(function(){
          topWrap.style.transition = 'transform 200ms cubic-bezier(0.22,1,0.36,1)';
          transform(topWrap, 0);
        }); });
      } else {
        var base = -curPage * pageStride;
        col.style.transition = 'none'; transform(col, base + (dir > 0 ? colW : -colW));
        requestAnimationFrame(function(){ requestAnimationFrame(function(){
          col.style.transition = 'transform 200ms cubic-bezier(0.22,1,0.36,1)';
          transform(col, base);
        }); });
      }
    }
    notify();
  };
  window.addEventListener('scroll', function(){ if (!paginated && !scrollRaf) scrollRaf = requestAnimationFrame(function(){ scrollRaf = 0; measure(); }); }, { passive:true });
  window.addEventListener('resize', function(){ if (paginated) measure(totalPages > 1 ? curPage / (totalPages - 1) : 0); });
  function bootLayout() {
    if (initialized) return;
    if ((window.innerWidth || 0) < 100 || (window.innerHeight || 0) < 100) { requestAnimationFrame(bootLayout); return; }
    if (paginated) { if (!measure(initialRatio)) { requestAnimationFrame(bootLayout); return; } initialized = true; }
    else {
      function applyScrollTarget(){ var sh = Math.max(1, document.documentElement.scrollHeight - window.innerHeight); window.scrollTo(0, initialRatio > 0 ? Math.round(sh * initialRatio) : 0); }
      applyScrollTarget(); window.addEventListener('load', function(){ applyScrollTarget(); measure(); }, { once:true }); measure(); initialized = true;
    }
  }
  requestAnimationFrame(bootLayout);
})();
</script>
</body></html>"""
}

private class PdfHandle(
    val pfd: ParcelFileDescriptor,
    val renderer: PdfRenderer,
    val pageCount: Int,
) {
    var closed: Boolean = false
}

@Composable
private fun PdfBookPager(
    file: File,
    initialPage: Int,
    volumeSignal: Int,
    volumeDirection: Int,
    onTapCenter: () -> Unit,
    onClose: () -> Unit,
    onPageChanged: (Int, Int, Boolean) -> Unit,
) {
    val mutex = remember(file.absolutePath) { Mutex() }
    val openOutcome = remember(file.absolutePath) {
        runCatching {
            val pfd = ParcelFileDescriptor.open(file, ParcelFileDescriptor.MODE_READ_ONLY)
            val renderer = try {
                PdfRenderer(pfd)
            } catch (t: Throwable) {
                runCatching { pfd.close() }
                throw t
            }
            PdfHandle(pfd, renderer, max(1, renderer.pageCount))
        }.onFailure {
            runCatching { file.delete() }
        }
    }

    val handle = openOutcome.getOrNull()
    if (handle == null) {
        Box(
            modifier = Modifier.fillMaxSize().clickable(onClick = onTapCenter).padding(28.dp),
            contentAlignment = Alignment.Center,
        ) {
            Column(horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(12.dp)) {
                Text("无法打开此 PDF 文件（可能已损坏）", color = Color.White, fontSize = 15.sp)
                Button(onClick = onClose, shape = CircleShape) { Text("返回书库") }
            }
        }
        return
    }

    DisposableEffect(handle) {
        onDispose {
            CoroutineScope(Dispatchers.IO + NonCancellable).launch {
                mutex.withLock {
                    handle.closed = true
                    runCatching { handle.renderer.close() }
                    runCatching { handle.pfd.close() }
                }
            }
        }
    }

    val bitmapCache = remember(file.absolutePath) {
        object : android.util.LruCache<Int, Bitmap>(24 * 1024) {
            override fun sizeOf(key: Int, value: Bitmap): Int = maxOf(1, value.byteCount / 1024)
        }
    }
    val pageCount = handle.pageCount
    val safeInit = initialPage.coerceIn(0, max(0, pageCount - 1))
    val pagerState = rememberPagerState(initialPage = safeInit) { pageCount }

    LaunchedEffect(file.absolutePath, pageCount) {
        onPageChanged(safeInit, pageCount, false)
    }

    var lastReportedPage by remember(file.absolutePath) { mutableIntStateOf(safeInit) }
    LaunchedEffect(pagerState.currentPage) {
        if (pagerState.currentPage != lastReportedPage) {
            lastReportedPage = pagerState.currentPage
            onPageChanged(pagerState.currentPage, pageCount, true)
        }
    }

    var lastPdfVolSignal by remember { mutableIntStateOf(volumeSignal) }
    LaunchedEffect(volumeSignal) {
        if (volumeSignal != lastPdfVolSignal) {
            lastPdfVolSignal = volumeSignal
            if (volumeDirection != 0) {
                val next = (pagerState.currentPage + volumeDirection).coerceIn(0, max(0, pageCount - 1))
                if (next != pagerState.currentPage) pagerState.animateScrollToPage(next)
            }
        }
    }

    LaunchedEffect(pagerState.currentPage, handle) {
        val adjacent = listOf(pagerState.currentPage - 1, pagerState.currentPage + 1).filter { it in 0 until pageCount }
        withContext(Dispatchers.IO) {
            adjacent.forEach { idx ->
                if (bitmapCache.get(idx) == null) mutex.withLock {
                    if (!handle.closed && bitmapCache.get(idx) == null) {
                        runCatching {
                            handle.renderer.openPage(idx).use { page ->
                                val renderScale = 2.2f
                                val w = max(200, (page.width * renderScale).roundToInt()).coerceAtMost(1800)
                                val h = max(200, (page.height * renderScale).roundToInt()).coerceAtMost(2600)
                                Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888).also { b ->
                                    b.eraseColor(android.graphics.Color.WHITE)
                                    page.render(b, null, null, PdfRenderer.Page.RENDER_MODE_FOR_DISPLAY)
                                    bitmapCache.put(idx, b)
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    HorizontalPager(
        state = pagerState,
        beyondViewportPageCount = 1,
        modifier = Modifier.fillMaxSize(),
    ) { pageIdx ->
        var bmp by remember(pageIdx, handle) { mutableStateOf<Bitmap?>(bitmapCache.get(pageIdx)) }
        LaunchedEffect(pageIdx, handle) {
            bitmapCache.get(pageIdx)?.let { bmp = it; return@LaunchedEffect }
            bmp = withContext(Dispatchers.IO) {
                mutex.withLock {
                    if (handle.closed) return@withLock null
                    bitmapCache.get(pageIdx) ?: runCatching {
                        handle.renderer.openPage(pageIdx).use { page ->
                            val renderScale = 2.2f
                            val w = max(200, (page.width * renderScale).roundToInt()).coerceAtMost(1800)
                            val h = max(200, (page.height * renderScale).roundToInt()).coerceAtMost(2600)
                            Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888).also { b ->
                                b.eraseColor(android.graphics.Color.WHITE)
                                page.render(b, null, null, PdfRenderer.Page.RENDER_MODE_FOR_DISPLAY)
                                bitmapCache.put(pageIdx, b)
                            }
                        }
                    }.getOrNull()
                }
            }
        }
        var scale by remember { mutableFloatStateOf(1f) }
        val tState = rememberTransformableState { zoomChange, _, _ ->
            scale = (scale * zoomChange).coerceIn(1f, 3.2f)
        }
        Box(
            modifier = Modifier
                .fillMaxSize()
                .clickable(onClick = onTapCenter)
                .transformable(state = tState, enabled = true),
            contentAlignment = Alignment.Center,
        ) {
            val curBmp = bmp
            if (curBmp != null) {
                Image(
                    bitmap = curBmp.asImageBitmap(),
                    contentDescription = "PDF 第 ${pageIdx + 1} 页",
                    contentScale = ContentScale.Fit,
                    modifier = Modifier
                        .fillMaxSize()
                        .padding(horizontal = 6.dp, vertical = 48.dp)
                        .graphicsLayer(scaleX = scale, scaleY = scale),
                )
            } else {
                CircularProgressIndicator(color = Color(0xFF0A84FF))
            }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun TocAndNotesSheet(
    state: AppUiState,
    imageLoader: ImageLoader,
    coverUrl: String,
    isPdf: Boolean,
    onDismiss: () -> Unit,
    onSelectChapter: (Int) -> Unit,
    onSelectBookmark: (com.ebookstack.books.data.BookmarkItem) -> Unit,
    onDeleteBookmark: (String) -> Unit,
    onSelectAnnotation: (com.ebookstack.books.data.AnnotationItem) -> Unit,
    onDeleteAnnotation: (String) -> Unit,
) {
    val meta = state.reader.meta ?: return
    val r = state.reader
    var activeTab by remember { mutableIntStateOf(0) } // 0 TOC, 1 Bookmarks, 2 Annotations
    var tocQuery by remember { mutableStateOf("") }
    val scope = rememberCoroutineScope()
    val filteredToc = remember(meta.toc, tocQuery) {
        val q = tocQuery.trim()
        if (q.isBlank()) {
            meta.toc
        } else {
            meta.toc.filter { item ->
                item.title.contains(q, ignoreCase = true) || (item.index + 1).toString() == q
            }
        }
    }
    val activeIdxInFiltered = remember(filteredToc, r.currentChapterIdx) {
        filteredToc.indexOfFirst { it.index == r.currentChapterIdx }
    }
    val initialTocPos = remember(meta.book.id, r.currentChapterIdx) {
        val pos = meta.toc.indexOfFirst { it.index == r.currentChapterIdx }
        if (pos >= 0) (pos - 2).coerceAtLeast(0) else 0
    }
    val tocListState = rememberLazyListState(initialFirstVisibleItemIndex = initialTocPos)

    LaunchedEffect(activeTab, r.currentChapterIdx, tocQuery, isPdf) {
        if (activeTab == 0 && tocQuery.isBlank() && !isPdf && activeIdxInFiltered >= 0) {
            tocListState.scrollToItem((activeIdxInFiltered - 2).coerceAtLeast(0))
        }
    }

    ModalBottomSheet(
        onDismissRequest = onDismiss,
        containerColor = Color(0xFF161618),
        contentColor = Color.White,
        shape = RoundedCornerShape(topStart = 20.dp, topEnd = 20.dp),
    ) {
        Column(modifier = Modifier.fillMaxWidth().heightIn(max = 560.dp).padding(horizontal = 16.dp)) {
            Row(
                modifier = Modifier.fillMaxWidth().padding(bottom = 12.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                BookCoverArt(
                    title = meta.book.title,
                    author = meta.book.author,
                    ext = meta.book.ext,
                    coverUrl = coverUrl,
                    bookId = meta.book.id,
                    imageLoader = imageLoader,
                    mini = true,
                    modifier = Modifier.width(44.dp).aspectRatio(2f / 3f),
                )
                Column(modifier = Modifier.weight(1f)) {
                    Text(meta.book.title, color = Color.White, fontSize = 16.sp, fontWeight = FontWeight.Bold, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    val totCh = maxOf(r.currentChapter?.totalChapters ?: 1, meta.toc.size, meta.book.chapterCount, 1)
                    val curCh = r.currentChapter?.index ?: r.currentChapterIdx
                    val pct = kotlin.math.round(((curCh + r.scrollRatio.coerceIn(0.0, 1.0)) / totCh.toDouble()) * 100.0).toInt().coerceIn(0, 100)
                    val curTitle = r.currentChapter?.title.orEmpty().trim()
                    val sub = if (isPdf) {
                        "第 ${r.pdfPageIdx + 1} 页，共 ${r.pdfPageCount} 页"
                    } else {
                        val prefix = if (curTitle.isNotBlank()) "$curTitle · " else ""
                        "${prefix}第 ${curCh + 1}/$totCh 章 · $pct%"
                    }
                    Text(sub, color = Color(0xFF98989F), fontSize = 12.5.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
                }
                Box(
                    modifier = Modifier.size(30.dp).clip(CircleShape).background(Color(0xFF2C2C2E)).clickable(onClick = onDismiss),
                    contentAlignment = Alignment.Center,
                ) {
                    Icon(Icons.Outlined.Close, contentDescription = "关闭", tint = Color.White, modifier = Modifier.size(16.dp))
                }
            }

            Row(modifier = Modifier.fillMaxWidth().padding(bottom = 10.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                listOf("目录 (${meta.toc.size})", "书签 (${meta.bookmarks.size})", "批注 (${meta.annotations.size})").forEachIndexed { idx, lbl ->
                    val on = activeTab == idx
                    Box(
                        modifier = Modifier
                            .weight(1f)
                            .clip(CircleShape)
                            .background(if (on) Color(0xFF3A3A3C) else Color(0xFF242426))
                            .clickable { activeTab = idx }
                            .padding(vertical = 8.dp),
                        contentAlignment = Alignment.Center,
                    ) {
                        Text(lbl, color = if (on) Color.White else Color(0xFF98989F), fontSize = 12.5.sp, fontWeight = FontWeight.SemiBold)
                    }
                }
            }

            if (activeTab == 0 && !isPdf && meta.toc.size > 1) {
                Row(
                    modifier = Modifier.fillMaxWidth().padding(bottom = 8.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    OutlinedTextField(
                        value = tocQuery,
                        onValueChange = { tocQuery = it },
                        singleLine = true,
                        placeholder = { Text("搜索章节名或章号…", fontSize = 13.sp, color = Color(0xFF8E8E93)) },
                        modifier = Modifier.weight(1f),
                        colors = OutlinedTextFieldDefaults.colors(
                            focusedTextColor = Color.White,
                            unfocusedTextColor = Color.White,
                            focusedBorderColor = Color(0xFF0A84FF),
                            unfocusedBorderColor = Color(0xFF3A3A3C),
                        ),
                    )
                    Box(
                        modifier = Modifier
                            .clip(RoundedCornerShape(10.dp))
                            .background(Color(0xFF2C2C2E))
                            .clickable {
                                tocQuery = ""
                                val pos = meta.toc.indexOfFirst { it.index == r.currentChapterIdx }
                                if (pos >= 0) {
                                    scope.launch { tocListState.scrollToItem((pos - 2).coerceAtLeast(0)) }
                                }
                            }
                            .padding(horizontal = 12.dp, vertical = 14.dp),
                    ) {
                        Text("定位当前", color = Color(0xFF0A84FF), fontSize = 12.5.sp, fontWeight = FontWeight.SemiBold)
                    }
                }
            }

            HorizontalDivider(color = Color.White.copy(alpha = 0.08f))

            LazyColumn(state = tocListState, contentPadding = PaddingValues(vertical = 8.dp)) {
                when (activeTab) {
                    0 -> {
                        if (filteredToc.isEmpty()) {
                            item { Text("未找到匹配章节", color = Color(0xFF98989F), modifier = Modifier.padding(20.dp)) }
                        } else {
                            val totalCh = maxOf(1, meta.toc.size)
                            items(filteredToc, key = { it.index }) { item ->
                                val active = item.index == r.currentChapterIdx
                                val chPct = ((item.index.toFloat() / totalCh.toFloat()) * 100f).toInt()
                                Row(
                                    modifier = Modifier
                                        .fillMaxWidth()
                                        .clip(RoundedCornerShape(10.dp))
                                        .background(if (active) Color(0x260A84FF) else Color.Transparent)
                                        .clickable { onSelectChapter(item.index) }
                                        .padding(horizontal = 12.dp, vertical = 12.dp),
                                    horizontalArrangement = Arrangement.SpaceBetween,
                                    verticalAlignment = Alignment.CenterVertically,
                                ) {
                                    Text(
                                        item.title.ifBlank { "第 ${item.index + 1} 章" },
                                        color = if (active) Color(0xFF0A84FF) else Color(0xFFD1D5DB),
                                        fontSize = 14.5.sp,
                                        fontWeight = if (active) FontWeight.Bold else FontWeight.Normal,
                                        modifier = Modifier.weight(1f),
                                        maxLines = 1,
                                        overflow = TextOverflow.Ellipsis,
                                    )
                                    Spacer(Modifier.width(8.dp))
                                    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                                        if (active) {
                                            Box(
                                                modifier = Modifier
                                                    .clip(CircleShape)
                                                    .background(Color(0x330A84FF))
                                                    .padding(horizontal = 7.dp, vertical = 2.dp),
                                            ) {
                                                Text("当前", color = Color(0xFF0A84FF), fontSize = 10.5.sp, fontWeight = FontWeight.Bold)
                                            }
                                        }
                                        val rightText = if (totalCh > 4) "${item.index + 1} · $chPct%" else "${item.index + 1}"
                                        Text(
                                            rightText,
                                            color = if (active) Color(0xFF0A84FF) else Color(0xFF98989F),
                                            fontSize = 12.5.sp,
                                        )
                                    }
                                }
                            }
                        }
                    }
                    1 -> {
                        if (meta.bookmarks.isEmpty()) {
                            item { Text("暂无书签", color = Color(0xFF98989F), modifier = Modifier.padding(20.dp)) }
                        } else {
                            items(meta.bookmarks, key = { it.id }) { bm ->
                                Row(
                                    modifier = Modifier.fillMaxWidth().clickable { onSelectBookmark(bm) }.padding(12.dp),
                                    verticalAlignment = Alignment.CenterVertically,
                                    horizontalArrangement = Arrangement.SpaceBetween,
                                ) {
                                    Column(modifier = Modifier.weight(1f)) {
                                        Text(bm.chapterTitle.ifBlank { "第 ${bm.chapterIdx + 1} 章" }, color = Color.White, fontSize = 14.sp, fontWeight = FontWeight.SemiBold)
                                        if (bm.excerpt.isNotBlank()) Text(bm.excerpt, color = Color(0xFF98989F), fontSize = 12.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
                                    }
                                    IconButton(onClick = { onDeleteBookmark(bm.id) }) {
                                        Icon(Icons.Outlined.DeleteOutline, contentDescription = "删除书签", tint = Color(0xFFFF453A), modifier = Modifier.size(18.dp))
                                    }
                                }
                            }
                        }
                    }
                    else -> {
                        if (meta.annotations.isEmpty()) {
                            item { Text("长按正文选词即可添加批注笔记", color = Color(0xFF98989F), modifier = Modifier.padding(20.dp)) }
                        } else {
                            items(meta.annotations, key = { it.id }) { ann ->
                                Row(
                                    modifier = Modifier.fillMaxWidth().clickable { onSelectAnnotation(ann) }.padding(12.dp),
                                    verticalAlignment = Alignment.CenterVertically,
                                    horizontalArrangement = Arrangement.SpaceBetween,
                                ) {
                                    Column(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                                        Text(ann.quote, color = Color.White, fontSize = 14.sp, maxLines = 2, overflow = TextOverflow.Ellipsis)
                                        if (ann.note.isNotBlank()) Text("笔记：${ann.note}", color = Color(0xFF0A84FF), fontSize = 12.5.sp)
                                    }
                                    IconButton(onClick = { onDeleteAnnotation(ann.id) }) {
                                        Icon(Icons.Outlined.DeleteOutline, contentDescription = "删除批注", tint = Color(0xFFFF453A), modifier = Modifier.size(18.dp))
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun InBookSearchSheet(
    hits: List<com.ebookstack.books.data.ReaderSearchHit>,
    loading: Boolean,
    onSearch: (String) -> Unit,
    onHitClick: (com.ebookstack.books.data.ReaderSearchHit) -> Unit,
    onDismiss: () -> Unit,
) {
    var q by remember { mutableStateOf("") }
    ModalBottomSheet(
        onDismissRequest = onDismiss,
        containerColor = Color(0xFF161618),
        contentColor = Color.White,
        shape = RoundedCornerShape(topStart = 20.dp, topEnd = 20.dp),
    ) {
        Column(modifier = Modifier.fillMaxWidth().heightIn(min = 340.dp, max = 560.dp).padding(horizontal = 16.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                OutlinedTextField(
                    value = q,
                    onValueChange = { q = it },
                    placeholder = { Text("键入一个字词", color = Color(0xFF98989F), fontSize = 14.sp) },
                    leadingIcon = { Icon(Icons.Outlined.Search, null, tint = Color(0xFF98989F)) },
                    singleLine = true,
                    keyboardOptions = KeyboardOptions(imeAction = ImeAction.Search),
                    keyboardActions = KeyboardActions(onSearch = { onSearch(q) }),
                    shape = RoundedCornerShape(12.dp),
                    modifier = Modifier.weight(1f),
                )
                Text("取消", color = Color.White, fontSize = 15.sp, modifier = Modifier.clickable(onClick = onDismiss).padding(6.dp))
            }
            Spacer(Modifier.height(10.dp))
            if (loading) {
                Box(modifier = Modifier.fillMaxWidth().padding(24.dp), contentAlignment = Alignment.Center) {
                    CircularProgressIndicator(color = Color(0xFF0A84FF))
                }
            } else {
                LazyColumn(contentPadding = PaddingValues(bottom = 24.dp)) {
                    items(hits) { hit ->
                        Column(
                            modifier = Modifier
                                .fillMaxWidth()
                                .clickable { onHitClick(hit) }
                                .padding(vertical = 10.dp),
                            verticalArrangement = Arrangement.spacedBy(4.dp),
                        ) {
                            Text(hit.chapterTitle.ifBlank { "第 ${hit.chapterIdx + 1} 章" }, color = Color(0xFF0A84FF), fontSize = 12.5.sp, fontWeight = FontWeight.SemiBold)
                            Text(hit.snippet, color = Color.White, fontSize = 14.sp, maxLines = 2, overflow = TextOverflow.Ellipsis)
                        }
                        HorizontalDivider(color = Color.White.copy(alpha = 0.08f))
                    }
                }
            }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun ThemeSettingsSheet(
    prefs: ReaderPrefs,
    onUpdatePrefs: ((ReaderPrefs) -> ReaderPrefs) -> Unit,
    onOpenCustom: () -> Unit,
    onDismiss: () -> Unit,
) {
    var showPageMenu by remember { mutableStateOf(false) }
    val pageLabels = mapOf("slide" to "滑动", "curl" to "卷页", "fade" to "快速淡入淡出", "scroll" to "滚动")
    val isDark = prefs.appearance == "dark"

    ModalBottomSheet(
        onDismissRequest = onDismiss,
        containerColor = Color(0xFF1F1F23),
        contentColor = Color.White,
        shape = RoundedCornerShape(topStart = 22.dp, topEnd = 22.dp),
    ) {
        Column(
            modifier = Modifier.fillMaxWidth().padding(horizontal = 18.dp).padding(bottom = 26.dp),
            verticalArrangement = Arrangement.spacedBy(16.dp),
        ) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Text("主题与设置", fontSize = 18.sp, fontWeight = FontWeight.Bold)
                Box(
                    modifier = Modifier.size(30.dp).clip(CircleShape).background(Color(0xFF3A3A3C)).clickable(onClick = onDismiss),
                    contentAlignment = Alignment.Center,
                ) {
                    Icon(Icons.Outlined.Close, contentDescription = "关闭", tint = Color.White, modifier = Modifier.size(16.dp))
                }
            }

            // [小 | 大] + PageTurn + Appearance
            Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp), verticalAlignment = Alignment.CenterVertically) {
                Row(
                    modifier = Modifier.weight(1f).clip(CircleShape).background(Color(0xFF323236)),
                ) {
                    Box(
                        modifier = Modifier.weight(1f).clickable {
                            onUpdatePrefs { it.copy(fontSize = (it.fontSize - 1).coerceAtLeast(14)) }
                        }.padding(vertical = 10.dp),
                        contentAlignment = Alignment.Center,
                    ) { Text("小", fontSize = 14.sp, fontWeight = FontWeight.Bold) }
                    Box(
                        modifier = Modifier.weight(1f).clickable {
                            onUpdatePrefs { it.copy(fontSize = (it.fontSize + 1).coerceAtMost(28)) }
                        }.padding(vertical = 10.dp),
                        contentAlignment = Alignment.Center,
                    ) { Text("大", fontSize = 17.sp, fontWeight = FontWeight.Bold) }
                }
                Box {
                    Box(
                        modifier = Modifier
                            .clip(CircleShape)
                            .background(Color(0xFF323236))
                            .clickable { showPageMenu = true }
                            .padding(horizontal = 14.dp, vertical = 10.dp),
                    ) {
                        Text(pageLabels[prefs.pageTurn] ?: "滑动", fontSize = 13.sp, fontWeight = FontWeight.Medium)
                    }
                    DropdownMenu(expanded = showPageMenu, onDismissRequest = { showPageMenu = false }, containerColor = Color(0xFF2C2C2E)) {
                        pageLabels.forEach { (k, label) ->
                            DropdownMenuItem(
                                text = { Text((if (prefs.pageTurn == k) "✓ " else "   ") + label, color = Color.White) },
                                onClick = { showPageMenu = false; onUpdatePrefs { it.copy(pageTurn = k) } },
                            )
                        }
                    }
                }
                Box(
                    modifier = Modifier
                        .size(40.dp)
                        .clip(CircleShape)
                        .background(Color(0xFF323236))
                        .clickable {
                            onUpdatePrefs { it.copy(appearance = if (it.appearance == "dark") "light" else "dark") }
                        },
                    contentAlignment = Alignment.Center,
                ) {
                    Icon(if (isDark) Icons.Outlined.DarkMode else Icons.Outlined.LightMode, contentDescription = "切换浅深", tint = Color.White, modifier = Modifier.size(18.dp))
                }
            }

            // Brightness slider
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                Icon(Icons.Outlined.BrightnessLow, contentDescription = null, tint = Color(0xFF98989F), modifier = Modifier.size(18.dp))
                Slider(
                    value = prefs.brightness.toFloat(),
                    onValueChange = { v -> onUpdatePrefs { it.copy(brightness = v.roundToInt().coerceIn(45, 100)) } },
                    valueRange = 45f..100f,
                    colors = SliderDefaults.colors(thumbColor = Color.White, activeTrackColor = Color.White),
                    modifier = Modifier.weight(1f),
                )
                Icon(Icons.Outlined.BrightnessHigh, contentDescription = null, tint = Color.White, modifier = Modifier.size(19.dp))
            }

            // 6 Apple Books Theme Preset Tiles (3x2 grid)
            READER_PRESETS.chunked(3).forEach { rowPresets ->
                Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    rowPresets.forEach { p ->
                        val active = prefs.preset == p.key
                        val tileBg = if (isDark) p.bgDarkColor else p.bgLightColor
                        val tileFg = if (isDark) p.fgDarkColor else p.fgLightColor
                        Column(
                            modifier = Modifier
                                .weight(1f)
                                .clip(RoundedCornerShape(14.dp))
                                .background(tileBg)
                                .border(if (active) 2.dp else 1.dp, if (active) Color.White else Color.White.copy(alpha = 0.14f), RoundedCornerShape(14.dp))
                                .clickable { onUpdatePrefs { it.copy(preset = p.key) } }
                                .padding(vertical = 14.dp),
                            horizontalAlignment = Alignment.CenterHorizontally,
                            verticalArrangement = Arrangement.spacedBy(4.dp),
                        ) {
                            Text(
                                "大小",
                                color = tileFg,
                                fontSize = 18.sp,
                                fontWeight = if (p.defaultBold) FontWeight.Bold else FontWeight.Medium,
                            )
                            Text(p.label, color = tileFg.copy(alpha = 0.8f), fontSize = 12.sp)
                        }
                    }
                }
            }

            // Custom Typography Pill
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .clip(CircleShape)
                    .background(Color(0xFF323236))
                    .clickable(onClick = onOpenCustom)
                    .padding(vertical = 12.dp),
                horizontalArrangement = Arrangement.Center,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Icon(Icons.Outlined.Settings, contentDescription = null, tint = Color.White, modifier = Modifier.size(18.dp))
                Spacer(Modifier.width(8.dp))
                Text("自定义", fontSize = 15.sp, fontWeight = FontWeight.SemiBold)
            }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun CustomTypographySheet(
    prefs: ReaderPrefs,
    onUpdatePrefs: ((ReaderPrefs) -> ReaderPrefs) -> Unit,
    onDone: () -> Unit,
    onCancel: () -> Unit,
) {
    val fonts = listOf("original" to "原始", "sans" to "苹方", "serif" to "宋体", "kai" to "楷体", "round" to "圆体")
    ModalBottomSheet(
        onDismissRequest = onDone,
        containerColor = Color(0xFF1F1F23),
        contentColor = Color.White,
        shape = RoundedCornerShape(topStart = 22.dp, topEnd = 22.dp),
    ) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .verticalScroll(rememberScrollState())
                .padding(horizontal = 18.dp)
                .padding(bottom = 26.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
                Text("返回", color = Color(0xFF0A84FF), fontSize = 15.sp, modifier = Modifier.clickable(onClick = onCancel))
                Text("自定义主题", fontSize = 17.sp, fontWeight = FontWeight.Bold)
                Text("完成", color = Color(0xFF0A84FF), fontSize = 15.sp, fontWeight = FontWeight.SemiBold, modifier = Modifier.clickable(onClick = onDone))
            }

            Text("字体", color = Color(0xFF98989F), fontSize = 13.sp)
            Column(
                modifier = Modifier.fillMaxWidth().clip(RoundedCornerShape(14.dp)).background(Color(0xFF2C2C2E)),
            ) {
                fonts.forEachIndexed { idx, (key, label) ->
                    Row(
                        modifier = Modifier.fillMaxWidth().clickable { onUpdatePrefs { it.copy(font = key) } }.padding(horizontal = 16.dp, vertical = 12.dp),
                        horizontalArrangement = Arrangement.SpaceBetween,
                    ) {
                        Text(label, fontSize = 15.sp)
                        if (prefs.font == key) Text("✓", color = Color(0xFF0A84FF), fontWeight = FontWeight.Bold)
                    }
                    if (idx < fonts.lastIndex) HorizontalDivider(color = Color.White.copy(alpha = 0.08f))
                }
            }

            Row(
                modifier = Modifier.fillMaxWidth().clip(RoundedCornerShape(14.dp)).background(Color(0xFF2C2C2E)).padding(horizontal = 16.dp, vertical = 6.dp),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Text("粗体文本", fontSize = 15.sp)
                Switch(checked = prefs.boldText, onCheckedChange = { b -> onUpdatePrefs { it.copy(boldText = b) } })
            }

            Column(modifier = Modifier.fillMaxWidth().clip(RoundedCornerShape(14.dp)).background(Color(0xFF2C2C2E)).padding(14.dp)) {
                Text("行间距：${"%.2f".format(prefs.lineHeight)}", fontSize = 13.5.sp)
                Slider(
                    value = prefs.lineHeight,
                    onValueChange = { v -> onUpdatePrefs { it.copy(lineHeight = (v * 20).roundToInt() / 20f) } },
                    valueRange = 1.3f..2.3f,
                )
                Text("字间距：${prefs.charSpacing}%", fontSize = 13.5.sp)
                Slider(
                    value = prefs.charSpacing.toFloat(),
                    onValueChange = { v -> onUpdatePrefs { it.copy(charSpacing = v.roundToInt().coerceIn(0, 16)) } },
                    valueRange = 0f..16f,
                )
            }
        }
    }
}
