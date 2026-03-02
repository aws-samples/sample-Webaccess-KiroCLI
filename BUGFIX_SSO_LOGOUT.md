# SSO Logout Account Switch Fix

## 问题描述

用户通过 IAM Identity Center SSO 登录后，点击登出再重新登录时，不会显示 IAM Identity Center 的登录界面，而是直接使用之前的账号自动登录。这导致用户无法切换到不同的 IAM Identity Center 账号。

## 根本原因

当前的 `/auth/logout` 端点只清除了平台级别的认证状态（cookies、tokens、会话），但没有终止 IAM Identity Center 的 SSO 会话。当用户再次访问 `/auth/saml/login` 时，IAM Identity Center 发现 SSO 会话仍然有效，直接返回 SAML 响应，不显示登录界面。

## 修复方案

采用 **IdP-Initiated Logout** 方案：在用户登出时，重定向到 IAM Identity Center 的登出 URL，让 IdP 清除 SSO 会话。

## 修改内容

### 1. 后端修改 (`backend/app/api/v1/auth.py`)

修改 `/auth/logout` 端点，在响应中返回 IAM Identity Center 的登出 URL：

```python
# 构造 IAM Identity Center 登出 URL 以清除 SSO 会话
idp_logout_url = None
if settings.SAML_IDP_SSO_URL:
    from urllib.parse import urlparse
    parsed = urlparse(settings.SAML_IDP_SSO_URL)
    # AWS IAM Identity Center 登出 URL 格式: https://<domain>/logout
    idp_logout_url = f"{parsed.scheme}://{parsed.netloc}/logout"

return {
    "success": True, 
    "message": "Logged out successfully",
    "data": {
        "idp_logout_url": idp_logout_url
    }
}
```

### 2. 前端 API 修改 (`frontend/src/api/auth.ts`)

更新 `logout` 函数的返回类型，包含 `idp_logout_url`：

```typescript
export function logout() {
  return request.post<{ 
    success: boolean; 
    message: string; 
    data?: { idp_logout_url?: string } 
  }>('/auth/logout')
}
```

### 3. 前端 Store 修改 (`frontend/src/stores/auth.ts`)

修改 `logout` 函数，处理 IdP 登出重定向：

```typescript
async function logout() {
  if (proactiveRefreshTimer) clearTimeout(proactiveRefreshTimer)
  try {
    const res = await apiLogout()
    user.value = null
    
    // 如果后端返回了 IdP 登出 URL，重定向到 IdP 登出以清除 SSO 会话
    if (res.data.data?.idp_logout_url) {
      window.location.href = res.data.data.idp_logout_url
    } else {
      // 否则直接跳转到登录页
      window.location.href = '/login'
    }
  } catch {
    // 即使登出失败，也清除本地状态并跳转到登录页
    user.value = null
    window.location.href = '/login'
  }
}
```

## 工作流程

修复后的登出流程：

1. 用户点击"退出登录"
2. 前端调用 `/auth/logout` API
3. 后端执行：
   - 关闭用户的所有终端会话
   - 撤销 Refresh Token
   - 将 Access Token 加入黑名单
   - 删除浏览器 cookies
   - 记录审计日志
   - 返回 IAM Identity Center 登出 URL
4. 前端接收响应后：
   - 清除本地用户状态
   - 重定向到 IAM Identity Center 登出 URL
5. IAM Identity Center 清除 SSO 会话
6. 用户再次登录时会看到 IAM Identity Center 登录界面，可以选择不同账号

## 测试步骤

1. 使用账号 A 通过 SSO 登录平台
2. 点击"退出登录"
3. 验证浏览器重定向到 IAM Identity Center 登出页面
4. 点击"SSO Login"重新登录
5. 验证显示 IAM Identity Center 登录界面（而不是自动登录）
6. 可以选择账号 B 登录
7. 验证成功使用账号 B 登录平台

## 兼容性说明

- 如果 `SAML_IDP_SSO_URL` 未配置，后端返回 `idp_logout_url: null`，前端直接跳转到登录页
- 如果 IAM Identity Center 不支持 `/logout` 端点，可能需要调整 URL 格式
- 修改向后兼容，不影响现有的登出功能

## 注意事项

1. **IAM Identity Center 登出 URL 格式**：当前假设为 `https://<domain>/logout`，如果实际格式不同，需要调整代码
2. **登出后重定向**：IAM Identity Center 登出后可能不会自动重定向回应用，用户需要手动点击"SSO Login"
3. **环境变量**：确保 `SAML_IDP_SSO_URL` 在 `.env` 文件中正确配置

## 回滚方案

如果修复导致问题，可以回滚到原始代码：

```python
# 后端 auth.py
return {"success": True, "message": "Logged out successfully"}
```

```typescript
// 前端 auth.ts
export function logout() {
  return request.post('/auth/logout')
}

// 前端 stores/auth.ts
async function logout() {
  if (proactiveRefreshTimer) clearTimeout(proactiveRefreshTimer)
  try {
    await apiLogout()
  } finally {
    user.value = null
    window.location.href = '/login'
  }
}
```

## 相关文档

- [SAML Single Logout (SLO) Specification](https://docs.oasis-open.org/security/saml/v2.0/saml-profiles-2.0-os.pdf)
- [AWS IAM Identity Center SAML Documentation](https://docs.aws.amazon.com/singlesignon/latest/userguide/samlfederationconcept.html)
