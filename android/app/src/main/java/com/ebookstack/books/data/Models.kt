package com.ebookstack.books.data

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

@Serializable
data class ApiBasicResp(
    val ok: Boolean = false,
    val detail: String? = null,
)

@Serializable
data class UserInfo(
    val id: String = "",
    val username: String = "",
    val role: String = "user",
    val enabled: Boolean = true,
    val implicit: Boolean = false,
)

@Serializable
data class AuthMeResp(
    val ok: Boolean = false,
    val authenticated: Boolean = false,
    val hasAccounts: Boolean = true,
    val needsSetup: Boolean = false,
    val authMode: String = "session",
    val user: UserInfo? = null,
)

@Serializable
data class LoginResp(
    val ok: Boolean = false,
    val user: UserInfo? = null,
    val redirectTo: String? = null,
    val detail: String? = null,
)

@Serializable
data class ReadingGoalData(
    val targetMins: Int = 30,
    val history: Map<String, Int> = emptyMap(),
    val bestStreak: Int = 0,
)

@Serializable
data class UserProfileResp(
    val ok: Boolean = false,
    val searchHistory: List<String> = emptyList(),
    val readingGoal: ReadingGoalData = ReadingGoalData(),
)

@Serializable
data class BookProgress(
    val chapterIdx: Int = 0,
    val chapterTitle: String = "",
    val scrollRatio: Double = 0.0,
    val percent: Double = 0.0,
    val updatedAt: Double = 0.0,
)

@Serializable
data class LocalProgressRecord(
    val bookId: String = "",
    val chapterIdx: Int = 0,
    val chapterTitle: String = "",
    val scrollRatio: Double = 0.0,
    val percent: Double = 0.0,
    val updatedAt: Double = 0.0,
    val synced: Boolean = false,
    val baseServerUpdatedAt: Double = 0.0,
)

@Serializable
data class SaveProgressResp(
    val ok: Boolean = false,
    val status: String = "",
    val progress: BookProgress? = null,
    val detail: String? = null,
)

@Serializable
data class BookItem(
    val id: String = "",
    val title: String = "",
    val author: String = "",
    val ext: String = "",
    val size: Long = 0L,
    val hasCover: Boolean = false,
    val coverUrl: String = "",
    val downloadUrl: String = "",
    val chapterCount: Int = 0,
    val status: String = "unread",
    val wantToRead: Boolean = false,
    val hiddenFromContinue: Boolean = false,
    val addedAt: Double = 0.0,
    val lastReadAt: Double = 0.0,
    val finishedAt: Double = 0.0,
    val manualOrder: Int = 0,
    val collectionIds: List<String> = emptyList(),
    val progress: BookProgress? = null,
)

@Serializable
data class LibraryCounts(
    val all: Int = 0,
    val unread: Int = 0,
    val reading: Int = 0,
    val finished: Int = 0,
    val want: Int = 0,
    val ebooks: Int = 0,
    val pdf: Int = 0,
)

@Serializable
data class CollectionItem(
    val id: String = "",
    val name: String = "",
    val sortOrder: Int = 0,
    val bookCount: Int = 0,
)

@Serializable
data class LibraryResp(
    val ok: Boolean = false,
    val books: List<BookItem> = emptyList(),
    val continueReading: List<BookItem> = emptyList(),
    val collections: List<CollectionItem> = emptyList(),
    val counts: LibraryCounts = LibraryCounts(),
)

@Serializable
data class CollectionMutationResp(
    val ok: Boolean = false,
    val collection: CollectionItem? = null,
    val collections: List<CollectionItem>? = null,
    val detail: String? = null,
)

@Serializable
data class BookMutationResp(
    val ok: Boolean = false,
    val book: BookItem? = null,
    val ready: Boolean = false,
    val job: String? = null,
    val affected: Int? = null,
    val detail: String? = null,
)

@Serializable
data class SourceItem(
    val id: String = "",
    val name: String = "",
    val kind: String = "",
    val formats: List<String> = emptyList(),
)

@Serializable
data class SourcesResp(
    val ok: Boolean = false,
    val authenticated: Boolean = false,
    val sources: List<SourceItem> = emptyList(),
)

@Serializable
data class SearchResultItem(
    val id: String = "",
    val source: String = "catalog",
    val title: String = "",
    val author: String = "",
    val ext: String = "",
    val year: String = "",
    val size: String = "",
    val language: String = "",
    val cover: String = "",
    val canIngest: Boolean = true,
    val canReadOnline: Boolean = true,
    val inLibraryBookId: String = "",
    val downloadUrl: String = "",
)

