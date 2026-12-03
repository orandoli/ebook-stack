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
import androidx.compose.material.icons.outlined.Close
import androidx.compose.material.icons.outlined.Person
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.Dialog
import com.ebookstack.books.AppUiState
import com.ebookstack.books.ui.theme.LocalAppleColors

@Composable
fun AccountSheetModal(
    state: AppUiState,
    onDismiss: () -> Unit,
    onOpenLogin: () -> Unit,
    onOpenPassword: () -> Unit,
    onLogout: () -> Unit,
    onSaveServerUrl: (String) -> Unit,
) {
    val c = LocalAppleColors.current
    val user = state.authMe?.user
    val signedIn = state.isLoggedIn && user != null
    var srvInput by remember(state.serverUrl) { mutableStateOf(state.serverUrl) }

    Dialog(onDismissRequest = onDismiss) {
        Surface(
            color = c.surface,
            contentColor = c.text,
            shape = RoundedCornerShape(20.dp),
            modifier = Modifier.fillMaxWidth(),
        ) {
            Column(modifier = Modifier.padding(18.dp), verticalArrangement = Arrangement.spacedBy(16.dp)) {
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
                            .background(if (signedIn) c.blueSoft else c.surface3),
                        contentAlignment = Alignment.Center,
                    ) {
                        if (signedIn) {
                            Text(user!!.username.take(1).uppercase(), color = c.blue, fontSize = 20.sp, fontWeight = FontWeight.Bold)
                        } else {
                            Icon(Icons.Outlined.Person, contentDescription = null, tint = c.text, modifier = Modifier.size(24.dp))
                        }
                    }
                    Column(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            Text(
                                text = if (signedIn) user!!.username else "访客模式",
                                color = c.text,
                                fontSize = 17.sp,
                                fontWeight = FontWeight.Bold,
                            )
                            Box(
                                modifier = Modifier
                                    .clip(CircleShape)
                                    .background(if (signedIn) c.blueSoft else c.surface3)
                                    .padding(horizontal = 8.dp, vertical = 2.dp),
                            ) {
                                val roleLabel = when {
                                    signedIn && user?.role == "admin" -> "管理员"
                                    signedIn -> "云书房读者"
                                    else -> "未登录"
                                }
                                Text(roleLabel, color = if (signedIn) c.blue else c.muted, fontSize = 11.sp, fontWeight = FontWeight.SemiBold)
                            }
                        }
                        Text(
                            text = if (signedIn) "${state.counts.all} 本藏书 · ${state.counts.finished} 本已读完"
                            else "可先逛「搜索」；登录后同步私人书架与历史记录",
                            color = c.muted,
                            fontSize = 12.5.sp,
                        )
                    }
                }

                // Server Address Input
                Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    Text("云书房服务器地址", color = c.muted, fontSize = 12.sp)
                    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        OutlinedTextField(
                            value = srvInput,
                            onValueChange = { srvInput = it },
                            singleLine = true,
                            placeholder = { Text("http://127.0.0.1:8097", fontSize = 13.sp) },
                            modifier = Modifier.weight(1f),
                        )
                        Button(
                            onClick = { onSaveServerUrl(srvInput) },
                            shape = CircleShape,
                            colors = ButtonDefaults.buttonColors(containerColor = c.surface2, contentColor = c.text),
                            contentPadding = PaddingValues(horizontal = 14.dp, vertical = 10.dp),
                        ) {
                            Text("连接", fontSize = 13.sp, fontWeight = FontWeight.SemiBold)
                        }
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
                    if (signedIn) {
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
                    } else {
                        Row(
                            modifier = Modifier
                                .fillMaxWidth()
                                .clickable { onDismiss(); onOpenLogin() }
                                .padding(horizontal = 16.dp, vertical = 14.dp),
                            horizontalArrangement = Arrangement.SpaceBetween,
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Text("登录云书房账号", color = c.blue, fontSize = 15.sp, fontWeight = FontWeight.SemiBold)
                            Icon(Icons.AutoMirrored.Outlined.KeyboardArrowRight, contentDescription = null, tint = c.blue)
                        }
                    }
                }
            }
        }
    }
}

