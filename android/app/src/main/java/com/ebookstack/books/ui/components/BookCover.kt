package com.ebookstack.books.ui.components

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.PlaylistAdd
import androidx.compose.material.icons.outlined.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.Dialog
import coil.ImageLoader
import coil.compose.SubcomposeAsyncImage
import coil.request.ImageRequest
import com.ebookstack.books.data.BookItem
import com.ebookstack.books.data.CollectionItem
import com.ebookstack.books.ui.theme.LocalAppleColors
import kotlin.math.abs

private val BOOK_PALETTES = listOf(
    listOf(Color(0xFF1F2B44), Color(0xFF0E1422)),
    listOf(Color(0xFF281D3A), Color(0xFF140D1E)),
    listOf(Color(0xFF1A332D), Color(0xFF0D1A17)),
    listOf(Color(0xFF332026), Color(0xFF1A0F13)),
    listOf(Color(0xFF1E2D3D), Color(0xFF0F1722)),
    listOf(Color(0xFF25272E), Color(0xFF131519)),
)

@Composable
fun BookCoverArt(
    title: String,
    author: String,
    ext: String,
    coverUrl: String,
    bookId: String,
    imageLoader: ImageLoader,
    modifier: Modifier = Modifier,
    cornerRadius: Dp = 8.dp,
    mini: Boolean = false,
) {
    val c = LocalAppleColors.current
    val upperExt = ext.trim().uppercase().ifBlank { "BOOK" }
    val isPdf = upperExt == "PDF"
    val pal = remember(bookId, title) {
        val h = abs((bookId.ifBlank { title }).hashCode()) % BOOK_PALETTES.size
        BOOK_PALETTES[h]
    }

    val shape = RoundedCornerShape(cornerRadius)
    Box(
        modifier = modifier
            .shadow(elevation = if (c.isDark) 8.dp else 4.dp, shape = shape, clip = false)
            .clip(shape)
            .background(if (isPdf) Color(0xFFF3F4F6) else Color(0xFF1E222B))
            .border(0.6.dp, c.lineStrong, shape),
    ) {
        val fallbackContent: @Composable () -> Unit = {
            if (isPdf) {
                Box(
                    modifier = Modifier
                        .fillMaxSize()
                        .background(Brush.verticalGradient(listOf(Color(0xFFFFFFFF), Color(0xFFEBECEF))))
                        .padding(if (mini) 8.dp else 12.dp),
                ) {
                    Column(
                        modifier = Modifier.fillMaxSize(),
                        verticalArrangement = Arrangement.SpaceBetween,
                    ) {
                        Box(
                            modifier = Modifier
                                .clip(RoundedCornerShape(4.dp))
                                .background(Color(0xFFE5E7EB))
                                .padding(horizontal = 5.dp, vertical = 2.dp),
                        ) {
                            Text(
                                text = "PDF",
                                color = Color(0xFF4B5563),
                                fontSize = if (mini) 8.sp else 9.sp,
                                fontWeight = FontWeight.Bold,
                            )
                        }
                        Text(
                            text = title.ifBlank { "PDF 文档" },
                            color = Color(0xFF111827),
                            fontSize = if (mini) 11.sp else 13.sp,
                            fontWeight = FontWeight.SemiBold,
                            maxLines = if (mini) 3 else 4,
                            overflow = TextOverflow.Ellipsis,
                            lineHeight = if (mini) 14.sp else 17.sp,
                        )
                        Text(
                            text = author.ifBlank { "云书房" },
                            color = Color(0xFF6B7280),
                            fontSize = if (mini) 9.sp else 10.sp,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                        )
                    }
                }
            } else {
                Box(
                    modifier = Modifier
                        .fillMaxSize()
                        .background(Brush.verticalGradient(pal))
                        .padding(if (mini) 8.dp else 12.dp),
                ) {
                    Column(
                        modifier = Modifier.fillMaxSize(),
                        verticalArrangement = Arrangement.SpaceBetween,
                    ) {
                        Text(
                            text = upperExt,
                            color = Color.White.copy(alpha = 0.65f),
                            fontSize = if (mini) 8.sp else 9.sp,
                            fontWeight = FontWeight.SemiBold,
                        )
                        Text(
                            text = title.ifBlank { "未命名图书" },
                            color = Color.White,
                            fontSize = if (mini) 11.sp else 14.sp,
                            fontWeight = FontWeight.Bold,
                            maxLines = if (mini) 3 else 4,
                            overflow = TextOverflow.Ellipsis,
                            lineHeight = if (mini) 14.sp else 18.sp,
                        )
                        Text(
                            text = author.ifBlank { "云书房" },
                            color = Color.White.copy(alpha = 0.72f),
                            fontSize = if (mini) 9.sp else 10.sp,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                        )
                    }
                }
            }
        }

        if (coverUrl.isNotBlank()) {
            val ctx = LocalContext.current
            SubcomposeAsyncImage(
                model = remember(coverUrl) {
                    ImageRequest.Builder(ctx).data(coverUrl).crossfade(true).build()
                },
                imageLoader = imageLoader,
                contentDescription = title,
                contentScale = ContentScale.Crop,
                modifier = Modifier.fillMaxSize(),
                loading = { fallbackContent() },
                error = { fallbackContent() },
            )
        } else {
            fallbackContent()
        }
    }
}