@Serializable
data class SourceSearchResp(
    val ok: Boolean = false,
    val source: String = "auto",
    val page: Int = 1,
    val hasMore: Boolean = false,
    val items: List<SearchResultItem> = emptyList(),
    val detail: String? = null,
)

@Serializable
data class UserJobItem(
    val id: String = "",
    val ref: String = "",
    val mode: String = "library",
    val status: String = "",
    val bookId: String = "",
    val title: String = "",
    val author: String = "",
    val downloadUrl: String = "",
    val error: String = "",
)

@Serializable
data class JobsResp(
    val ok: Boolean = false,
    val jobs: List<UserJobItem> = emptyList(),
)

@Serializable
data class TocItem(
    val index: Int = 0,
    val title: String = "",
    val depth: Int = 0,
)

@Serializable
data class BookmarkItem(
    val id: String = "",
    val chapterIdx: Int = 0,
    val chapterTitle: String = "",
    val scrollRatio: Double = 0.0,
    val excerpt: String = "",
    val note: String = "",
    val createdAt: Double = 0.0,
)

@Serializable
data class AnnotationItem(
    val id: String = "",
    val chapterIdx: Int = 0,
    val chapterTitle: String = "",
    val quote: String = "",
    val prefix: String = "",
    val suffix: String = "",
    val color: String = "sky",
    val note: String = "",
    val createdAt: Double = 0.0,
)

@Serializable
data class ReaderMetaResp(
    val ok: Boolean = false,
    val book: BookItem = BookItem(),
    val toc: List<TocItem> = emptyList(),
    val renderMode: String = "flow",
    val unsupportedReason: String = "",
    val bookmarks: List<BookmarkItem> = emptyList(),
    val annotations: List<AnnotationItem> = emptyList(),
    val detail: String? = null,
)

@Serializable
data class ChapterResp(
    val ok: Boolean = false,
    val index: Int = 0,
    val title: String = "",
    val html: String = "",
    @SerialName("total") val totalChapters: Int = 1,
)

@Serializable
data class ReaderSearchHit(
    val chapterIdx: Int = 0,
    val chapterTitle: String = "",
    val snippet: String = "",
)

@Serializable
data class ReaderSearchResp(
    val ok: Boolean = false,
    val total: Int = 0,
    val hits: List<ReaderSearchHit> = emptyList(),
)

@Serializable
data class BookmarkMutationResp(
    val ok: Boolean = false,
    val bookmark: BookmarkItem? = null,
)

@Serializable
data class AnnotationMutationResp(
    val ok: Boolean = false,
    val annotation: AnnotationItem? = null,
)

@Serializable
data class ReaderPrefs(
    val preset: String = "quiet", // original | quiet | paper | bold | calm | focus
    val appearance: String = "dark", // dark | light
    val pageTurn: String = "slide", // slide | curl | fade | scroll
    val brightness: Int = 100, // 45..100
    val font: String = "serif", // original | sans | serif | kai | round
    val boldText: Boolean = false,
    val fontSize: Int = 18, // 14..28
    val lineHeight: Float = 1.75f,
    val charSpacing: Int = 0, // 0..16
    val justify: Boolean = true,
)

data class RecommendedBook(
    val id: String,
    val title: String,
    val author: String,
    val ext: String,
    val tag: String,
) {
    val coverAssetUri: String
        get() = "file:///android_asset/covers/$id.jpg"
}

data class CategoryRecommendation(
    val id: String,
    val label: String,
    val moreQuery: String,
    val books: List<RecommendedBook>,
)