@Composable
fun LoginDialog(
    serverUrl: String,
    error: String,
    busy: Boolean,
    onLogin: (String, String) -> Unit,
    onDismiss: () -> Unit,
) {
    val c = LocalAppleColors.current
    var username by remember { mutableStateOf("") }
    var password by remember { mutableStateOf("") }

    Dialog(onDismissRequest = onDismiss) {
        Surface(
            color = c.surface,
            contentColor = c.text,
            shape = RoundedCornerShape(20.dp),
            modifier = Modifier.fillMaxWidth(),
        ) {
            Column(modifier = Modifier.padding(20.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text("登录云书房", fontSize = 20.sp, fontWeight = FontWeight.Bold)
                    Box(
                        modifier = Modifier
                            .size(30.dp)
                            .clip(CircleShape)
                            .background(c.surface2)
                            .clickable(onClick = onDismiss),
                        contentAlignment = Alignment.Center,
                    ) {
                        Icon(Icons.Outlined.Close, contentDescription = "关闭", tint = c.muted, modifier = Modifier.size(18.dp))
                    }
                }
                Text(
                    "输入管理员为您分配的账号与密码，同步书架、藏书、阅读目标与搜索历史。",
                    color = c.muted,
                    fontSize = 13.sp,
                )
                OutlinedTextField(
                    value = username,
                    onValueChange = { username = it },
                    label = { Text("用户名") },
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
                if (error.isNotBlank()) {
                    Text(error, color = c.red, fontSize = 12.5.sp)
                }
                Button(
                    onClick = { onLogin(username, password) },
                    enabled = !busy,
                    shape = RoundedCornerShape(12.dp),
                    colors = ButtonDefaults.buttonColors(containerColor = c.blue, contentColor = Color.White),
                    modifier = Modifier.fillMaxWidth().height(46.dp),
                ) {
                    Text(if (busy) "登录中…" else "登录", fontSize = 15.sp, fontWeight = FontWeight.SemiBold)
                }
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text("服务器：$serverUrl", color = c.dim, fontSize = 11.5.sp)
                    Text(
                        "稍后登录",
                        color = c.muted,
                        fontSize = 13.sp,
                        modifier = Modifier.clickable(onClick = onDismiss).padding(4.dp),
                    )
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
    serverUrl: String,
    serverError: String,
    error: String,
    busy: Boolean,
    onLogin: (String, String) -> Unit,
    onSaveServerUrl: (String) -> Unit,
) {
    val c = LocalAppleColors.current
    var username by remember { mutableStateOf("") }
    var password by remember { mutableStateOf("") }
    var srvInput by remember(serverUrl) { mutableStateOf(serverUrl) }
    var showServerEditor by remember { mutableStateOf(false) }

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
                    label = { Text("用户名") },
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

                HorizontalDivider(color = c.line, modifier = Modifier.padding(top = 4.dp))

                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .clickable { showServerEditor = !showServerEditor }
                        .padding(vertical = 4.dp),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text("服务器：$serverUrl", color = c.dim, fontSize = 12.sp, modifier = Modifier.weight(1f))
                    Text(if (showServerEditor) "收起" else "切换地址", color = c.blue, fontSize = 12.5.sp, fontWeight = FontWeight.Medium)
                }

                if (showServerEditor) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        OutlinedTextField(
                            value = srvInput,
                            onValueChange = { srvInput = it },
                            singleLine = true,
                            placeholder = { Text("http://127.0.0.1:8097", fontSize = 13.sp) },
                            modifier = Modifier.weight(1f),
                        )
                        Button(
                            onClick = { onSaveServerUrl(srvInput) },
                            shape = CircleShape,
                            colors = ButtonDefaults.buttonColors(containerColor = c.surface2, contentColor = c.text),
                            contentPadding = PaddingValues(horizontal = 14.dp, vertical = 10.dp),
                        ) {
                            Text("连接", fontSize = 13.sp, fontWeight = FontWeight.SemiBold)
                        }
                    }
                }
            }
        }
    }
}
