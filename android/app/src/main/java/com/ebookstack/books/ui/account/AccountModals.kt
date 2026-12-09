package com.ebookstack.books.ui.account

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.KeyboardArrowRight
import androidx.compose.material.icons.automirrored.outlined.MenuBook
import androidx.compose.material.icons.outlined.Person
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.Dialog
import com.ebookstack.books.AppUiState
import com.ebookstack.books.BuildConfig
import com.ebookstack.books.ui.theme.LocalAppleColors

@Composable
fun AccountSheetModal(
    state: AppUiState,
    onDismiss: () -> Unit,
    onOpenPassword: () -> Unit,
    onLogout: () -> Unit,
    onCheckAppUpdate: () -> Unit,
    onDownloadAppUpdate: () -> Unit,
) {
    val c = LocalAppleColors.current
    val user = state.authMe?.user ?: return
    val username = user.username

    Dialog(onDismissRequest = onDismiss) {
        Surface(
            color = c.surface,
            contentColor = c.text,
            shape = RoundedCornerShape(20.dp),
            modifier = Modifier.fillMaxWidth(),
        ) {
            Column(
                modifier = Modifier.padding(18.dp).verticalScroll(rememberScrollState()),
                verticalArrangement = Arrangement.spacedBy(16.dp),
            ) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text("账户", fontSize = 18.sp, fontWeight = FontWeight.Bold)
                    Text(
                        "完成",
                        color = c.blue,
                        fontSize = 15.5.sp,
                        fontWeight = FontWeight.SemiBold,
                        modifier = Modifier.clickable(onClick = onDismiss).padding(4.dp),
                    )
                }

                // Identity Card (zero Z-Library / Admin references!)
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .clip(RoundedCornerShape(14.dp))
                        .background(c.surface2)
                        .border(1.dp, c.line, RoundedCornerShape(14.dp))
                        .padding(14.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(14.dp),
                ) {
                    Box(
                        modifier = Modifier
                            .size(48.dp)
                            .clip(CircleShape)
                            .background(c.blueSoft),
                        contentAlignment = Alignment.Center,
                    ) {
                        if (username.isNotBlank()) {
                            Text(username.take(1).uppercase(), color = c.blue, fontSize = 20.sp, fontWeight = FontWeight.Bold)
                        } else {
                            Icon(Icons.Outlined.Person, contentDescription = null, tint = c.blue, modifier = Modifier.size(24.dp))
                        }
                    }
                    Column(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            Text(
                                text = username,
                                color = c.text,
                                fontSize = 15.5.sp,
                                fontWeight = FontWeight.Bold,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis,
                                modifier = Modifier.weight(1f, fill = false),
                            )
                            Box(
                                modifier = Modifier
                                    .clip(CircleShape)
                                    .background(c.blueSoft)
                                    .padding(horizontal = 8.dp, vertical = 2.dp),
                            ) {
                                Text("云书房读者", color = c.blue, fontSize = 11.sp, fontWeight = FontWeight.SemiBold)
                            }
                        }
                        Text(
                            text = "${state.counts.all} 本藏书 · ${state.counts.finished} 本已读完",
                            color = c.muted,
                            fontSize = 12.5.sp,
                        )
                    }
                }

                // Actions List
                Column(
                    modifier = Modifier
                        .fillMaxWidth()
                        .clip(RoundedCornerShape(14.dp))
                        .background(c.surface2)
                        .border(1.dp, c.line, RoundedCornerShape(14.dp)),
                ) {
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .clickable(enabled = !state.appUpdateChecking && !state.appUpdateDownloading) {
                                onCheckAppUpdate()
                            }
                            .padding(horizontal = 16.dp, vertical = 14.dp),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Column(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                            Text("客户端更新", color = c.text, fontSize = 15.sp, fontWeight = FontWeight.Medium)
                            Text("当前版本 v${BuildConfig.VERSION_NAME}", color = c.muted, fontSize = 12.sp)
                        }
                        when {
                            state.appUpdateChecking -> {
                                CircularProgressIndicator(
                                    modifier = Modifier.size(16.dp),
                                    color = c.blue,
                                    strokeWidth = 2.dp,
                                )
                            }
                            state.hasAppUpdate -> {
                                Box(
                                    modifier = Modifier
                                        .clip(CircleShape)
                                        .background(c.blueSoft)
                                        .padding(horizontal = 9.dp, vertical = 3.dp),
                                ) {
                                    Text(
                                        "有新版 v${state.appUpdateInfo?.versionName.orEmpty()}",
                                        color = c.blue,
                                        fontSize = 11.5.sp,
                                        fontWeight = FontWeight.SemiBold,
                                    )
                                }
                            }
                            else -> {
                                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                                    Text("检查更新", color = c.muted, fontSize = 13.sp)
                                    Icon(Icons.AutoMirrored.Outlined.KeyboardArrowRight, contentDescription = null, tint = c.muted)
                                }
                            }
                        }
                    }
                    HorizontalDivider(color = c.line)
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .clickable { onDismiss(); onOpenPassword() }
                            .padding(horizontal = 16.dp, vertical = 14.dp),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text("修改登录密码", color = c.text, fontSize = 15.sp, fontWeight = FontWeight.Medium)
                        Icon(Icons.AutoMirrored.Outlined.KeyboardArrowRight, contentDescription = null, tint = c.muted)
                    }
                    HorizontalDivider(color = c.line)
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .clickable { onDismiss(); onLogout() }
                            .padding(horizontal = 16.dp, vertical = 14.dp),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text("退出登录", color = c.red, fontSize = 15.sp, fontWeight = FontWeight.Medium)
                        Icon(Icons.AutoMirrored.Outlined.KeyboardArrowRight, contentDescription = null, tint = c.red)
                    }
                }

                // Inline App Update Card (only when an update is available, downloading, or an error occurred)
                val upInfo = state.appUpdateInfo
                if (state.hasAppUpdate || state.appUpdateDownloading || state.appUpdateError.isNotBlank()) {
                    Column(
                        modifier = Modifier
                            .fillMaxWidth()
                            .clip(RoundedCornerShape(14.dp))
                            .background(c.surface2)
                            .border(1.dp, c.line, RoundedCornerShape(14.dp))
                            .padding(14.dp),
                        verticalArrangement = Arrangement.spacedBy(10.dp),
                    ) {
                        if (upInfo != null && state.hasAppUpdate) {
                            val sizeMb = String.format("%.1f MB", upInfo.size.toDouble() / (1024.0 * 1024.0))
                            Row(
                                modifier = Modifier.fillMaxWidth(),
                                horizontalArrangement = Arrangement.SpaceBetween,
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                Text(
                                    "发现新版客户端 v${upInfo.versionName}",
                                    color = c.text,
                                    fontSize = 14.5.sp,
                                    fontWeight = FontWeight.Bold,
                                )
                                Text(sizeMb, color = c.muted, fontSize = 12.sp)
                            }
                            if (upInfo.notes.isNotBlank()) {
                                Text(upInfo.notes, color = c.muted, fontSize = 12.5.sp)
                            }
                        }
                        if (state.appUpdateDownloading) {
                            val downloadedMb = state.appUpdateDownloadedBytes.toDouble() / (1024.0 * 1024.0)
                            if (state.appUpdateTotalBytes > 0L) {
                                val totalMb = state.appUpdateTotalBytes.toDouble() / (1024.0 * 1024.0)
                                val pct = (state.appUpdateProgress * 100f).toInt().coerceIn(0, 100)
                                LinearProgressIndicator(
                                    progress = { state.appUpdateProgress.coerceIn(0f, 1f) },
                                    color = c.blue,
                                    trackColor = c.line,
                                    modifier = Modifier.fillMaxWidth().clip(CircleShape),
                                )
                                Text(
                                    "正在下载安装包 $pct% · %.1f / %.1f MB".format(downloadedMb, totalMb),
                                    color = c.muted,
                                    fontSize = 12.sp,
                                )
                            } else {
                                LinearProgressIndicator(
                                    color = c.blue,
                                    trackColor = c.line,
                                    modifier = Modifier.fillMaxWidth().clip(CircleShape),
                                )
                                Text(
                                    "正在下载安装包 · 已下载 %.1f MB".format(downloadedMb),
                                    color = c.muted,
                                    fontSize = 12.sp,
                                )
                            }
                        } else if (state.hasAppUpdate) {
                            Button(
                                onClick = onDownloadAppUpdate,
                                shape = CircleShape,
                                colors = ButtonDefaults.buttonColors(containerColor = c.blue, contentColor = Color.White),
                                modifier = Modifier.fillMaxWidth(),
                            ) {
                                Text("立即更新", fontSize = 14.sp, fontWeight = FontWeight.SemiBold)
                            }
                        }
                        if (state.appUpdateError.isNotBlank()) {
                            Text(state.appUpdateError, color = c.red, fontSize = 12.sp)
                        }
                    }
                }
            }
        }
    }
}