val CATEGORY_RECOMMENDATIONS: List<CategoryRecommendation> = listOf(
    CategoryRecommendation(
        id = "literature",
        label = "文学小说",
        moreQuery = "小说",
        books = listOf(
            RecommendedBook("rec-lit-1", "活着", "余华", "EPUB", "当代文学"),
            RecommendedBook("rec-lit-2", "百年孤独", "加西亚·马尔克斯", "EPUB", "魔幻现实"),
            RecommendedBook("rec-lit-3", "平凡的世界", "路遥", "EPUB", "茅盾文学奖"),
            RecommendedBook("rec-lit-4", "白夜行", "东野圭吾", "EPUB", "推理经典"),
            RecommendedBook("rec-lit-5", "围城", "钱钟书", "EPUB", "现代讽刺"),
            RecommendedBook("rec-lit-6", "月亮与六便士", "毛姆", "EPUB", "经典译著"),
        ),
    ),
    CategoryRecommendation(
        id = "scifi",
        label = "科幻奇幻",
        moreQuery = "科幻",
        books = listOf(
            RecommendedBook("rec-sci-1", "三体", "刘慈欣", "EPUB", "雨果奖经典"),
            RecommendedBook("rec-sci-2", "沙丘", "弗兰克·赫伯特", "EPUB", "太空史诗"),
            RecommendedBook("rec-sci-3", "基地", "艾萨克·阿西莫夫", "EPUB", "科幻基石"),
            RecommendedBook("rec-sci-4", "银河系漫游指南", "道格拉斯·亚当斯", "EPUB", "幽默科幻"),
            RecommendedBook("rec-sci-5", "凡人修仙传", "忘语", "TXT", "东方幻想"),
            RecommendedBook("rec-sci-6", "雪中悍刀行", "烽火戏诸侯", "EPUB", "武侠奇幻"),
        ),
    ),
    CategoryRecommendation(
        id = "history",
        label = "历史人文",
        moreQuery = "历史",
        books = listOf(
            RecommendedBook("rec-his-1", "明朝那些事儿", "当年明月", "EPUB", "通俗史学"),
            RecommendedBook("rec-his-2", "人类简史", "尤瓦尔·赫拉利", "EPUB", "全球畅销"),
            RecommendedBook("rec-his-3", "万历十五年", "黄仁宇", "EPUB", "大历史观"),
            RecommendedBook("rec-his-4", "枪炮、病菌与钢铁", "贾雷德·戴蒙德", "EPUB", "人类文明"),
            RecommendedBook("rec-his-5", "丝绸之路", "彼得·弗兰科潘", "EPUB", "世界史"),
            RecommendedBook("rec-his-6", "史记", "司马迁", "EPUB", "二十四史之首"),
        ),
    ),
    CategoryRecommendation(
        id = "tech",
        label = "计算机技术",
        moreQuery = "编程",
        books = listOf(
            RecommendedBook("rec-tech-1", "算法导论", "Thomas Cormen", "PDF", "计算机圣经"),
            RecommendedBook("rec-tech-2", "深入理解计算机系统", "Randal Bryant", "PDF", "CSAPP"),
            RecommendedBook("rec-tech-3", "流畅的Python", "Luciano Ramalho", "EPUB", "工程进阶"),
            RecommendedBook("rec-tech-4", "设计数据密集型应用", "Martin Kleppmann", "EPUB", "分布式架构"),
            RecommendedBook("rec-tech-5", "代码整洁之道", "Robert C. Martin", "EPUB", "软件工程"),
            RecommendedBook("rec-tech-6", "计算机网络", "谢希仁", "PDF", "网络基础"),
        ),
    ),
    CategoryRecommendation(
        id = "business",
        label = "经管商业",
        moreQuery = "经济学",
        books = listOf(
            RecommendedBook("rec-biz-1", "经济学原理", "N·格里高利·曼昆", "PDF", "经典教材"),
            RecommendedBook("rec-biz-2", "原则", "瑞·达利欧", "EPUB", "思维框架"),
            RecommendedBook("rec-biz-3", "纳瓦尔宝典", "埃里克·乔根森", "EPUB", "财富哲学"),
            RecommendedBook("rec-biz-4", "穷查理宝典", "彼得·考夫曼", "EPUB", "多元思维"),
            RecommendedBook("rec-biz-5", "思考，快与慢", "丹尼尔·卡尼曼", "EPUB", "行为经济"),
            RecommendedBook("rec-biz-6", "从0到1", "彼得·蒂尔", "EPUB", "创业经典"),
        ),
    ),
    CategoryRecommendation(
        id = "psychology",
        label = "心理哲学",
        moreQuery = "心理学",
        books = listOf(
            RecommendedBook("rec-psy-1", "被讨厌的勇气", "岸见一郎", "EPUB", "阿德勒心理学"),
            RecommendedBook("rec-psy-2", "设计心理学", "唐·诺曼", "EPUB", "交互设计"),
            RecommendedBook("rec-psy-3", "亲密关系", "罗兰·米勒", "EPUB", "人际心理"),
            RecommendedBook("rec-psy-4", "社会心理学", "戴维·迈尔斯", "PDF", "学科名著"),
            RecommendedBook("rec-psy-5", "沉思录", "马可·奥勒留", "EPUB", "斯多葛哲学"),
            RecommendedBook("rec-psy-6", "自卑与超越", "阿尔弗雷德·阿德勒", "EPUB", "个体心理学"),
        ),
    ),
)

@Serializable
data class AppLatestResp(
    val ok: Boolean = false,
    val available: Boolean = false,
    val versionCode: Int = 0,
    val versionName: String = "",
    @SerialName("fileName") val filename: String = "",
    val size: Long = 0L,
    val sha256: String = "",
    val notes: String = "",
    val uploadedAt: Double = 0.0,
    val downloadUrl: String = "/api/app/download",
)

@Serializable
data class OfflineBundleAssetEntry(
    val relPath: String = "",
    val mime: String = "application/octet-stream",
)
