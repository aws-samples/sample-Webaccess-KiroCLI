# SSO Logout 修复 - 手工测试指南

## 测试前准备

### 1. 部署修复代码

```bash
# 在 EC2 实例上
cd ~/kirocli-platform

# 拉取最新代码（如果使用 git）
git pull

# 重启后端服务
sudo systemctl restart kirocli-backend

# 重新构建前端（如果修改了前端代码）
cd frontend
npm run build
sudo systemctl reload nginx

# 检查服务状态
sudo systemctl status kirocli-backend
sudo systemctl status nginx
```

### 2. 检查后端日志

```bash
# 实时查看后端日志
sudo journalctl -u kirocli-backend -f
```

### 3. 准备测试账号

- 账号 A：你当前使用的 IAM Identity Center 账号
- 账号 B：另一个不同的 IAM Identity Center 账号（用于测试账号切换）

---

## 测试场景 1：基本登出流程

### 步骤 1：登录

1. 打开浏览器，访问平台 URL：`http://<EC2_IP>:3000`
2. 点击 "SSO Login"
3. 使用账号 A 登录 IAM Identity Center
4. 验证成功登录到平台 Dashboard

### 步骤 2：登出

1. 点击右上角用户菜单
2. 点击 "退出登录"
3. **关键检查点**：观察浏览器地址栏变化

**预期结果：**
- 浏览器应该重定向到 IAM Identity Center 的登出页面
- URL 应该类似：`https://d-xxxxxxxxxx.awsapps.com/logout` 或类似格式
- 可能会显示 "You have been signed out" 或类似消息

**如果失败：**
- 浏览器直接跳转到 `/login` 页面 → 说明后端没有返回 `idp_logout_url`
- 检查后端日志是否有错误
- 检查 `.env` 文件中 `SAML_IDP_SSO_URL` 是否配置正确

### 步骤 3：验证 SSO 会话已清除

1. 在浏览器中访问平台 URL：`http://<EC2_IP>:3000`
2. 点击 "SSO Login"

**预期结果：**
- 应该显示 IAM Identity Center 的登录界面
- 需要重新输入用户名和密码
- **不应该**自动登录

**如果失败：**
- 自动登录到账号 A → SSO 会话未清除，修复未生效

---

## 测试场景 2：账号切换

### 步骤 1：使用账号 A 登录

1. 访问平台 URL
2. 点击 "SSO Login"
3. 使用账号 A 登录
4. 验证登录成功，右上角显示账号 A 的用户名

### 步骤 2：登出

1. 点击 "退出登录"
2. 验证重定向到 IAM Identity Center 登出页面

### 步骤 3：使用账号 B 登录

1. 访问平台 URL
2. 点击 "SSO Login"
3. 在 IAM Identity Center 登录界面，使用账号 B 登录
4. 验证登录成功，右上角显示账号 B 的用户名

**预期结果：**
- 成功切换到账号 B
- Dashboard 显示账号 B 的信息和会话

**如果失败：**
- 仍然登录为账号 A → SSO 会话未清除

---

## 测试场景 3：网络请求验证

### 使用浏览器开发者工具

1. 打开浏览器开发者工具（F12）
2. 切换到 "Network" 标签
3. 登录平台
4. 点击 "退出登录"
5. 查看网络请求

**检查点：**

#### 请求：POST `/api/v1/auth/logout`

**响应状态码：** 200 OK

**响应 Body：**
```json
{
  "success": true,
  "message": "Logged out successfully",
  "data": {
    "idp_logout_url": "https://d-xxxxxxxxxx.awsapps.com/logout"
  }
}
```

**关键验证：**
- `data.idp_logout_url` 字段存在
- URL 格式正确（https://...）
- URL 指向 IAM Identity Center 域名

**如果 `idp_logout_url` 为 `null`：**
- 检查后端 `.env` 文件中的 `SAML_IDP_SSO_URL` 配置
- 检查后端日志是否有错误

---

## 测试场景 4：后端日志验证

### 查看后端日志

```bash
sudo journalctl -u kirocli-backend -n 100 --no-pager | grep -i logout
```

**预期日志内容：**

```
INFO: Audit log: LOGOUT - user_id=1, username=test@example.com, ip=xxx.xxx.xxx.xxx
```

**不应该出现的错误：**
- `AttributeError: 'NoneType' object has no attribute 'scheme'`
- `KeyError: 'SAML_IDP_SSO_URL'`

---

## 测试场景 5：边界情况测试