@Composable
fun GoalRingPill(
    minutes: Int,
    targetMins: Int,
    ratio: Float,
    onClick: () -> Unit,
) {
    val c = LocalAppleColors.current
    Row(
        modifier = Modifier
            .clip(CircleShape)
            .background(c.surface)
            .border(1.dp, c.line, CircleShape)
            .clickable(onClick = onClick)
            .padding(start = 6.dp, end = 10.dp, top = 4.dp, bottom = 4.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        Box(modifier = Modifier.size(22.dp), contentAlignment = Alignment.Center) {
            Canvas(modifier = Modifier.fillMaxSize()) {
                val stroke = 2.6.dp.toPx()
                val arcSize = Size(size.width - stroke, size.height - stroke)
                val tl = Offset(stroke / 2f, stroke / 2f)
                drawArc(
                    color = c.lineStrong,
                    startAngle = -90f,
                    sweepAngle = 360f,
                    useCenter = false,
                    topLeft = tl,
                    size = arcSize,
                    style = Stroke(width = stroke),
                )
                if (ratio > 0f) {
                    drawArc(
                        color = c.blue,
                        startAngle = -90f,
                        sweepAngle = 360f * ratio.coerceIn(0.03f, 1f),
                        useCenter = false,
                        topLeft = tl,
                        size = arcSize,
                        style = Stroke(width = stroke, cap = StrokeCap.Round),
                    )
                }
            }
        }
        Text(
            text = "$minutes/${targetMins}分",
            color = c.text,
            fontSize = 12.sp,
            fontWeight = FontWeight.SemiBold,
        )
    }
}

@Composable
fun AccountAvatarButton(
    username: String?,
    isSignedIn: Boolean,
    onClick: () -> Unit,
) {
    val c = LocalAppleColors.current
    Box(
        modifier = Modifier
            .size(34.dp)
            .clip(CircleShape)
            .background(if (isSignedIn) c.blueSoft else c.surface)
            .border(1.dp, if (isSignedIn) c.blue.copy(alpha = 0.45f) else c.line, CircleShape)
            .clickable(onClick = onClick),
        contentAlignment = Alignment.Center,
    ) {
        if (isSignedIn && !username.isNullOrBlank()) {
            Text(
                text = username.take(1).uppercase(),
                color = c.blue,
                fontSize = 14.sp,
                fontWeight = FontWeight.Bold,
            )
        } else {
            Icon(
                imageVector = Icons.Outlined.Person,
                contentDescription = "账户",
                tint = c.text,
                modifier = Modifier.size(18.dp),
            )
        }
    }
}

@Composable
fun BookCloudActionButton(
    isDownloaded: Boolean,
    downloadProgress: Float?,
    onDownload: () -> Unit,
) {
    val c = LocalAppleColors.current
    when {
        downloadProgress != null -> {
            CircularProgressIndicator(
                progress = { downloadProgress.coerceIn(0.06f, 1f) },
                color = c.blue,
                trackColor = c.lineStrong,
                strokeWidth = 2.dp,
                modifier = Modifier.size(18.dp),
            )
        }
        !isDownloaded -> {
            Icon(
                imageVector = Icons.Outlined.Cloud,
                contentDescription = "下载离线副本",
                tint = c.muted,
                modifier = Modifier
                    .size(19.dp)
                    .clickable(onClick = onDownload),
            )
        }
    }
}

@Composable
fun BookProgressBadge(book: BookItem) {
    val c = LocalAppleColors.current
    val pct = (book.progress?.percent ?: 0.0).toInt().coerceIn(0, 100)
    val isNew = book.status == "unread" && pct == 0
    when {
        book.status == "finished" -> {
            Box(
                modifier = Modifier
                    .clip(CircleShape)
                    .background(c.greenSoft)
                    .padding(horizontal = 7.dp, vertical = 2.dp),
            ) {
                Text("已读完", color = c.green, fontSize = 10.sp, fontWeight = FontWeight.SemiBold)
            }
        }
        isNew -> {
            Box(
                modifier = Modifier
                    .clip(CircleShape)
                    .background(c.blue)
                    .padding(horizontal = 7.dp, vertical = 2.dp),
            ) {
                Text("新增", color = Color.White, fontSize = 10.sp, fontWeight = FontWeight.Bold)
            }
        }
        else -> {
            Text("$pct%", color = c.muted, fontSize = 11.5.sp, fontWeight = FontWeight.Medium)
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun BookContextMenuSheet(
    book: BookItem,
    inContinue: Boolean,
    isDownloaded: Boolean,
    isDownloading: Boolean,
    onDismiss: () -> Unit,
    onDownloadOffline: () -> Unit,
    onRemoveOfflineDownload: () -> Unit,
    onToggleWant: () -> Unit,
    onAddToCollection: () -> Unit,
    onToggleFinished: () -> Unit,
    onRename: () -> Unit,
    onHideFromContinue: () -> Unit,
    onDelete: () -> Unit,
) {
    val c = LocalAppleColors.current
    var armedDelete by remember { mutableStateOf(false) }

    ModalBottomSheet(
        onDismissRequest = onDismiss,
        containerColor = c.surface,
        contentColor = c.text,
        shape = RoundedCornerShape(topStart = 20.dp, topEnd = 20.dp),
    ) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 16.dp)
                .padding(bottom = 26.dp),
        ) {
            Text(
                text = book.title,
                color = c.text,
                fontSize = 15.sp,
                fontWeight = FontWeight.Bold,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
                modifier = Modifier.padding(horizontal = 8.dp, vertical = 6.dp),
            )
            HorizontalDivider(color = c.line, modifier = Modifier.padding(vertical = 6.dp))

            when {
                isDownloading -> {
                    SheetActionRow(
                        label = "正在下载离线副本…",
                        icon = Icons.Outlined.CloudDownload,
                        tint = c.blue,
                        onClick = { onDismiss() },
                    )
                }
                isDownloaded -> {
                    SheetActionRow(
                        label = "移除下载项",
                        icon = Icons.Outlined.CloudOff,
                        onClick = { onDismiss(); onRemoveOfflineDownload() },
                    )
                }
                else -> {
                    SheetActionRow(
                        label = "下载离线副本",
                        icon = Icons.Outlined.CloudDownload,
                        tint = c.blue,
                        onClick = { onDismiss(); onDownloadOffline() },
                    )
                }
            }
            SheetActionRow(
                label = if (book.wantToRead) "移出欲读清单" else "添加到欲读清单",
                icon = if (book.wantToRead) Icons.Outlined.RemoveCircleOutline else Icons.Outlined.AddCircleOutline,
                onClick = { onDismiss(); onToggleWant() },
            )
            SheetActionRow(
                label = "添加到藏书",
                icon = Icons.AutoMirrored.Outlined.PlaylistAdd,
                onClick = { onDismiss(); onAddToCollection() },
            )
            SheetActionRow(
                label = if (book.status == "finished") "标记为在读" else "标记为已读完",
                icon = Icons.Outlined.CheckCircle,
                onClick = { onDismiss(); onToggleFinished() },
            )
            SheetActionRow(
                label = "重新命名...",
                icon = Icons.Outlined.Edit,
                onClick = { onDismiss(); onRename() },
            )
            if (inContinue) {
                SheetActionRow(
                    label = "从“继续阅读”移除",
                    icon = Icons.Outlined.VisibilityOff,
                    onClick = { onDismiss(); onHideFromContinue() },
                )
            }
            HorizontalDivider(color = c.line, modifier = Modifier.padding(vertical = 4.dp))
            SheetActionRow(
                label = if (armedDelete) "再次点击确认从云书库移除" else "移除...",
                icon = Icons.Outlined.DeleteOutline,
                tint = c.red,
                onClick = {
                    if (!armedDelete) {
                        armedDelete = true
                    } else {
                        onDismiss()
                        onDelete()
                    }
                },
            )
        }
    }
}

@Composable
fun SheetActionRow(
    label: String,
    icon: androidx.compose.ui.graphics.vector.ImageVector,
    tint: Color? = null,
    onClick: () -> Unit,
) {
    val c = LocalAppleColors.current
    val fg = tint ?: c.text
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(12.dp))
            .clickable(onClick = onClick)
            .padding(horizontal = 12.dp, vertical = 13.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.SpaceBetween,
    ) {
        Text(label, color = fg, fontSize = 15.5.sp, fontWeight = FontWeight.Medium)
        Icon(icon, contentDescription = null, tint = fg, modifier = Modifier.size(20.dp))
    }
}

