# 每日个人专属日报自动化系统 (`daily-briefing`)

零额外花销、无需自有服务器、电脑关机也能每天北京时间 **06:30–07:30** 收到一份精简 Gmail 导览卡片，点击一键跳转托管在 **GitHub Pages** 上的高颜值互动 HTML5 早报网页。

## 网页与邮件分工
- **互动 HTML5 早报网页（`docs/` → GitHub Pages）**：
  - 3 套一键换肤（📜 暖色纸质晨读 / 🌙 极客暗黑 / ✨ 现代 Bento）+ 顶部进度条 + 悬浮目录 + 历史归档下拉切换；
  - 顶部 Bento：青岛实时天气 + 按时间排序的 2 项精简倒计时（最近节日/生日 + 28 考研初试）；
  - 板块一：AI 前沿自然段落（无更新模型自动省略）+ GitHub 热门开源中文解析 + 阵营筛选；
  - 板块二：武忠祥 MOOC 直达 + 昨日《人民日报》精选 + 1:1 等量中央/国际时政；
  - 板块三：20 考研词 + 10 能源动力热词（2 列闪卡网格、Web Speech 发音、`🙈` 遮罩自测、`⭐` 生词收藏、`✓` 掌握度统计），文末附**加粗斜体**高亮造句（支持点击单词弹窗查词与显示/隐藏译文）。
- **Gmail 晨读卡片（`output/email_preview.html`）**：包含天气、倒计时、各板块摘要及直达网页按钮。

## 本地常用命令
```powershell
# 安装依赖
python -m pip install -r requirements.txt

# 运行单元测试
python -m pytest -v

# 离线预览（生成 docs/index.html 网页与 output/email_preview.html 邮件预览）
python -m src.main --mock-llm --dry-run
```

## 上线部署
请直接查看 [DEPLOY_GUIDE.md](./DEPLOY_GUIDE.md)，按步骤在 5 分钟内免费部署。