@Composable
fun ChangePasswordDialog(
    onSave: (String, String) -> Unit,
    onDismiss: () -> Unit,
) {
    val c = LocalAppleColors.current
    var oldPwd by remember { mutableStateOf("") }
    var newPwd by remember { mutableStateOf("") }
    var confirmPwd by remember { mutableStateOf("") }
    var err by remember { mutableStateOf("") }

    Dialog(onDismissRequest = onDismiss) {
        Surface(color = c.surface, contentColor = c.text, shape = RoundedCornerShape(18.dp), modifier = Modifier.fillMaxWidth()) {
            Column(modifier = Modifier.padding(18.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                Text("修改登录密码", fontSize = 17.sp, fontWeight = FontWeight.Bold)
                OutlinedTextField(
                    value = oldPwd,
                    onValueChange = { oldPwd = it },
                    label = { Text("当前密码") },
                    visualTransformation = PasswordVisualTransformation(),
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                OutlinedTextField(
                    value = newPwd,
                    onValueChange = { newPwd = it },
                    label = { Text("新密码（至少 4 位）") },
                    visualTransformation = PasswordVisualTransformation(),
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                OutlinedTextField(
                    value = confirmPwd,
                    onValueChange = { confirmPwd = it },
                    label = { Text("确认新密码") },
                    visualTransformation = PasswordVisualTransformation(),
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                if (err.isNotBlank()) Text(err, color = c.red, fontSize = 12.sp)
                Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.End) {
                    TextButton(onClick = onDismiss) { Text("取消", color = c.muted) }
                    Spacer(Modifier.width(8.dp))
                    Button(
                        onClick = {
                            when {
                                newPwd.length < 4 -> err = "新密码至少 4 位"
                                newPwd != confirmPwd -> err = "两次输入的新密码不一致"
                                else -> onSave(oldPwd, newPwd)
                            }
                        },
                        shape = CircleShape,
                        colors = ButtonDefaults.buttonColors(containerColor = c.pillBg, contentColor = c.pillFg),
                    ) { Text("保存新密码") }
                }
            }
        }
    }
}

@Composable
fun FullScreenLoginGate(
    serverError: String,
    error: String,
    busy: Boolean,
    onLogin: (String, String) -> Unit,
) {
    val c = LocalAppleColors.current
    var username by remember { mutableStateOf("") }
    var password by remember { mutableStateOf("") }

    Box(
        modifier = Modifier
            .fillMaxSize()
            .background(c.bg)
            .statusBarsPadding()
            .navigationBarsPadding()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 24.dp, vertical = 32.dp),
        contentAlignment = Alignment.Center,
    ) {
        Surface(
            color = c.surface,
            contentColor = c.text,
            shape = RoundedCornerShape(24.dp),
            modifier = Modifier
                .fillMaxWidth()
                .border(1.dp, c.line, RoundedCornerShape(24.dp)),
        ) {
            Column(
                modifier = Modifier.padding(horizontal = 22.dp, vertical = 28.dp),
                verticalArrangement = Arrangement.spacedBy(14.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
            ) {
                Box(
                    modifier = Modifier
                        .size(56.dp)
                        .clip(RoundedCornerShape(16.dp))
                        .background(c.blueSoft),
                    contentAlignment = Alignment.Center,
                ) {
                    Icon(
                        imageVector = Icons.AutoMirrored.Outlined.MenuBook,
                        contentDescription = null,
                        tint = c.blue,
                        modifier = Modifier.size(30.dp),
                    )
                }
                Text("登录云书房", color = c.text, fontSize = 24.sp, fontWeight = FontWeight.ExtraBold)
                Text(
                    "请先登录您的账号，进入云端私人书房并跨设备同步阅读进度与藏书。",
                    color = c.muted,
                    fontSize = 13.5.sp,
                )

                OutlinedTextField(
                    value = username,
                    onValueChange = { username = it },
                    label = { Text("用户名或邮箱") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                OutlinedTextField(
                    value = password,
                    onValueChange = { password = it },
                    label = { Text("密码") },
                    visualTransformation = PasswordVisualTransformation(),
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )

                val displayError = when {
                    error.isNotBlank() -> error
                    serverError.isNotBlank() -> "连接提示：$serverError"
                    else -> ""
                }
                if (displayError.isNotBlank()) {
                    Text(displayError, color = c.red, fontSize = 12.5.sp, modifier = Modifier.fillMaxWidth())
                }

                Button(
                    onClick = { onLogin(username, password) },
                    enabled = !busy,
                    shape = CircleShape,
                    colors = ButtonDefaults.buttonColors(containerColor = c.blue, contentColor = Color.White),
                    modifier = Modifier.fillMaxWidth().height(48.dp),
                ) {
                    Text(if (busy) "登录中…" else "登录", fontSize = 15.5.sp, fontWeight = FontWeight.SemiBold)
                }
            }
        }
    }
}
