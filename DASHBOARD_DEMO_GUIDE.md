# 看板演示：项目总结与 GitHub 入门

## 1. 演示目标

用订单转换通知邮件做一个可访问的运营看板。体验者打开 GitHub Pages 查看汇总；只有管理端扫描邮箱并发布数据。体验者不需要邮箱账号或授权码。

## 2. 已确认的业务口径

### 订单导入通知

邮件来自 `flagalert@myevergreen.com`。主题中的 `SUCCESS` / `ERROR` 表示任务通知状态，`Package` 后面的文字用于分类。分类先保留原始 Package 名称，不要求先维护完整渠道映射表。

- 成功邮件正文可包含 `SuccessPOCount`、`ErrorPOCount`、`SuccessOrderAmount`。
- 这里的 `ErrorPOCount` 是订单转换失败数量；任务本身可以正常完成。
- 错误邮件表示 SSIS 程序包或执行步骤运行出错。它与订单失败 PO 是不同指标。
- SQL Server Agent 总结果和单个步骤结果可能不同；第一版以邮件为数据源，后续可再接 Agent。

### 订单来源与 EDI

- 订单来源包括 AEMirror、DropShipAmazon、EDI、WAYFAIR、DropShipChannelAdvisor、DropShipFTP 等，以邮件 Package 名称为准。
- EDI 来源通过 EDI850 导入订单。
- EDI810 是 Invoice 信息；EDI856 是 Shipment 信息。二者按各自通知中的成功数和失败数分别统计。

看板需要区分订单 PO 成功/失败、包运行错误、EDI810 结果和 EDI856 结果。不要把这些数量合并成一个“失败数”。 订单总览和订单导入页面只统计订单来源邮件，EDI810/EDI856 的成功数与失败数仅在各自页面展示；成功率和失败率按当前筛选范围内的成功数、失败数动态计算。 EDI 邮件的 ErrorCount 是 Invoice/Shipment 处理失败数，不计入失败 PO。

## 3. 数据流

```text
网易企业邮箱
   │ IMAP SSL，只读扫描
   ▼
本机管理端（index.html + server.py）
   ├── 保存完整解析记录 → data/dashboard.json（本机，不上传）
   └── 生成公开汇总（不含主题和 Message-ID）
         ├── 保存副本 → docs/data/dashboard.json（本机）
         └── 上传同一份 JSON → GitHub → GitHub Pages（docs/index.html）
```

本机存档用于去重和后续累计。每次扫描都会先将按日期、Package 和邮件状态聚合的公开 JSON 写入本地 `docs/data/dashboard.json`，再把完全相同的内容上传 GitHub。公开数据不含邮件主题和 Message-ID。若远端发布失败，本机两份文件仍会更新，管理页面会明确显示未同步状态。公开页面的日期选择器控制显示范围；扫描后它会更新为最近一次扫描范围。更改显示范围不删除历史数据。

## 4. 本机操作流程

1. 确认 Windows 用户环境变量 `GITHUB_TOKEN` 已设置。
2. 在项目目录启动服务：

   ```powershell
   python server.py
   ```

3. 打开 `http://127.0.0.1:8766/`。
4. 点击“邮箱连接设置”，输入邮箱地址和客户端授权码，选择扫描天数。
5. 点击“连接并扫描”。服务会读取收件箱中符合日期范围的通知邮件，按邮件 Message-ID 合并到本机完整数据集，生成并保存本机公开汇总，再推送同一份公开汇总。
6. 页面分别显示本机保存和 GitHub 发布状态。公开页面刷新后读取 `docs/data/dashboard.json`，以管理端发布的 `displayDays` 作为默认日期范围；刷新会重新请求最新 JSON。

扫描范围用于本次 IMAP 搜索和看板默认显示范围。本机存档和公开汇总保留历史记录，重复扫描按邮件 ID 去重。

## 5. 第一次使用 GitHub

### 建仓库并上传

1. 创建仓库 `order-conversion-dashboard-v2`。
2. 从 GitHub 的空仓库页面点击 **uploading an existing file**。
3. 上传 `.gitignore`、`README.md`、`index.html`、`server.py` 和 `docs/` 文件夹。
4. 不上传根目录的 `data/` 文件夹。
5. 点击 **Commit changes**。

### 发布 GitHub Pages