### 测试 1：未配置 SAML_IDP_SSO_URL

1. 临时注释掉 `.env` 中的 `SAML_IDP_SSO_URL`
2. 重启后端：`sudo systemctl restart kirocli-backend`
3. 登录并登出

**预期结果：**
- 登出成功
- 直接跳转到 `/login` 页面（因为 `idp_logout_url` 为 null）
- 不应该报错

### 测试 2：多次快速登出

1. 登录平台
2. 快速点击 "退出登录" 多次

**预期结果：**
- 第一次登出成功
- 后续请求返回 401 Unauthorized（因为 token 已失效）
- 不应该导致服务器错误

### 测试 3：登出后直接访问受保护页面

1. 登录平台
2. 登出
3. 在浏览器地址栏直接访问 `/dashboard`

**预期结果：**
- 自动重定向到 `/login` 页面
- 不应该能访问 Dashboard

---

## 测试场景 6：会话清理验证

### 验证终端会话已关闭

1. 登录平台
2. 创建 1-2 个终端会话
3. 登出
4. 使用相同账号重新登录
5. 查看会话列表

**预期结果：**
- 之前的会话状态应该是 "closed"
- 不应该有 "running" 状态的旧会话

### 验证 Token 已撤销

1. 登录平台
2. 在浏览器开发者工具中复制 `access_token` cookie 的值
3. 登出
4. 使用 curl 测试旧 token：

```bash
curl -X GET "http://<EC2_IP>:3000/api/v1/auth/me" \
  -H "Cookie: access_token=<旧token值>"
```

**预期结果：**
- 返回 401 Unauthorized
- 错误信息：`{"detail": "Token has been revoked"}` 或类似

---

## 故障排查

### 问题 1：登出后直接跳转到 /login，没有重定向到 IdP

**可能原因：**
1. 后端返回的 `idp_logout_url` 为 null
2. 前端代码未正确处理响应

**排查步骤：**

```bash
# 1. 检查后端配置
grep SAML_IDP_SSO_URL ~/kirocli-platform/backend/.env

# 2. 测试后端 API（需要先登录获取 token）
curl -X POST "http://127.0.0.1:8000/api/v1/auth/logout" \
  -H "Cookie: access_token=<你的token>" \
  -v

# 3. 查看响应中是否包含 idp_logout_url
```

### 问题 2：重定向到 IdP 后显示 404

**可能原因：**
- IAM Identity Center 的登出 URL 格式不正确

**解决方案：**
1. 查看 IAM Identity Center 文档确认正确的登出 URL
2. 可能需要修改后端代码中的 URL 构造逻辑
3. 常见格式：
   - `https://<domain>/logout`
   - `https://<domain>/saml/logout`
   - `https://<domain>/start/logout`

### 问题 3：登出后仍然自动登录

**可能原因：**
1. IdP 登出 URL 不正确，SSO 会话未清除
2. 浏览器缓存问题

**排查步骤：**

```bash
# 1. 清除浏览器缓存和 cookies
# 2. 使用隐私/无痕模式测试
# 3. 检查 IAM Identity Center 会话设置
```

---

## 测试完成检查清单

- [ ] 基本登出流程正常
- [ ] 登出后重定向到 IAM Identity Center 登出页面
- [ ] 再次登录时显示登录界面（不自动登录）
- [ ] 可以切换到不同账号登录
- [ ] 后端 API 返回正确的 `idp_logout_url`
- [ ] 登出后终端会话已关闭
- [ ] 登出后 Token 已撤销
- [ ] 审计日志记录了登出事件
- [ ] 边界情况处理正常（未配置 SAML_IDP_SSO_URL 等）

---

## 测试报告模板

```
测试日期：____________________
测试人员：____________________
环境：____________________

测试结果：
[ ] 通过  [ ] 失败

详细说明：
1. 基本登出流程：
   - 结果：
   - 备注：

2. 账号切换：
   - 结果：
   - 备注：

3. IdP 登出 URL：
   - 实际 URL：
   - 是否正确：

4. 发现的问题：
   -
   -

5. 建议：
   -
   -
```

---

## 需要帮助？

如果测试过程中遇到问题，请提供以下信息：

1. 测试步骤和预期结果
2. 实际结果（截图或描述）
3. 后端日志（`sudo journalctl -u kirocli-backend -n 100`）
4. 浏览器开发者工具中的网络请求详情
5. `.env` 文件中的 SAML 配置（隐藏敏感信息）
