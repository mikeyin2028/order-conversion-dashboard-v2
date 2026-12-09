# 订单转换运营看板

本项目用邮件通知统计订单导入、EDI 810/856 处理和程序包运行结果。项目分成本机管理端和 GitHub Pages 公开看板：本机读取邮箱，发布汇总数据；访问者只读公开页面，不需要连接邮箱。

## 当前结构

- `index.html`：本机管理页面。
- `server.py`：本机 Web 服务、IMAP 扫描、本地存档和 GitHub 汇总发布。
- `data/dashboard.json`：本机邮件解析记录，Git 忽略，不上传。
- `docs/index.html`：GitHub Pages 看板。
- `docs/data/dashboard.json`：公开页面读取的按日期、Package 和状态汇总的数据。
- [DASHBOARD_DEMO_GUIDE.md](DASHBOARD_DEMO_GUIDE.md)：项目流程、GitHub 首次使用步骤和通用看板经验。
- [TECH_STACK_SUMMARY.md](TECH_STACK_SUMMARY.md)：项目技术、平台与国内外方案对比模板。

## 本机启动

在项目目录运行 `python server.py`，然后打开 `http://127.0.0.1:8766/`。在左侧“邮箱连接设置”输入邮箱账号和客户端授权码，选择扫描范围并开始扫描。授权码不会写入项目文件。 渠道订单分布图可切换查看成功 PO 或失败 PO。运营总览和订单导入中的 PO 指标不包含 EDI810/EDI856 的处理数量；EDI 邮件中的 `ErrorCount` 是 Invoice/Shipment 处理失败数，不属于订单失败 PO。成功率与失败率按当前指标实时计算。 运行错误页面单独统计 ERROR 邮件、涉及程序包数和 SSIS Total Errors，不显示 PO 数；每日趋势按邮件记录日期归组，展示 ERROR 邮件数与 SSIS Total Errors；日期使用邮件记录中的日历日期，与公开汇总口径一致，分布图可切换查看两项错误指标。无数据时显示空状态，不用占位数值伪造图表。

如果页面提示 `Failed to fetch`，先确认本机服务仍在运行并刷新页面。如果提示 `扫描失败：OSError`，检查本机服务进程是否能访问外网和网易 IMAP SSL 端口 `imaphz.qiye.163.com:993`。受限的沙箱或代理环境可能阻断服务进程的外部连接；可关闭该服务，并从有网络权限的本机 PowerShell 在项目目录重新运行 `python server.py`。不需要把邮箱授权码写入配置文件。

## GitHub Pages

仓库：`mikeyin2028/order-conversion-dashboard-v2`  
公开页面：[https://mikeyin2028.github.io/order-conversion-dashboard-v2/](https://mikeyin2028.github.io/order-conversion-dashboard-v2/)

Pages 从 `main` 分支的 `/docs` 发布。每次扫描后，本机先保存完整解析记录，再生成公开汇总并写入本地 `docs/data/dashboard.json`，随后将同一份 JSON 推送到 GitHub。远端发布失败时，本机完整数据和公开汇总仍已更新，管理页面会分别提示本机保存状态与 GitHub 发布状态。公开数据不包含邮件主题或邮件标识；任何访问页面的人都能读取公开汇总。

## 凭据和数据安全

- 不要上传根目录 `data/dashboard.json`。
- 不要把网易邮箱授权码或 GitHub Token 写入源码、JSON、截图或聊天。
- GitHub Token 由 Windows 用户环境变量 `GITHUB_TOKEN` 提供；Fine-grained Token 必须允许访问 `order-conversion-dashboard-v2`，并授予 `Contents: Read and write`。修改环境变量后需重启 `server.py`。

