# 5 分钟零基础免费部署指南（GitHub Pages + Gemini + Gmail）

全程 **0 元费用**、无需自己的服务器、电脑关机也可每天北京时间 **06:30–07:30** 收到一份精简早安摘要邮件，点开按钮即可直接打开**互动 HTML5 早报网页**（支持 3 套换肤、单词点读发音、遮罩自测、造句点击弹窗查词与往期归档）。

---

## 第一步：获取 3 个免费密钥（仅需操作一次）

### 1. 获取免费的 `GEMINI_API_KEY`
1. 用你现有的 Google / Gmail 账号打开 [Google AI Studio API Key 页面](https://aistudio.google.com/apikey)。
2. 点击 **Create API key**（创建 API 密钥），复制保存这串以 `AIza...` 开头的密钥，这就是 `GEMINI_API_KEY`。

### 2. 获取免费的 `GMAIL_APP_PASSWORD`（16 位应用专用密码）
> 注意：Gmail SMTP 不能填普通登录密码，必须使用 16 位“应用专用密码”。
1. 登录 Google 账号安全中心，确保已开启 **两步验证（2-Step Verification）**。
2. 打开 [Google 应用专用密码页面](https://myaccount.google.com/apppasswords)。
3. 应用名称填 `Daily Briefing`，点击生成，记录 16 位字母密码，这就是 `GMAIL_APP_PASSWORD`。
4. 你的完整 Gmail 地址就是 `GMAIL_USER`。

---

## 第二步：上传到 GitHub 并开启免费的 GitHub Pages

1. 登录 [GitHub](https://github.com/)，点击右上角 `+` → **New repository**。
2. 仓库名填 `daily-briefing`，**选择 `Public`（公开仓库）**——这是免费开启 GitHub Pages 托管网页的必要条件；请放心，你的 `GEMINI_API_KEY`、`GMAIL_USER` 和 `GMAIL_APP_PASSWORD` 均存放在加密的 GitHub Secrets 中，任何人绝对看不到。
3. 在新建的空仓库页面，点击 `uploading an existing file`，把本项目文件夹内的所有文件（`config.yaml`、`requirements.txt`、`src/`、`data/`、`docs/`、`tests/` 等）全部拖拽上传并点击 **Commit changes**。

> [!IMPORTANT]
> **Windows 用户特别注意（检查隐藏文件夹 `.github`）**：
> 在 Windows 资源管理器拖拽上传时，以点号开头的 `.github` 文件夹有时会被漏传！
> 上传完成后，请在 GitHub 仓库主页确认能否看到 `.github/workflows/daily_briefing.yml`：
> - 如果没看到它：点击 **Add file → Create new file**；
> - 文件名输入 `.github/workflows/daily_briefing.yml`；
> - 把本项目中 `.github/workflows/daily_briefing.yml` 的内容完整复制粘贴进去并 **Commit changes**。

4. **开启 GitHub Pages（30 秒搞定）**：
   - 进入仓库 **Settings** → 左侧 **Pages**；
   - **Build and deployment → Source** 保持 `Deploy from a branch`；
   - **Branch** 选择 `main`，右侧文件夹选择 `/docs`，点击 **Save**。
   - 以后每天脚本会自动把最新的网页发布到 `https://你的用户名.github.io/daily-briefing/`，邮件里的链接会自动拼接好，无需手动填网址！

---

## 第三步：在 GitHub 仓库填入 3 个 Secrets

1. 点击仓库顶部 **Settings** → 左侧 **Secrets and variables** → **Actions**。
2. 点击绿色的 **New repository secret**，依次添加这 3 个 Secret：
   - `GEMINI_API_KEY`
   - `GMAIL_USER`
   - `GMAIL_APP_PASSWORD`
3. *(可选)* 如果想由 A 邮箱发给 B 邮箱，再加一个 `RECIPIENT_EMAIL`。

---

## 第四步：立即试跑，查收你的互动网页早报！

1. 点击仓库顶部 **Actions** 标签页 → 左侧选中 **Daily Personal Briefing**。
2. 点击右侧 **Run workflow** → 直接点绿色 **Run workflow**。
3. 等待约 1–2 分钟变成绿色对勾后，打开 Gmail 查收早安邮件，点击邮件里的 **「📖 打开今日互动 HTML 日报 →」** 即可全屏畅读！
