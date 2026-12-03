package com.ebookstack.books.ui.home

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.MenuBook
import androidx.compose.material.icons.outlined.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.Dialog
import coil.ImageLoader
import coil.compose.AsyncImage
import coil.request.ImageRequest
import com.ebookstack.books.AppUiState
import com.ebookstack.books.data.BookItem
import com.ebookstack.books.ui.components.*
import com.ebookstack.books.ui.theme.LocalAppleColors
import kotlin.math.max

@Composable
fun HomeScreen(
    state: AppUiState,
    imageLoader: ImageLoader,
    resolveUrl: (String) -> String,
    onToggleTheme: () -> Unit,
    onOpenAccount: () -> Unit,
    onOpenLogin: () -> Unit,
    onGoSearch: () -> Unit,
    onGoLibrary: () -> Unit,
    onUploadClick: () -> Unit,
    onOpenGoal: () -> Unit,
    onOpenBook: (String) -> Unit,
    onOpenBookMenu: (BookItem, Boolean) -> Unit,
    onDownloadBook: (BookItem) -> Unit,
) {
    val c = LocalAppleColors.current

    LazyColumn(
        modifier = Modifier.fillMaxSize().background(c.bg),
        contentPadding = PaddingValues(horizontal = 16.dp, vertical = 14.dp),
        verticalArrangement = Arrangement.spacedBy(24.dp),
    ) {
        // Apple Books Home Large Header + Top-Right Goal Ring, Theme & Account Avatar
        item {
            Row(
                modifier = Modifier.fillMaxWidth().padding(top = 4.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.SpaceBetween,
            ) {
                Text(
                    text = "主页",
                    color = c.text,
                    fontSize = 31.sp,
                    fontWeight = FontWeight.ExtraBold,
                    letterSpacing = (-0.5).sp,
                )
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    GoalRingPill(
                        minutes = state.goalSummary.todayMinutes,
                        targetMins = state.goalSummary.targetMins,
                        ratio = state.goalSummary.ratio,
                        onClick = onOpenGoal,
                    )
                    Box(
                        modifier = Modifier
                            .size(34.dp)
                            .clip(CircleShape)
                            .background(c.surface)
                            .border(1.dp, c.line, CircleShape)
                            .clickable(onClick = onToggleTheme),
                        contentAlignment = Alignment.Center,
                    ) {
                        Icon(
                            imageVector = if (state.isDarkTheme) Icons.Outlined.DarkMode else Icons.Outlined.LightMode,
                            contentDescription = "切换外观",
                            tint = c.text,
                            modifier = Modifier.size(17.dp),
                        )
                    }
                    AccountAvatarButton(
                        username = state.authMe?.user?.username,
                        isSignedIn = state.isLoggedIn,
                        onClick = onOpenAccount,
                    )
                }
            }
        }

        // Guest Mode Welcome Card
        if (!state.isLoggedIn) {
            item {
                GuestHomeCard(
                    serverError = state.serverError,
                    onLogin = onOpenLogin,
                    onExploreSearch = onGoSearch,
                )
            }
            return@LazyColumn
        }

        // Empty Signed-in Library Hero
        if (state.homeBooks.isEmpty()) {
            item {
                Column(
                    modifier = Modifier
                        .fillMaxWidth()
                        .clip(RoundedCornerShape(20.dp))
                        .background(c.surface)
                        .border(1.dp, c.line, RoundedCornerShape(20.dp))
                        .padding(horizontal = 24.dp, vertical = 32.dp),
                    horizontalAlignment = Alignment.CenterHorizontally,
                    verticalArrangement = Arrangement.spacedBy(12.dp),
                ) {
                    Icon(Icons.AutoMirrored.Outlined.MenuBook, contentDescription = null, tint = c.blue, modifier = Modifier.size(38.dp))
                    Text("开始你的云端阅读", color = c.text, fontSize = 20.sp, fontWeight = FontWeight.Bold)
                    Text(
                        "在「搜索」一键获取图书入库，或直接上传本地电子书（EPUB / PDF / MOBI / AZW3 / TXT / FB2 / DOCX 等），全端同步阅读进度与批注。",
                        color = c.muted,
                        fontSize = 13.5.sp,
                        textAlign = TextAlign.Center,
                        lineHeight = 20.sp,
                    )
                    Row(horizontalArrangement = Arrangement.spacedBy(10.dp), modifier = Modifier.padding(top = 4.dp)) {
                        Button(
                            onClick = onGoSearch,
                            shape = CircleShape,
                            colors = ButtonDefaults.buttonColors(containerColor = c.pillBg, contentColor = c.pillFg),
                        ) {
                            Text("去搜索图书", fontWeight = FontWeight.SemiBold)
                        }
                        OutlinedButton(onClick = onUploadClick, shape = CircleShape) {
                            Text("上传本地图书", color = c.text)
                        }
                    }
                }
            }
        } else {
            // Continue Reading Horizontal Frosted Cards
            if (state.continueReading.isNotEmpty()) {
                item {
                    Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                        Text("继续阅读", color = c.text, fontSize = 20.sp, fontWeight = FontWeight.Bold)
                        LazyRow(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                            items(state.continueReading, key = { it.id }) { book ->
                                ContinueReadingCard(
                                    book = book,
                                    imageLoader = imageLoader,
                                    coverUrl = resolveUrl(book.coverUrl),
                                    isDownloaded = state.downloadedBookIds.contains(book.id),
                                    downloadProgress = state.downloadingProgress[book.id],
                                    onOpen = { onOpenBook(book.id) },
                                    onDownload = { onDownloadBook(book) },
                                    onMenu = { onOpenBookMenu(book, true) },
                                )
                            }
                        }
                    }
                }
            }

            // Recent Books Rail
            item {
                val recent = remember(state.homeBooks) {
                    state.homeBooks.sortedByDescending { it.addedAt }.take(10)
                }
                Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text("最近入库", color = c.text, fontSize = 20.sp, fontWeight = FontWeight.Bold)
                        Text(
                            "全部书库 ›",
                            color = c.muted,
                            fontSize = 13.5.sp,
                            fontWeight = FontWeight.Medium,
                            modifier = Modifier.clickable(onClick = onGoLibrary).padding(4.dp),
                        )
                    }
                    LazyRow(horizontalArrangement = Arrangement.spacedBy(14.dp)) {
                        items(recent, key = { it.id }) { book ->
                            Column(
                                modifier = Modifier
                                    .width(114.dp)
                                    .clickable { onOpenBook(book.id) },
                                verticalArrangement = Arrangement.spacedBy(6.dp),
                            ) {
                                BookCoverArt(
                                    title = book.title,
                                    author = book.author,
                                    ext = book.ext,
                                    coverUrl = resolveUrl(book.coverUrl),
                                    bookId = book.id,
                                    imageLoader = imageLoader,
                                    modifier = Modifier.fillMaxWidth().aspectRatio(2f / 3f),
                                )
                                Text(
                                    text = book.title,
                                    color = c.text,
                                    fontSize = 13.sp,
                                    fontWeight = FontWeight.SemiBold,
                                    maxLines = 1,
                                    overflow = TextOverflow.Ellipsis,
                                )
                                Row(
                                    modifier = Modifier.fillMaxWidth(),
                                    horizontalArrangement = Arrangement.SpaceBetween,
                                    verticalAlignment = Alignment.CenterVertically,
                                ) {
                                    BookProgressBadge(book)
                                    val isDl = state.downloadedBookIds.contains(book.id)
                                    val dlProg = state.downloadingProgress[book.id]
                                    if (!isDl || dlProg != null) {
                                        BookCloudActionButton(
                                            isDownloaded = isDl,
                                            downloadProgress = dlProg,
                                            onDownload = { onDownloadBook(book) },
                                        )
                                    } else {
                                        Text(book.ext.uppercase(), color = c.dim, fontSize = 10.5.sp)
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }

        // 1:1 Apple Books Reading Goal Semi-Circular Gauge & 7-Day Streak
        item {
            val featured = state.continueReading.firstOrNull() ?: state.homeBooks.firstOrNull()
            ReadingGoalSection(
                summary = state.goalSummary,
                featuredBook = featured,
                onAdjustGoal = onOpenGoal,
                onFeaturedAction = {
                    if (featured != null) onOpenBook(featured.id) else onGoSearch()
                },
            )
            Spacer(Modifier.height(12.dp))
        }
    }
}

@Composable
private fun GuestHomeCard(
    serverError: String,
    onLogin: () -> Unit,
    onExploreSearch: () -> Unit,
) {
    val c = LocalAppleColors.current
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(20.dp))
            .background(c.surface)
            .border(1.dp, c.line, RoundedCornerShape(20.dp))
            .padding(horizontal = 22.dp, vertical = 30.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Box(
            modifier = Modifier
                .size(56.dp)
                .clip(RoundedCornerShape(16.dp))
                .background(c.surface2),
            contentAlignment = Alignment.Center,
        ) {
            Icon(Icons.Outlined.Person, contentDescription = null, tint = c.text, modifier = Modifier.size(30.dp))
        }
        Text("登录你的云书房", color = c.text, fontSize = 21.sp, fontWeight = FontWeight.Bold)
        Text(
            "登录后同步私人书架、藏书、每日阅读目标与搜索历史；未登录也可直接先去「搜索」逛一逛。",
            color = c.muted,
            fontSize = 13.5.sp,
            textAlign = TextAlign.Center,
            lineHeight = 20.sp,
        )
        if (serverError.isNotBlank()) {
            Text(
                "连接提示：$serverError（可在右上角「账户」修改服务器地址）",
                color = c.red,
                fontSize = 12.sp,
                textAlign = TextAlign.Center,
            )
        }
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp), modifier = Modifier.padding(top = 6.dp)) {
            Button(
                onClick = onLogin,
                shape = CircleShape,
                colors = ButtonDefaults.buttonColors(containerColor = c.pillBg, contentColor = c.pillFg),
            ) {
                Text("登录账号", fontWeight = FontWeight.SemiBold)
            }
            OutlinedButton(onClick = onExploreSearch, shape = CircleShape) {
                Text("先去搜索逛逛", color = c.text)
            }
        }
    }
}

@Composable
private fun ContinueReadingCard(
    book: BookItem,
    imageLoader: ImageLoader,
    coverUrl: String,
    isDownloaded: Boolean,
    downloadProgress: Float?,
    onOpen: () -> Unit,
    onDownload: () -> Unit,
    onMenu: () -> Unit,
) {
    val c = LocalAppleColors.current
    val pct = (book.progress?.percent ?: 0.0).toInt().coerceIn(0, 100)
    val sub = listOfNotNull(
        book.author.takeIf { it.isNotBlank() },
        book.progress?.chapterTitle?.takeIf { it.isNotBlank() },
    ).joinToString(" · ").ifBlank { book.ext.uppercase() }

    Box(
        modifier = Modifier
            .width(308.dp)
            .clip(RoundedCornerShape(16.dp))
            .background(c.surface)
            .border(1.dp, c.line, RoundedCornerShape(16.dp))
            .clickable(onClick = onOpen),
    ) {
        if (coverUrl.isNotBlank()) {
            AsyncImage(
                model = ImageRequest.Builder(LocalContext.current).data(coverUrl).build(),
                imageLoader = imageLoader,
                contentDescription = null,
                contentScale = ContentScale.Crop,
                modifier = Modifier.matchParentSize().alpha(0.18f),
            )
        }
        Row(
            modifier = Modifier.padding(14.dp),
            horizontalArrangement = Arrangement.spacedBy(12.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            BookCoverArt(
                title = book.title,
                author = book.author,
                ext = book.ext,
                coverUrl = coverUrl,
                bookId = book.id,
                imageLoader = imageLoader,
                mini = true,
                modifier = Modifier.width(64.dp).aspectRatio(2f / 3f),
            )
            Column(
                modifier = Modifier.weight(1f),
                verticalArrangement = Arrangement.spacedBy(6.dp),
            ) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.Top,
                    horizontalArrangement = Arrangement.SpaceBetween,
                ) {
                    Text(
                        text = book.title,
                        color = c.text,
                        fontSize = 15.5.sp,
                        fontWeight = FontWeight.Bold,
                        maxLines = 2,
                        overflow = TextOverflow.Ellipsis,
                        modifier = Modifier.weight(1f),
                    )
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(10.dp),
                    ) {
                        BookCloudActionButton(
                            isDownloaded = isDownloaded,
                            downloadProgress = downloadProgress,
                            onDownload = onDownload,
                        )
                        Icon(
                            imageVector = Icons.Outlined.MoreHoriz,
                            contentDescription = "更多操作",
                            tint = c.muted,
                            modifier = Modifier.size(22.dp).clickable(onClick = onMenu),
                        )
                    }
                }
                Text(
                    text = sub,
                    color = c.muted,
                    fontSize = 12.sp,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
                LinearProgressIndicator(
                    progress = { (max(2, pct) / 100f) },
                    modifier = Modifier.fillMaxWidth().height(4.dp).clip(CircleShape),
                    color = c.blue,
                    trackColor = c.lineStrong,
                )
                Text(
                    text = if (book.status == "finished") "已读完" else if (pct > 0) "图书 · $pct%" else "新添加",
                    color = c.muted,
                    fontSize = 11.5.sp,
                )
            }
        }
    }
}