@Composable
fun PickCollectionDialog(
    title: String,
    collections: List<CollectionItem>,
    selectedColIds: List<String>,
    isBatch: Boolean,
    onToggleCollection: (CollectionItem, Boolean) -> Unit,
    onCreateAndAdd: (String) -> Unit,
    onDismiss: () -> Unit,
) {
    val c = LocalAppleColors.current
    var newName by remember { mutableStateOf("") }

    Dialog(onDismissRequest = onDismiss) {
        Surface(
            color = c.surface,
            contentColor = c.text,
            shape = RoundedCornerShape(18.dp),
            modifier = Modifier.fillMaxWidth(),
        ) {
            Column(modifier = Modifier.padding(18.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text("添加到藏书", fontSize = 17.sp, fontWeight = FontWeight.Bold)
                    Text(
                        "完成",
                        color = c.blue,
                        fontSize = 15.sp,
                        fontWeight = FontWeight.SemiBold,
                        modifier = Modifier.clickable(onClick = onDismiss).padding(4.dp),
                    )
                }
                Text(title, color = c.muted, fontSize = 13.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)

                Column(
                    modifier = Modifier
                        .fillMaxWidth()
                        .heightIn(max = 240.dp)
                        .verticalScroll(rememberScrollState())
                        .clip(RoundedCornerShape(12.dp))
                        .background(c.surface2)
                        .border(1.dp, c.line, RoundedCornerShape(12.dp)),
                ) {
                    if (collections.isEmpty()) {
                        Text(
                            "还没有自定义书单，在下方输入名称创建并加入。",
                            color = c.muted,
                            fontSize = 13.sp,
                            modifier = Modifier.padding(16.dp),
                        )
                    } else {
                        collections.forEachIndexed { idx, col ->
                            val isOn = !isBatch && selectedColIds.contains(col.id)
                            Row(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .clickable { onToggleCollection(col, isOn) }
                                    .padding(horizontal = 14.dp, vertical = 12.dp),
                                verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.SpaceBetween,
                            ) {
                                Text(col.name, color = c.text, fontSize = 15.sp, modifier = Modifier.weight(1f))
                                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                    Text("${col.bookCount}", color = c.muted, fontSize = 13.sp)
                                    Box(
                                        modifier = Modifier
                                            .size(22.dp)
                                            .clip(CircleShape)
                                            .background(if (isOn) c.blue else Color.Transparent)
                                            .border(1.5.dp, if (isOn) c.blue else c.dim, CircleShape),
                                        contentAlignment = Alignment.Center,
                                    ) {
                                        if (isOn) Text("✓", color = Color.White, fontSize = 12.sp, fontWeight = FontWeight.Bold)
                                    }
                                }
                            }
                            if (idx < collections.lastIndex) HorizontalDivider(color = c.line)
                        }
                    }
                }

                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedTextField(
                        value = newName,
                        onValueChange = { if (it.length <= 40) newName = it },
                        placeholder = { Text("新建书单并加入…", fontSize = 13.sp) },
                        singleLine = true,
                        modifier = Modifier.weight(1f),
                    )
                    Button(
                        onClick = {
                            val clean = newName.trim()
                            if (clean.isNotEmpty()) {
                                onCreateAndAdd(clean)
                                newName = ""
                            }
                        },
                        shape = CircleShape,
                        colors = ButtonDefaults.buttonColors(containerColor = c.pillBg, contentColor = c.pillFg),
                    ) {
                        Text("新建", fontSize = 13.sp, fontWeight = FontWeight.SemiBold)
                    }
                }
            }
        }
    }
}

