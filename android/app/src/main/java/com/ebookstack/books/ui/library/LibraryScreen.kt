package com.ebookstack.books.ui.library

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.KeyboardArrowLeft
import androidx.compose.material.icons.automirrored.outlined.KeyboardArrowRight
import androidx.compose.material.icons.automirrored.outlined.List
import androidx.compose.material.icons.automirrored.outlined.MenuBook
import androidx.compose.material.icons.outlined.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import coil.ImageLoader
import com.ebookstack.books.AppUiState
import com.ebookstack.books.LibraryFilterState
import com.ebookstack.books.data.BookItem
import com.ebookstack.books.data.CollectionItem
import com.ebookstack.books.ui.components.BookCloudActionButton
import com.ebookstack.books.ui.components.BookCoverArt
import com.ebookstack.books.ui.components.BookProgressBadge
import com.ebookstack.books.ui.components.TextInputDialog
import com.ebookstack.books.ui.theme.LocalAppleColors
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId

@Composable
fun LibraryScreen(
    state: AppUiState,
    imageLoader: ImageLoader,
    resolveUrl: (String) -> String,
    onOpenLogin: () -> Unit,
    onGoSearch: () -> Unit,
    onUploadClick: () -> Unit,
    onUpdateFilter: ((LibraryFilterState) -> LibraryFilterState, Boolean) -> Unit,
    onToggleSelectBook: (String) -> Unit,
    onSelectAllOrClear: () -> Unit,
    onBatchAction: (String, String) -> Unit,
    onOpenBatchCollections: () -> Unit,
    onCreateCollection: (String) -> Unit,
    onRenameCollection: (String, String) -> Unit,
    onDeleteCollection: (String) -> Unit,
    onMoveCollection: (Int, Int) -> Unit,
    onOpenBook: (String) -> Unit,
    onOpenBookMenu: (BookItem) -> Unit,
    onDownloadBook: (BookItem) -> Unit,
    onRemoveAllDownloads: () -> Unit,
    onMarkBookReading: (String) -> Unit,
) {
    val c = LocalAppleColors.current
    val lf = state.libFilter
    var showMoreMenu by remember { mutableStateOf(false) }
    var showNewColDialog by remember { mutableStateOf(false) }
    var renameColTarget by remember { mutableStateOf<CollectionItem?>(null) }
    var armedDelBatch by remember { mutableStateOf(false) }
    var armedDelColId by remember { mutableStateOf("") }

    if (!state.isLoggedIn) {
        Box(modifier = Modifier.fillMaxSize().background(c.bg).padding(20.dp), contentAlignment = Alignment.Center) {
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
                Text("登录查看个人书库", color = c.text, fontSize = 20.sp, fontWeight = FontWeight.Bold)
                Text(
                    "每位账号拥有独立的私人云书架、自定义藏书、阅读进度与批注记录。",
                    color = c.muted,
                    fontSize = 13.5.sp,
                    textAlign = TextAlign.Center,
                )
                Row(horizontalArrangement = Arrangement.spacedBy(10.dp), modifier = Modifier.padding(top = 6.dp)) {
                    Button(
                        onClick = onOpenLogin,
                        shape = CircleShape,
                        colors = ButtonDefaults.buttonColors(containerColor = c.pillBg, contentColor = c.pillFg),
                    ) { Text("登录账号", fontWeight = FontWeight.SemiBold) }
                    OutlinedButton(onClick = onGoSearch, shape = CircleShape) {
                        Text("先去搜索逛逛", color = c.text)
                    }
                }
            }
        }
        return
    }

    // Tier 2: 藏书 Flat List
    if (lf.inCollectionsView) {
        Column(modifier = Modifier.fillMaxSize().background(c.bg)) {
            Row(
                modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 10.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.SpaceBetween,
            ) {
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    modifier = Modifier
                        .clip(RoundedCornerShape(8.dp))
                        .clickable {
                            onUpdateFilter({ it.copy(inCollectionsView = false, colEditMode = false) }, false)
                        }
                        .padding(vertical = 4.dp, horizontal = 2.dp),
                ) {
                    Icon(Icons.AutoMirrored.Outlined.KeyboardArrowLeft, contentDescription = null, tint = c.blue, modifier = Modifier.size(22.dp))
                    Text("书库", color = c.blue, fontSize = 16.sp, fontWeight = FontWeight.Medium)
                }
                Text(
                    text = if (lf.colEditMode) "完成" else "编辑",
                    color = c.blue,
                    fontSize = 16.sp,
                    fontWeight = FontWeight.SemiBold,
                    modifier = Modifier
                        .clickable { onUpdateFilter({ it.copy(colEditMode = !it.colEditMode) }, false) }
                        .padding(horizontal = 6.dp, vertical = 4.dp),
                )
            }
            Text(
                text = "藏书",
                color = c.text,
                fontSize = 31.sp,
                fontWeight = FontWeight.ExtraBold,
                modifier = Modifier.padding(horizontal = 16.dp, vertical = 4.dp),
            )

            LazyColumn(
                modifier = Modifier.fillMaxSize(),
                contentPadding = PaddingValues(bottom = 24.dp),
            ) {
                val sysGroups = listOf(
                    Triple("want", "欲读清单", state.counts.want to Icons.Outlined.ArrowCircleRight),
                    Triple("finished", "已读完", state.counts.finished to Icons.Outlined.CheckCircle),
                    Triple("ebooks", "图书", state.counts.ebooks to Icons.AutoMirrored.Outlined.MenuBook),
                    Triple("pdf", "PDF", state.counts.pdf to Icons.Outlined.Description),
                    Triple("downloaded", "已下载", state.downloadedBookIds.size to Icons.Outlined.CloudDownload),
                )
                items(sysGroups) { (key, label, countIcon) ->
                    val (cnt, icon) = countIcon
                    CollectionFlatRow(
                        label = label,
                        count = cnt,
                        icon = icon,
                        iconTint = if (lf.colEditMode) c.dim else c.text,
                        locked = lf.colEditMode,
                        onClick = {
                            onUpdateFilter({
                                it.copy(
                                    inCollectionsView = false,
                                    colEditMode = false,
                                    navOrigin = "collections",
                                    collectionId = "",
                                    downloadedOnly = key == "downloaded",
                                    status = if (key == "want" || key == "finished") key else "",
                                    ext = if (key == "ebooks" || key == "pdf") key else "",
                                    title = label,
                                )
                            }, true)
                        },
                    )
                }
                itemsIndexed(state.collections, key = { _, col -> col.id }) { idx, col ->
                    if (lf.colEditMode) {
                        Column {
                            Row(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .padding(horizontal = 16.dp, vertical = 12.dp),
                                verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.spacedBy(10.dp),
                            ) {
                                Box(
                                    modifier = Modifier
                                        .size(24.dp)
                                        .clip(CircleShape)
                                        .background(c.red)
                                        .clickable {
                                            if (armedDelColId != col.id) {
                                                armedDelColId = col.id
                                            } else {
                                                armedDelColId = ""
                                                onDeleteCollection(col.id)
                                            }
                                        },
                                    contentAlignment = Alignment.Center,
                                ) {
                                    Text(if (armedDelColId == col.id) "删" else "−", color = Color.White, fontSize = 12.sp, fontWeight = FontWeight.Bold)
                                }
                                Icon(Icons.AutoMirrored.Outlined.List, contentDescription = null, tint = c.muted, modifier = Modifier.size(20.dp))
                                Text(col.name, color = c.text, fontSize = 16.sp, modifier = Modifier.weight(1f), maxLines = 1, overflow = TextOverflow.Ellipsis)
                                Text(
                                    "改名",
                                    color = c.blue,
                                    fontSize = 13.sp,
                                    fontWeight = FontWeight.Medium,
                                    modifier = Modifier.clickable { renameColTarget = col }.padding(horizontal = 6.dp, vertical = 4.dp),
                                )
                                IconButton(
                                    onClick = { onMoveCollection(idx, -1) },
                                    enabled = idx > 0,
                                    modifier = Modifier.size(28.dp),
                                ) {
                                    Icon(Icons.Outlined.ArrowUpward, contentDescription = "上移", tint = if (idx > 0) c.text else c.dim, modifier = Modifier.size(16.dp))
                                }
                                IconButton(
                                    onClick = { onMoveCollection(idx, 1) },
                                    enabled = idx < state.collections.lastIndex,
                                    modifier = Modifier.size(28.dp),
                                ) {
                                    Icon(Icons.Outlined.ArrowDownward, contentDescription = "下移", tint = if (idx < state.collections.lastIndex) c.text else c.dim, modifier = Modifier.size(16.dp))
                                }
                            }
                            HorizontalDivider(color = c.line, modifier = Modifier.padding(start = 50.dp))
                        }
                    } else {
                        CollectionFlatRow(
                            label = col.name,
                            count = col.bookCount,
                            icon = Icons.AutoMirrored.Outlined.List,
                            iconTint = c.muted,
                            locked = false,
                            onClick = {
                                onUpdateFilter({
                                    it.copy(
                                        inCollectionsView = false,
                                        navOrigin = "collections",
                                        collectionId = col.id,
                                        status = "",
                                        ext = "",
                                        title = col.name,
                                    )
                                }, true)
                            },
                        )
                    }
                }
                if (lf.colEditMode || state.collections.isEmpty()) {
                    item {
                        Row(
                            modifier = Modifier
                                .fillMaxWidth()
                                .clickable { showNewColDialog = true }
                                .padding(horizontal = 16.dp, vertical = 14.dp),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(14.dp),
                        ) {
                            Icon(Icons.Outlined.Add, contentDescription = null, tint = c.blue, modifier = Modifier.size(22.dp))
                            Text("新建藏书…", color = c.blue, fontSize = 16.sp, fontWeight = FontWeight.Medium)
                        }
                    }
                }
            }
        }
    } else {
        // Tier 1 (书库 Root) & Tier 3 (藏书详情)
        val isFiltered = lf.downloadedOnly || lf.status.isNotBlank() || lf.ext.isNotBlank() || lf.collectionId.isNotBlank()
        val activeCol = state.collections.firstOrNull { it.id == lf.collectionId }

        Column(modifier = Modifier.fillMaxSize().background(c.bg)) {
            // Header
            Row(
                modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 12.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.SpaceBetween,
            ) {
                Column(modifier = Modifier.weight(1f)) {
                    if (isFiltered) {
                        Row(
                            verticalAlignment = Alignment.CenterVertically,
                            modifier = Modifier.clickable {
                                val backToCols = lf.navOrigin == "collections"
                                onUpdateFilter({
                                    it.copy(
                                        status = "",
                                        ext = "",
                                        collectionId = "",
                                        downloadedOnly = false,
                                        title = "书库",
                                        navOrigin = "root",
                                        inCollectionsView = backToCols,
                                        selectMode = false,
                                        selectedBookIds = emptySet(),
                                    )
                                }, !backToCols)
                            },
                        ) {
                            Icon(Icons.AutoMirrored.Outlined.KeyboardArrowLeft, contentDescription = null, tint = c.blue, modifier = Modifier.size(21.dp))
                            Text(if (lf.navOrigin == "collections") "藏书" else "书库", color = c.blue, fontSize = 15.5.sp, fontWeight = FontWeight.Medium)
                        }
                    }
                    Text(
                        text = if (isFiltered) lf.title else "书库",
                        color = c.text,
                        fontSize = 31.sp,
                        fontWeight = FontWeight.ExtraBold,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                }

                if (lf.selectMode) {
                    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                        Text("已选 ${lf.selectedBookIds.size} 本", color = c.muted, fontSize = 13.sp)
                        Text(
                            text = if (state.libraryBooks.isNotEmpty() && lf.selectedBookIds.size == state.libraryBooks.size) "取消全选" else "全选",
                            color = c.blue,
                            fontSize = 15.sp,
                            fontWeight = FontWeight.Medium,
                            modifier = Modifier.clickable(onClick = onSelectAllOrClear).padding(4.dp),
                        )
                        Text(
                            text = "完成",
                            color = c.blue,
                            fontSize = 15.sp,
                            fontWeight = FontWeight.Bold,
                            modifier = Modifier.clickable {
                                onUpdateFilter({ it.copy(selectMode = false, selectedBookIds = emptySet()) }, false)
                            }.padding(4.dp),
                        )
                    }
                } else {
                    Box {
                        Box(
                            modifier = Modifier
                                .size(34.dp)
                                .clip(CircleShape)
                                .background(c.surface)
                                .border(1.dp, c.line, CircleShape)
                                .clickable { showMoreMenu = true },
                            contentAlignment = Alignment.Center,
                        ) {
                            Icon(Icons.Outlined.MoreHoriz, contentDescription = "视图与排序", tint = c.text, modifier = Modifier.size(18.dp))
                        }
                        DropdownMenu(
                            expanded = showMoreMenu,
                            onDismissRequest = { showMoreMenu = false },
                            containerColor = c.surface,
                        ) {
                            DropdownMenuItem(
                                text = { Text("选择", color = if (state.libraryBooks.isNotEmpty()) c.text else c.dim) },
                                enabled = state.libraryBooks.isNotEmpty(),
                                trailingIcon = { Icon(Icons.Outlined.CheckCircle, null, tint = c.muted) },
                                onClick = {
                                    showMoreMenu = false
                                    onUpdateFilter({ it.copy(selectMode = true, selectedBookIds = emptySet()) }, false)
                                },
                            )
                            if (lf.status != "finished") {
                                HorizontalDivider(color = c.line)
                                listOf("grid" to "网格", "list" to "列表").forEach { (mode, label) ->
                                    DropdownMenuItem(
                                        text = { Text((if (lf.viewMode == mode) "✓ " else "   ") + label, color = c.text) },
                                        trailingIcon = {
                                            Icon(if (mode == "grid") Icons.Outlined.GridView else Icons.AutoMirrored.Outlined.List, null, tint = c.muted)
                                        },
                                        onClick = {
                                            showMoreMenu = false
                                            onUpdateFilter({ it.copy(viewMode = mode) }, false)
                                        },
                                    )
                                }
                                HorizontalDivider(color = c.line)
                                listOf("recent" to "最近阅读", "title" to "书名", "author" to "作者", "manual" to "手动").forEach { (key, label) ->
                                    DropdownMenuItem(
                                        text = { Text((if (lf.sort == key) "✓ " else "   ") + label, color = c.text) },
                                        onClick = {
                                            showMoreMenu = false
                                            onUpdateFilter({ it.copy(sort = key) }, true)
                                        },
                                    )
                                }
                            }
                            HorizontalDivider(color = c.line)
                            if (activeCol != null) {
                                DropdownMenuItem(
                                    text = { Text("重命名藏书...", color = c.text) },
                                    trailingIcon = { Icon(Icons.Outlined.Edit, null, tint = c.muted) },
                                    onClick = { showMoreMenu = false; renameColTarget = activeCol },
                                )
                                DropdownMenuItem(
                                    text = { Text("删除藏书", color = c.red) },
                                    trailingIcon = { Icon(Icons.Outlined.DeleteOutline, null, tint = c.red) },
                                    onClick = { showMoreMenu = false; onDeleteCollection(activeCol.id) },
                                )
                            } else {
                                DropdownMenuItem(
                                    text = { Text("上传本地图书...", color = c.text) },
                                    trailingIcon = { Icon(Icons.Outlined.UploadFile, null, tint = c.muted) },
                                    onClick = { showMoreMenu = false; onUploadClick() },
                                )
                                DropdownMenuItem(
                                    text = { Text("新建藏书...", color = c.text) },
                                    trailingIcon = { Icon(Icons.Outlined.Add, null, tint = c.muted) },
                                    onClick = { showMoreMenu = false; showNewColDialog = true },
                                )
                            }
                            if (state.downloadedBookIds.isNotEmpty()) {
                                HorizontalDivider(color = c.line)
                                DropdownMenuItem(
                                    text = { Text("移除下载项...", color = c.red) },
                                    trailingIcon = { Icon(Icons.Outlined.CloudOff, null, tint = c.red) },
                                    onClick = { showMoreMenu = false; onRemoveAllDownloads() },
                                )
                            }
                        }
                    }
                }
            }

            // Signature Apple Books `≡ 藏书 >` Row
            if (!isFiltered) {
                Column(modifier = Modifier.padding(horizontal = 16.dp)) {
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .clip(RoundedCornerShape(12.dp))
                            .background(c.surface)
                            .clickable {
                                onUpdateFilter({ it.copy(inCollectionsView = true, colEditMode = false, selectMode = false) }, false)
                            }
                            .padding(horizontal = 14.dp, vertical = 13.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.SpaceBetween,
                    ) {
                        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                            Icon(Icons.AutoMirrored.Outlined.List, contentDescription = null, tint = c.text, modifier = Modifier.size(20.dp))
                            Text("藏书", color = c.text, fontSize = 16.sp, fontWeight = FontWeight.Medium)
                        }
                        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                            Text("${state.counts.all}", color = c.muted, fontSize = 15.sp)
                            Icon(Icons.AutoMirrored.Outlined.KeyboardArrowRight, contentDescription = null, tint = c.dim, modifier = Modifier.size(20.dp))
                        }
                    }
                    Spacer(Modifier.height(10.dp))
                    OutlinedTextField(
                        value = lf.query,
                        onValueChange = { q -> onUpdateFilter({ it.copy(query = q) }, true) },
                        placeholder = { Text("在当前书库中筛选…", fontSize = 14.sp, color = c.dim) },
                        leadingIcon = { Icon(Icons.Outlined.Search, contentDescription = null, tint = c.muted, modifier = Modifier.size(18.dp)) },
                        singleLine = true,
                        shape = RoundedCornerShape(12.dp),
                        modifier = Modifier.fillMaxWidth(),
                    )
                    Spacer(Modifier.height(12.dp))
                }
            }

            // Books Content Area
            Box(modifier = Modifier.weight(1f).fillMaxWidth()) {
                when {
                    state.libraryBooks.isEmpty() -> {
                        val emptySub = when {
                            lf.downloadedOnly -> "点击任意图书右下角的云朵图标，即可下载到本地离线阅读，阅读进度仍会自动跨端同步。"
                            lf.status == "want" -> "若要添加到此藏书，请点击任意图书卡片下的「…」并选择“添加到欲读清单”。"
                            lf.status == "finished" -> "读完的图书会自动记录在这里；也可点击图书「…」选择“标记为已读完”。"
                            isFiltered || lf.query.isNotBlank() -> "该藏书或筛选下暂无符合条件的图书。"
                            else -> "去「搜索」一键获取图书，或点右上角「… → 上传本地图书」。"
                        }
                        Box(modifier = Modifier.fillMaxSize().padding(28.dp), contentAlignment = Alignment.Center) {
                            Column(horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(8.dp)) {
                                Text("无图书", color = c.text, fontSize = 20.sp, fontWeight = FontWeight.Bold)
                                Text(emptySub, color = c.muted, fontSize = 13.5.sp, textAlign = TextAlign.Center)
                            }
                        }
                    }
                    lf.status == "finished" && lf.viewMode != "list" -> {
                        LazyColumn(
                            contentPadding = PaddingValues(horizontal = 16.dp, vertical = 10.dp),
                            verticalArrangement = Arrangement.spacedBy(18.dp),
                        ) {
                            items(state.libraryBooks, key = { it.id }) { book ->
                                FinishedTimelineRow(
                                    book = book,
                                    imageLoader = imageLoader,
                                    coverUrl = resolveUrl(book.coverUrl),
                                    selectMode = lf.selectMode,
                                    selected = lf.selectedBookIds.contains(book.id),
                                    isDownloaded = state.downloadedBookIds.contains(book.id),
                                    downloadProgress = state.downloadingProgress[book.id],
                                    onOpen = { if (lf.selectMode) onToggleSelectBook(book.id) else onOpenBook(book.id) },
                                    onRestoreReading = { onMarkBookReading(book.id) },
                                    onDownload = { onDownloadBook(book) },
                                    onMenu = { onOpenBookMenu(book) },
                                )
                            }
                        }
                    }
                    lf.viewMode == "list" -> {
                        LazyColumn(
                            contentPadding = PaddingValues(horizontal = 16.dp, vertical = 6.dp),
                            verticalArrangement = Arrangement.spacedBy(10.dp),
                        ) {
                            items(state.libraryBooks, key = { it.id }) { book ->
                                val isSel = lf.selectedBookIds.contains(book.id)
                                Row(
                                    modifier = Modifier
                                        .fillMaxWidth()
                                        .clip(RoundedCornerShape(14.dp))
                                        .background(if (isSel) c.blueSoft else c.surface)
                                        .border(1.dp, if (isSel) c.blue else c.line, RoundedCornerShape(14.dp))
                                        .clickable { if (lf.selectMode) onToggleSelectBook(book.id) else onOpenBook(book.id) }
                                        .padding(10.dp),
                                    verticalAlignment = Alignment.CenterVertically,
                                    horizontalArrangement = Arrangement.spacedBy(12.dp),
                                ) {
                                    BookCoverArt(
                                        title = book.title,
                                        author = book.author,
                                        ext = book.ext,
                                        coverUrl = resolveUrl(book.coverUrl),
                                        bookId = book.id,
                                        imageLoader = imageLoader,
                                        mini = true,
                                        modifier = Modifier.width(50.dp).aspectRatio(2f / 3f),
                                    )
                                    Column(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                                        Text(book.title, color = c.text, fontSize = 15.sp, fontWeight = FontWeight.SemiBold, maxLines = 1, overflow = TextOverflow.Ellipsis)
                                        Text("${book.author.ifBlank { "未知作者" }} · ${book.ext.uppercase()}", color = c.muted, fontSize = 12.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
                                        BookProgressBadge(book)
                                    }
                                    if (!lf.selectMode) {
                                        Row(
                                            verticalAlignment = Alignment.CenterVertically,
                                            horizontalArrangement = Arrangement.spacedBy(8.dp),
                                        ) {
                                            BookCloudActionButton(
                                                isDownloaded = state.downloadedBookIds.contains(book.id),
                                                downloadProgress = state.downloadingProgress[book.id],
                                                onDownload = { onDownloadBook(book) },
                                            )
                                            IconButton(onClick = { onOpenBookMenu(book) }) {
                                                Icon(Icons.Outlined.MoreHoriz, contentDescription = "更多", tint = c.muted)
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                    else -> {
                        LazyVerticalGrid(
                            columns = GridCells.Fixed(2),
                            contentPadding = PaddingValues(horizontal = 16.dp, vertical = 8.dp),
                            horizontalArrangement = Arrangement.spacedBy(16.dp),
                            verticalArrangement = Arrangement.spacedBy(20.dp),
                        ) {
                            items(state.libraryBooks, key = { it.id }) { book ->
                                val isSel = lf.selectedBookIds.contains(book.id)
                                Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                                    Box(
                                        modifier = Modifier
                                            .fillMaxWidth()
                                            .aspectRatio(2f / 3f)
                                            .border(if (isSel) 2.5.dp else 0.dp, if (isSel) c.blue else Color.Transparent, RoundedCornerShape(8.dp))
                                            .clickable {
                                                if (lf.selectMode) onToggleSelectBook(book.id) else onOpenBook(book.id)
                                            },
                                    ) {
                                        BookCoverArt(
                                            title = book.title,
                                            author = book.author,
                                            ext = book.ext,
                                            coverUrl = resolveUrl(book.coverUrl),
                                            bookId = book.id,
                                            imageLoader = imageLoader,
                                            modifier = Modifier.fillMaxSize(),
                                        )
                                        if (lf.selectMode) {
                                            Box(
                                                modifier = Modifier
                                                    .align(Alignment.TopEnd)
                                                    .padding(8.dp)
                                                    .size(24.dp)
                                                    .clip(CircleShape)
                                                    .background(if (isSel) c.blue else Color.Black.copy(alpha = 0.55f))
                                                    .border(1.5.dp, Color.White, CircleShape),
                                                contentAlignment = Alignment.Center,
                                            ) {
                                                if (isSel) Text("✓", color = Color.White, fontSize = 13.sp, fontWeight = FontWeight.Bold)
                                            }
                                        }
                                    }
                                    Row(
                                        modifier = Modifier.fillMaxWidth(),
                                        horizontalArrangement = Arrangement.SpaceBetween,
                                        verticalAlignment = Alignment.CenterVertically,
                                    ) {
                                        BookProgressBadge(book)
                                        if (!lf.selectMode) {
                                            Row(
                                                verticalAlignment = Alignment.CenterVertically,
                                                horizontalArrangement = Arrangement.spacedBy(10.dp),
                                            ) {
                                                BookCloudActionButton(
                                                    isDownloaded = state.downloadedBookIds.contains(book.id),
                                                    downloadProgress = state.downloadingProgress[book.id],
                                                    onDownload = { onDownloadBook(book) },
                                                )
                                                Icon(
                                                    imageVector = Icons.Outlined.MoreHoriz,
                                                    contentDescription = "更多操作",
                                                    tint = c.muted,
                                                    modifier = Modifier.size(20.dp).clickable { onOpenBookMenu(book) },
                                                )
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }

            // Multi-select bottom action dock
            if (lf.selectMode) {
                val hasSel = lf.selectedBookIds.isNotEmpty()
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .background(c.surface)
                        .border(1.dp, c.line)
                        .padding(horizontal = 16.dp, vertical = 10.dp),
                    horizontalArrangement = Arrangement.SpaceEvenly,
                ) {
                    TextButton(enabled = hasSel, onClick = onOpenBatchCollections) {
                        Text("添加到藏书", color = if (hasSel) c.blue else c.dim, fontWeight = FontWeight.SemiBold)
                    }
                    TextButton(enabled = hasSel, onClick = { onBatchAction("mark_finished", "") }) {
                        Text("标记已读完", color = if (hasSel) c.blue else c.dim, fontWeight = FontWeight.SemiBold)
                    }
                    TextButton(
                        enabled = hasSel,
                        onClick = {
                            if (!armedDelBatch) armedDelBatch = true
                            else {
                                armedDelBatch = false
                                onBatchAction("delete", "")
                            }
                        },
                    ) {
                        Text(
                            if (armedDelBatch) "确认移除" else "移除",
                            color = if (hasSel) c.red else c.dim,
                            fontWeight = FontWeight.SemiBold,
                        )
                    }
                }
            }
        }
    }

    if (showNewColDialog) {
        TextInputDialog(
            title = "新建藏书书单",
            initialValue = "",
            placeholder = "例如：必读经典、技术参考",
            confirmText = "创建",
            onConfirm = { name -> showNewColDialog = false; onCreateCollection(name) },
            onDismiss = { showNewColDialog = false },
        )
    }

    renameColTarget?.let { col ->
        TextInputDialog(
            title = "重命名藏书",
            initialValue = col.name,
            placeholder = "输入新名称",
            confirmText = "保存",
            onConfirm = { next -> renameColTarget = null; onRenameCollection(col.id, next) },
            onDismiss = { renameColTarget = null },
        )
    }
}

@Composable
private fun CollectionFlatRow(
    label: String,
    count: Int,
    icon: ImageVector,
    iconTint: Color,
    locked: Boolean,
    onClick: () -> Unit,
) {
    val c = LocalAppleColors.current
    Column {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .clickable(enabled = !locked, onClick = onClick)
                .padding(horizontal = 16.dp, vertical = 14.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.SpaceBetween,
        ) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(14.dp)) {
                Icon(icon, contentDescription = null, tint = iconTint, modifier = Modifier.size(22.dp))
                Text(label, color = if (locked) c.muted else c.text, fontSize = 16.sp, fontWeight = FontWeight.Medium)
            }
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                if (count > 0) Text("$count", color = c.muted, fontSize = 15.sp)
                Icon(Icons.AutoMirrored.Outlined.KeyboardArrowRight, contentDescription = null, tint = c.dim, modifier = Modifier.size(20.dp))
            }
        }
        HorizontalDivider(color = c.line, modifier = Modifier.padding(start = 52.dp))
    }
}

@Composable
private fun FinishedTimelineRow(
    book: BookItem,
    imageLoader: ImageLoader,
    coverUrl: String,
    selectMode: Boolean,
    selected: Boolean,
    isDownloaded: Boolean,
    downloadProgress: Float?,
    onOpen: () -> Unit,
    onRestoreReading: () -> Unit,
    onDownload: () -> Unit,
    onMenu: () -> Unit,
) {
    val c = LocalAppleColors.current
    val dateLabel = remember(book.finishedAt, book.lastReadAt, book.addedAt) {
        val ts = listOf(book.finishedAt, book.lastReadAt, book.addedAt).firstOrNull { it > 0 } ?: 0.0
        if (ts <= 0) "最近" else {
            val ld = Instant.ofEpochSecond(ts.toLong()).atZone(ZoneId.systemDefault()).toLocalDate()
            val curY = LocalDate.now().year
            if (ld.year == curY) "${ld.monthValue}月${ld.dayOfMonth}日" else "${ld.year}年\n${ld.monthValue}月${ld.dayOfMonth}日"
        }
    }

    Row(modifier = Modifier.fillMaxWidth(), verticalAlignment = Alignment.Top) {
        Column(
            modifier = Modifier.width(66.dp).padding(top = 6.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            Text(dateLabel, color = c.muted, fontSize = 11.5.sp, textAlign = TextAlign.Center, lineHeight = 15.sp)
            Spacer(Modifier.height(6.dp))
            Box(modifier = Modifier.size(9.dp).clip(CircleShape).border(1.8.dp, c.dim, CircleShape))
        }

        Row(
            modifier = Modifier
                .weight(1f)
                .clip(RoundedCornerShape(14.dp))
                .background(if (selected) c.blueSoft else Color.Transparent)
                .clickable(onClick = onOpen)
                .padding(6.dp),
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
                modifier = Modifier.width(78.dp).aspectRatio(2f / 3f),
            )
            Column(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Text(book.title, color = c.text, fontSize = 16.sp, fontWeight = FontWeight.Bold, maxLines = 2, overflow = TextOverflow.Ellipsis)
                Text(book.author.ifBlank { "未知作者" }, color = c.muted, fontSize = 13.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    Box(
                        modifier = Modifier
                            .clip(CircleShape)
                            .background(Color.White)
                            .clickable(enabled = !selectMode, onClick = onRestoreReading)
                            .padding(horizontal = 14.dp, vertical = 5.dp),
                    ) {
                        Text("已读完", color = Color(0xFF111114), fontSize = 12.sp, fontWeight = FontWeight.Bold)
                    }
                    if (!selectMode) {
                        BookCloudActionButton(
                            isDownloaded = isDownloaded,
                            downloadProgress = downloadProgress,
                            onDownload = onDownload,
                        )
                        Icon(
                            Icons.Outlined.MoreHoriz,
                            contentDescription = "更多",
                            tint = c.muted,
                            modifier = Modifier.size(20.dp).clickable(onClick = onMenu),
                        )
                    }
                }
            }
        }
    }
}
