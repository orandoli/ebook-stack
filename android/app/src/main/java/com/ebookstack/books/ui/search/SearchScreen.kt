package com.ebookstack.books.ui.search

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.KeyboardArrowRight
import androidx.compose.material.icons.outlined.Close
import androidx.compose.material.icons.outlined.Search
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import coil.ImageLoader
import com.ebookstack.books.AppUiState
import com.ebookstack.books.data.CATEGORY_RECOMMENDATIONS
import com.ebookstack.books.data.SearchResultItem
import com.ebookstack.books.ui.components.BookCoverArt
import com.ebookstack.books.ui.theme.LocalAppleColors

@Composable
fun SearchScreen(
    state: AppUiState,
    imageLoader: ImageLoader,
    resolveUrl: (String) -> String,
    onQueryChange: (String) -> Unit,
    onSubmitSearch: (String) -> Unit,
    onExtChange: (String) -> Unit,
    onSelectRecCategory: (String) -> Unit,
    onClearHistory: () -> Unit,
    onFetchBook: (SearchResultItem) -> Unit,
    onOpenBook: (String) -> Unit,
    onLoadMore: () -> Unit,
) {
    val c = LocalAppleColors.current
    val extOptions = listOf("" to "全部", "epub" to "EPUB", "pdf" to "PDF", "mobi" to "MOBI", "azw3" to "AZW3", "txt" to "TXT", "fb2" to "FB2", "docx" to "DOCX")
    val activeCat = CATEGORY_RECOMMENDATIONS.firstOrNull { it.id == state.activeRecCatId } ?: CATEGORY_RECOMMENDATIONS.first()

    LazyColumn(
        modifier = Modifier.fillMaxSize().background(c.bg),
        contentPadding = PaddingValues(horizontal = 16.dp, vertical = 14.dp),
        verticalArrangement = Arrangement.spacedBy(16.dp),
    ) {
        item {
            Text("搜索", color = c.text, fontSize = 31.sp, fontWeight = FontWeight.ExtraBold)
        }

        // Apple Books Pill Search Bar
        item {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedTextField(
                    value = state.searchQuery,
                    onValueChange = onQueryChange,
                    placeholder = { Text("图书、作者或 ISBN", fontSize = 14.sp, color = c.dim) },
                    leadingIcon = { Icon(Icons.Outlined.Search, contentDescription = null, tint = c.muted, modifier = Modifier.size(18.dp)) },
                    trailingIcon = {
                        if (state.searchQuery.isNotEmpty()) {
                            IconButton(onClick = { onQueryChange("") }) {
                                Icon(Icons.Outlined.Close, contentDescription = "清空", tint = c.muted, modifier = Modifier.size(18.dp))
                            }
                        }
                    },
                    singleLine = true,
                    keyboardOptions = KeyboardOptions(imeAction = ImeAction.Search),
                    keyboardActions = KeyboardActions(onSearch = { onSubmitSearch(state.searchQuery) }),
                    shape = RoundedCornerShape(14.dp),
                    modifier = Modifier.weight(1f),
                )
                Button(
                    onClick = { onSubmitSearch(state.searchQuery) },
                    shape = CircleShape,
                    colors = ButtonDefaults.buttonColors(containerColor = c.pillBg, contentColor = c.pillFg),
                    contentPadding = PaddingValues(horizontal = 18.dp, vertical = 12.dp),
                ) {
                    Text("搜索", fontSize = 14.sp, fontWeight = FontWeight.SemiBold)
                }
            }
        }

        // Format Pills Row
        item {
            LazyRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                items(extOptions) { (extKey, label) ->
                    val isAct = state.searchExt == extKey
                    Box(
                        modifier = Modifier
                            .clip(CircleShape)
                            .background(if (isAct) c.pillBg else Color.Transparent)
                            .border(1.dp, if (isAct) c.pillBg else c.lineStrong, CircleShape)
                            .clickable { onExtChange(extKey) }
                            .padding(horizontal = 14.dp, vertical = 7.dp),
                    ) {
                        Text(label, color = if (isAct) c.pillFg else c.text, fontSize = 12.5.sp, fontWeight = FontWeight.Medium)
                    }
                }
            }
        }

        // Discover State (Search History + Curated Category Recommendations with 36 bundled covers)
        if (state.searchQuery.isBlank()) {
            if (state.searchHistory.isNotEmpty()) {
                item {
                    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.SpaceBetween,
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Text("最近搜索", color = c.text, fontSize = 19.sp, fontWeight = FontWeight.Bold)
                            Text(
                                "清空",
                                color = c.muted,
                                fontSize = 13.5.sp,
                                modifier = Modifier.clickable(onClick = onClearHistory).padding(4.dp),
                            )
                        }
                        LazyRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            items(state.searchHistory) { kw ->
                                Box(
                                    modifier = Modifier
                                        .clip(CircleShape)
                                        .background(c.surface)
                                        .border(1.dp, c.line, CircleShape)
                                        .clickable { onSubmitSearch(kw) }
                                        .padding(horizontal = 13.dp, vertical = 7.dp),
                                ) {
                                    Text(kw, color = c.text, fontSize = 13.sp)
                                }
                            }
                        }
                    }
                }
            }

            item {
                Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text("分类推荐", color = c.text, fontSize = 20.sp, fontWeight = FontWeight.Bold)
                        Text(
                            "探索更多 ›",
                            color = c.muted,
                            fontSize = 13.5.sp,
                            modifier = Modifier.clickable { onSubmitSearch(activeCat.moreQuery) }.padding(4.dp),
                        )
                    }
                    LazyRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        items(CATEGORY_RECOMMENDATIONS, key = { it.id }) { cat ->
                            val isAct = cat.id == activeCat.id
                            Box(
                                modifier = Modifier
                                    .clip(CircleShape)
                                    .background(if (isAct) c.pillBg else c.surface)
                                    .border(1.dp, if (isAct) c.pillBg else c.line, CircleShape)
                                    .clickable { onSelectRecCategory(cat.id) }
                                    .padding(horizontal = 15.dp, vertical = 8.dp),
                            ) {
                                Text(cat.label, color = if (isAct) c.pillFg else c.text, fontSize = 13.5.sp, fontWeight = FontWeight.SemiBold)
                            }
                        }
                    }
                }
            }

            items(activeCat.books, key = { it.id }) { rec ->
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .clip(RoundedCornerShape(14.dp))
                        .background(c.surface)
                        .border(1.dp, c.line, RoundedCornerShape(14.dp))
                        .clickable { onSubmitSearch(rec.title) }
                        .padding(12.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(14.dp),
                ) {
                    BookCoverArt(
                        title = rec.title,
                        author = rec.author,
                        ext = rec.ext,
                        coverUrl = rec.coverAssetUri,
                        bookId = rec.id,
                        imageLoader = imageLoader,
                        mini = true,
                        cornerRadius = 7.dp,
                        modifier = Modifier.width(56.dp).aspectRatio(2f / 3f),
                    )
                    Column(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                        Text(rec.title, color = c.text, fontSize = 16.sp, fontWeight = FontWeight.Bold, maxLines = 1, overflow = TextOverflow.Ellipsis)
                        Text(rec.author, color = c.muted, fontSize = 13.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
                        Box(
                            modifier = Modifier
                                .clip(RoundedCornerShape(6.dp))
                                .background(c.blueSoft)
                                .padding(horizontal = 8.dp, vertical = 2.dp),
                        ) {
                            Text(rec.tag, color = c.blue, fontSize = 11.sp, fontWeight = FontWeight.Medium)
                        }
                    }
                    Icon(Icons.AutoMirrored.Outlined.KeyboardArrowRight, contentDescription = null, tint = c.dim)
                }
            }
        } else {
            // Live Search Results
            if (state.searchLoading && state.searchItems.isEmpty()) {
                item {
                    Box(modifier = Modifier.fillMaxWidth().padding(32.dp), contentAlignment = Alignment.Center) {
                        CircularProgressIndicator(color = c.blue, strokeWidth = 2.5.dp)
                    }
                }
            } else if (state.searchError.isNotBlank() && state.searchItems.isEmpty()) {
                item {
                    Text(state.searchError, color = c.muted, fontSize = 14.sp, modifier = Modifier.padding(16.dp))
                }
            } else if (state.searchItems.isEmpty()) {
                item {
                    Text("没有找到相关图书，试试更换关键词或格式筛选。", color = c.muted, fontSize = 14.sp, modifier = Modifier.padding(16.dp))
                }
            } else {
                items(state.searchItems, key = { "${it.source}:${it.id}" }) { item ->
                    val activeJob = state.userJobs.firstOrNull { it.ref == item.id && (it.status == "queued" || it.status == "running") }
                    val doneBookId = item.inLibraryBookId.ifBlank {
                        state.userJobs.firstOrNull { it.ref == item.id && it.mode == "library" && it.status == "done" }?.bookId.orEmpty()
                    }
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .clip(RoundedCornerShape(14.dp))
                            .background(c.surface)
                            .border(1.dp, c.line, RoundedCornerShape(14.dp))
                            .padding(12.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(12.dp),
                    ) {
                        BookCoverArt(
                            title = item.title,
                            author = item.author,
                            ext = item.ext,
                            coverUrl = resolveUrl(item.cover),
                            bookId = item.id,
                            imageLoader = imageLoader,
                            mini = true,
                            cornerRadius = 7.dp,
                            modifier = Modifier.width(54.dp).aspectRatio(2f / 3f),
                        )
                        Column(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                            Text(item.title.ifBlank { "未命名图书" }, color = c.text, fontSize = 15.5.sp, fontWeight = FontWeight.Bold, maxLines = 2, overflow = TextOverflow.Ellipsis)
                            Text(item.author.ifBlank { "未知作者" }, color = c.muted, fontSize = 12.5.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
                            val metaText = listOf(item.ext.uppercase(), item.year, item.size, item.language).filter { it.isNotBlank() }.joinToString(" · ")
                            if (metaText.isNotBlank()) Text(metaText, color = c.dim, fontSize = 11.5.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
                        }
                        when {
                            doneBookId.isNotBlank() -> {
                                Button(
                                    onClick = { onOpenBook(doneBookId) },
                                    shape = CircleShape,
                                    colors = ButtonDefaults.buttonColors(containerColor = c.blue, contentColor = Color.White),
                                    contentPadding = PaddingValues(horizontal = 16.dp, vertical = 6.dp),
                                ) {
                                    Text("阅读", fontSize = 13.sp, fontWeight = FontWeight.SemiBold)
                                }
                            }
                            activeJob != null -> {
                                OutlinedButton(
                                    onClick = {},
                                    enabled = false,
                                    shape = CircleShape,
                                    contentPadding = PaddingValues(horizontal = 12.dp, vertical = 6.dp),
                                ) {
                                    Text("入库中…", fontSize = 12.sp)
                                }
                            }
                            else -> {
                                OutlinedButton(
                                    onClick = { onFetchBook(item) },
                                    shape = CircleShape,
                                    contentPadding = PaddingValues(horizontal = 16.dp, vertical = 6.dp),
                                ) {
                                    Text("获取", color = c.blue, fontSize = 13.sp, fontWeight = FontWeight.SemiBold)
                                }
                            }
                        }
                    }
                }
                if (state.searchHasMore) {
                    item {
                        Box(modifier = Modifier.fillMaxWidth().padding(vertical = 8.dp), contentAlignment = Alignment.Center) {
                            OutlinedButton(onClick = onLoadMore, enabled = !state.searchLoading, shape = CircleShape) {
                                Text(if (state.searchLoading) "加载中…" else "加载更多", color = c.text)
                            }
                        }
                    }
                }
            }
        }
    }
}