@Composable
private fun ReadingGoalSection(
    summary: com.ebookstack.books.GoalSummaryUi,
    featuredBook: BookItem?,
    onAdjustGoal: () -> Unit,
    onFeaturedAction: () -> Unit,
) {
    val c = LocalAppleColors.current
    Column(
        modifier = Modifier.fillMaxWidth().padding(top = 8.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        Text("阅读目标", color = c.text, fontSize = 22.sp, fontWeight = FontWeight.Bold)
        Text(
            "坚持每天阅读，提升你的数据，以激励你读完更多图书。",
            color = c.muted,
            fontSize = 13.sp,
            textAlign = TextAlign.Center,
        )

        Spacer(Modifier.height(4.dp))

        // Semi-Circular Cyan-Blue Gauge
        Box(
            modifier = Modifier.width(256.dp).height(146.dp),
            contentAlignment = Alignment.BottomCenter,
        ) {
            Canvas(modifier = Modifier.fillMaxSize().padding(horizontal = 12.dp, vertical = 8.dp)) {
                val stroke = 13.dp.toPx()
                val arcW = size.width - stroke
                val arcH = arcW
                val tl = Offset(stroke / 2f, stroke / 2f)
                val sz = Size(arcW, arcH)
                drawArc(
                    color = c.surface2,
                    startAngle = 180f,
                    sweepAngle = 180f,
                    useCenter = false,
                    topLeft = tl,
                    size = sz,
                    style = Stroke(width = stroke, cap = StrokeCap.Round),
                )
                if (summary.todaySeconds > 0) {
                    val sweep = 180f * summary.ratio.coerceIn(0.03f, 1f)
                    drawArc(
                        brush = Brush.horizontalGradient(listOf(c.gaugeStart, c.gaugeEnd)),
                        startAngle = 180f,
                        sweepAngle = sweep,
                        useCenter = false,
                        topLeft = tl,
                        size = sz,
                        style = Stroke(width = stroke, cap = StrokeCap.Round),
                    )
                }
            }
            Column(
                horizontalAlignment = Alignment.CenterHorizontally,
                modifier = Modifier.padding(bottom = 12.dp),
            ) {
                Text("今日阅读进度", color = c.text, fontSize = 13.sp, fontWeight = FontWeight.Medium)
                Text(
                    text = "${summary.todayMinutes}",
                    color = c.text,
                    fontSize = 46.sp,
                    fontWeight = FontWeight.Bold,
                    lineHeight = 50.sp,
                )
                Text(
                    text = "(目标 ${summary.targetMins} 分钟) ›",
                    color = c.muted,
                    fontSize = 13.sp,
                    modifier = Modifier.clickable(onClick = onAdjustGoal).padding(4.dp),
                )
            }
        }

        // Featured Continue Reading CTA Capsule
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 18.dp, vertical = 4.dp)
                .clip(CircleShape)
                .background(c.surface)
                .border(1.dp, c.line, CircleShape)
                .clickable(onClick = onFeaturedAction)
                .padding(vertical = 12.dp, horizontal = 20.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            Text(
                text = if (featuredBook != null) "继续阅读" else "探索图书",
                color = c.text,
                fontSize = 15.sp,
                fontWeight = FontWeight.SemiBold,
            )
            Text(
                text = featuredBook?.title ?: "去搜索发现好书",
                color = c.muted,
                fontSize = 12.sp,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
        }

        // 7-day Streak Circles (周日..周六)
        Row(
            modifier = Modifier.fillMaxWidth().padding(top = 6.dp),
            horizontalArrangement = Arrangement.Center,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            summary.weekDays.forEachIndexed { idx, day ->
                if (idx > 0) {
                    val prev = summary.weekDays[idx - 1]
                    val lit = prev.metGoal && (day.metGoal || day.isToday)
                    Box(
                        modifier = Modifier
                            .width(12.dp)
                            .height(2.5.dp)
                            .background(if (lit) c.blue else c.lineStrong),
                    )
                }
                val bg = if (day.metGoal) c.blue else c.surface
                val bd = when {
                    day.metGoal -> c.blue
                    day.isToday -> c.blue
                    else -> c.lineStrong
                }
                val fg = when {
                    day.metGoal -> Color.White
                    day.isFuture -> c.dim
                    else -> c.text
                }
                Box(
                    modifier = Modifier
                        .size(34.dp)
                        .clip(CircleShape)
                        .background(bg)
                        .border(1.5.dp, bd, CircleShape),
                    contentAlignment = Alignment.Center,
                ) {
                    Text(day.label, color = fg, fontSize = 10.sp, fontWeight = FontWeight.SemiBold)
                }
            }
        }

        Text(
            text = if (summary.currentStreak > 0) "延长你的 ${summary.currentStreak} 天连续阅读记录。" else "今日开始你的连续阅读记录。",
            color = c.text,
            fontSize = 13.5.sp,
            fontWeight = FontWeight.Medium,
            modifier = Modifier.padding(top = 4.dp),
        )
        Text(
            text = "记录是 ${summary.bestStreak} 天。",
            color = c.muted,
            fontSize = 12.5.sp,
        )
    }
}

@Composable
fun ReadingGoalDialog(
    currentTargetMins: Int,
    onSave: (Int) -> Unit,
    onDismiss: () -> Unit,
) {
    val c = LocalAppleColors.current
    var mins by remember(currentTargetMins) { mutableIntStateOf(currentTargetMins.coerceIn(5, 480)) }
    val presets = listOf(15, 30, 45, 60, 120, 300)

    Dialog(onDismissRequest = onDismiss) {
        Surface(color = c.surface, contentColor = c.text, shape = RoundedCornerShape(18.dp), modifier = Modifier.fillMaxWidth()) {
            Column(modifier = Modifier.padding(18.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
                Text("每日阅读目标", fontSize = 18.sp, fontWeight = FontWeight.Bold)
                Text("选择每天计划阅读的时长（分钟）：", color = c.muted, fontSize = 13.sp)

                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    presets.chunked(3).forEach { rowPresets ->
                        Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            rowPresets.forEach { p ->
                                val active = p == mins
                                Box(
                                    modifier = Modifier
                                        .weight(1f)
                                        .clip(RoundedCornerShape(10.dp))
                                        .background(if (active) c.blueSoft else c.surface2)
                                        .border(1.dp, if (active) c.blue else c.line, RoundedCornerShape(10.dp))
                                        .clickable { mins = p }
                                        .padding(vertical = 10.dp),
                                    contentAlignment = Alignment.Center,
                                ) {
                                    Text("${p} 分钟", color = if (active) c.blue else c.text, fontSize = 13.sp, fontWeight = FontWeight.SemiBold)
                                }
                            }
                        }
                    }
                }

                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.SpaceBetween,
                ) {
                    OutlinedButton(onClick = { mins = (mins - 5).coerceAtLeast(5) }, shape = CircleShape) {
                        Text("− 5 分钟", color = c.text)
                    }
                    Text("$mins 分钟", color = c.text, fontSize = 18.sp, fontWeight = FontWeight.Bold)
                    OutlinedButton(onClick = { mins = (mins + 5).coerceAtMost(480) }, shape = CircleShape) {
                        Text("+ 5 分钟", color = c.text)
                    }
                }

                Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.End) {
                    TextButton(onClick = onDismiss) { Text("取消", color = c.muted) }
                    Spacer(Modifier.width(8.dp))
                    Button(
                        onClick = { onSave(mins); onDismiss() },
                        shape = CircleShape,
                        colors = ButtonDefaults.buttonColors(containerColor = c.pillBg, contentColor = c.pillFg),
                    ) {
                        Text("保存目标", fontWeight = FontWeight.SemiBold)
                    }
                }
            }
        }
    }
}