@Composable
fun TextInputDialog(
    title: String,
    initialValue: String,
    placeholder: String,
    confirmText: String = "保存",
    onConfirm: (String) -> Unit,
    onDismiss: () -> Unit,
) {
    val c = LocalAppleColors.current
    var value by remember(initialValue) { mutableStateOf(initialValue) }

    Dialog(onDismissRequest = onDismiss) {
        Surface(color = c.surface, contentColor = c.text, shape = RoundedCornerShape(18.dp), modifier = Modifier.fillMaxWidth()) {
            Column(modifier = Modifier.padding(18.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
                Text(title, fontSize = 17.sp, fontWeight = FontWeight.Bold)
                OutlinedTextField(
                    value = value,
                    onValueChange = { value = it },
                    placeholder = { Text(placeholder) },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.End) {
                    TextButton(onClick = onDismiss) { Text("取消", color = c.muted) }
                    Spacer(Modifier.width(8.dp))
                    Button(
                        onClick = {
                            val clean = value.trim()
                            if (clean.isNotEmpty()) onConfirm(clean)
                        },
                        shape = CircleShape,
                        colors = ButtonDefaults.buttonColors(containerColor = c.pillBg, contentColor = c.pillFg),
                    ) {
                        Text(confirmText, fontWeight = FontWeight.SemiBold)
                    }
                }
            }
        }
    }
}