在仓库中打开 **Settings → Pages**，选择：

- Source：**Deploy from a branch**
- Branch：`main`
- Folder：`/docs`

保存后，Pages 网站地址为：

`https://mikeyin2028.github.io/order-conversion-dashboard-v2/`

GitHub Pages 发布的是静态页面，不执行 Python。邮箱扫描和 GitHub 数据发布由管理者本机的 `server.py` 完成。

### Fine-grained Token

创建路径：GitHub 头像 → **Settings → Developer settings → Personal access tokens → Fine-grained tokens → Generate new token**。

- Resource owner：`mikeyin2028`
- Repository access：只选 `order-conversion-dashboard-v2`
- Repository permissions：`Contents` 设为 **Read and write**；`Metadata` 只读为 GitHub 自动要求
- Token 不发到聊天、不写入项目文件。Windows 用户环境变量名为 `GITHUB_TOKEN`。若扫描后返回 HTTP 403，通常是 Token 未授权访问新仓库或缺少 `Contents: Read and write`；更新权限/环境变量后，重启 `server.py` 再重试发布。

Token 过期或撤销后，需要在本机更新环境变量并重启 `server.py`。

## 6. 常见现象

- **渠道订单分布切换**：下拉框在成功 PO 与失败 PO 之间切换时，图表数据、图例和说明文字同步更新。本机管理页与公开页使用相同交互。 **运行错误页面**单独显示 ERROR 邮件数、涉及程序包数和邮件正文中的 SSIS Total Errors；趋势图与分布图使用错误指标，不显示 PO 口径；趋势按邮件记录中的原始日历日期归组，不做时区二次换日。分布指标可切换；当前范围没有对应数据时显示空状态，不用占位数值画出数据。
- **扫描显示 0 封**：先检查收件箱范围、日期和发件人地址 `flagalert@myevergreen.com`。扫描器读取 IMAP 收件箱，不是 Foxmail 本地缓存。
- **点击扫描出现 `Failed to fetch`**：浏览器没有连上本机服务。确认服务运行在 `127.0.0.1:8766`，然后刷新本机页面。
- **提示 `扫描失败：OSError`**：服务已收到扫描请求，但连接 IMAP 时发生系统网络错误。确认 DNS 可解析 `imaphz.qiye.163.com`，并确认本机可连接 SSL 端口 `993`。如果端口可达但扫描仍报错，服务进程可能运行在限制外网的沙箱、代理或防火墙环境中；停止受限进程，再从有外网权限的本机 PowerShell 在项目目录启动 `python server.py`。网易企业邮箱 IMAP SSL 地址为 `imaphz.qiye.163.com:993`。重启服务不会自动扫描；刷新页面后手动重新连接扫描。
- **本机图表还是旧内容**：刷新本机页面，并确认本机服务正在运行；查看扫描窗口的同步状态。
- **GitHub 页面仍显示旧数据**：确认扫描结果显示已同步到 GitHub，再刷新公开页面；Pages 构建可能有短暂延迟。
- **“汇总条数”不等于邮件封数**：公开数据按日期、Package 和状态聚合。一行汇总可能代表多封邮件；公开页面应显示邮件数和 PO 数，避免混淆。
- **本机和公开 PO 不一致**：确认两页显示相同的日历日期范围，再比较成功 PO 与失败 PO。不要把运行错误数当成失败 PO。

## 7. 可复用的看板项目流程

1. 先定义看板要支持的决定和目标用户。
2. 明确指标口径、日期口径、来源和重复记录规则。
3. 拿成功、业务失败、任务运行错误等真实样例，先确认解析字段。
4. 把数据采集与页面展示分开：适配器负责来源，统一记录模型供各页面使用。
5. 先做可切换的低保真页面，再用真实样例校正数字和交互。
6. 设计本机/私有数据与公开数据边界，公开端只放必要汇总。
7. 明确刷新频率、历史保留、失败提示和数据维护责任。

## 8. 当前边界与下一步方向

- 第一版从邮件读取；SQL Server Agent Job/Step 监控作为后续数据源。
- 当前扫描由本机手动触发；定时扫描可后续增加。
- 邮箱授权码和 GitHub Token 均留在本机环境，不进入静态网页。
- 公开页面不设访问登录；发布的数据任何人可读取。

