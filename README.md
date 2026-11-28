# 迹查 · Trace Atlas

迹查是一个在本机 Docker 中运行的**中文个人数字足迹自查工作台**。输入以前用过的网名、公开主页或作品链接，就能看到 Sherlock、Aliens Eye 和 Maigret 正在查哪些站点，以及每一条命中的依据。确认哪些账号属于自己后，可以把公开发言、B 站投稿和 Gitee 项目放到同一条时间线上，再从关系图谱点回原文。

<p><img src="docs/screenshots/01-observatory.png" alt="观测台总览，展示三条引擎轨道、真实回执进度、并行站点和日志入口" width="100%"></p>

**用途说明**　项目用于本人自查，不用于「开盒」。同名主页需要自己核对。如果想知道曾在哪些平台注册，可以导入自己收到的注册邮件，或录入手机号的官方查询回执。公开网页查询无法覆盖网站的私有注册记录。下面的截图均使用虚构账号和本地演示记录。

[快速开始](#quick-start) · [查询模式](#search-modes) · [读懂完整日志](#logs) · [整理个人档案](#dossier) · [核对手机号、QQ 和邮箱](#contacts) · [可选 AI 摘要](#ai-summary) · [数据与 Docker 管理](#docker-management) · [接口与导出](#api-and-exports) · [常见问题](#faq) · [上游与开发](#upstream)

<a name="quick-start"></a>

## 快速开始

需要 Docker Desktop（Windows / macOS）或带 Compose 插件的 Linux Docker Engine。在终端运行 `docker compose version` 能看到版本号，就可以继续。首次构建会下载基础镜像和三个 Python 工具包。查询时容器需要访问公开网站。前端的字体、图形和脚本随镜像分发。

1. 下载仓库 ZIP 并解压，或用 Git 克隆到本机。
2. 在包含 **compose.yaml** 的目录打开终端。Windows 用户可以在资源管理器地址栏输入 **powershell** 回车。
3. 启动应用并查看容器状态。

   ~~~sh
   docker compose up -d --build
   docker compose ps
   ~~~

4. 在浏览器打开 [本机观测台](http://127.0.0.1:8787)。首次使用空数据卷时，任务历史为空。点右上角 **Docker 本机** 可以查看三个工具的版本和在线状态。
5. 点 **新建查询**。先填一个自己的网名，在「其他用过的网名」里每行填一个旧昵称。知道哪个公开主页属于自己时，把完整 HTTPS 地址填到「确认属于我的主页」。
6. 第一次可以选 **中文优先**，想快速验证网络和输入时选 **指定站点** 并填 GitHub 或 Gitee。保留三个工具的勾选后点 **开始查询**。
7. 页面关闭后 Docker 会继续工作。重新打开 **任务历史** 可找到同一任务，或把浏览器地址收藏起来。

<p><img src="docs/screenshots/07-new-query.png" alt="新建查询表单，支持主输入、多个旧网名、本人确认的主页及三个引擎" width="425"></p>

### 可以从什么开始

| 你记得的信息 | 怎样使用 | 会得到什么 |
| --- | --- | --- |
| 常用 ID、中文昵称、旧网名 | 起点填一个，其他网名分行填写 | 三个工具分别针对每个网名查询，日志保留每轮输入 |
| QQ、手机号或邮箱 | 展开「手机号、QQ 和邮箱」填写，也可以在已有任务的 **注册线索** 中补充 | 原值保存在本机数据卷。QQ 可查公开空间，三类线索会与本人作品中明确披露的联系字段比对，邮箱可匹配本人导入的邮件 |
| 本人公开主页 | 把主页作为起点，再填写本人确认的主页 | 从公开网址、页面自述或明确的账号字段识别网名。可勾选跟进主页的自述链接 |
| GitHub 仓库、议题、合并请求、议题评论 | 将完整网址粘贴到起点 | 仓库读取所有者字段。议题、合并请求和带 issuecomment 锚点的评论读取相应的作者字段 |
| V2EX 主题、B 站 BV 视频或个人空间、贴吧用户主页 | 将作品或用户主页链接粘贴到起点 | 读取可用的主题作者、投稿者 UID 或主页网名。数字 UID 只在对应平台具有明确含义 |
| 一篇自己的旧帖子、公开自述或其他资料 | 在个人档案点 **补充证据**，填标题、来源链接、可选日期和摘录 | 进入本人的证据清单与时间线，可点回原文 |
| 引擎发现了新网名或链接 | 从日志的「关联线索」或思维导图的「关联线索」打开记录，点 **以此线索新建查询** | 新任务保留父任务和来源日志编号，仍由本人判断是否属于自己 |

同名账号的简介可能提到其他人。自动跟进限于指定的起始主页及可追溯的公开自述链接。候选主页上的线索保留来源，供本人决定是否继续。文件、学校名、电话号码等任意文本不能直接解析成某个人的所有账号。

<a name="search-modes"></a>

## 查询模式

| 模式 | 选站方法 | 适用场景 |
| --- | --- | --- |
| 中文优先 | 按目录里的真实域名、中文平台别名及 .cn / .hk / .tw 后缀选择 | 先找中文社区里可能用过的账号 |
| 常用社区 | 中文平台加 GitHub、GitLab、Codeberg、PyPI、Reddit 等常见社区 | 先看主要平台，核验网络表现 |
| 指定站点 | 可填写目录名称、域名和有映射的中文平台名 | 排查一个站或验证某个旧账号 |
| 完整目录 | 每个引擎的可用公开用户名目录，中文平台优先派发 | 接受长时间运行，希望扩大覆盖 |
| 仅重试异常站点 | 任务结束后在 **Docker 本机** 选择。按原来的引擎、网名和站点建立新任务 | 临时断网、超时或服务故障后的复查 |

这组固定版本的镜像中，Sherlock 有 **434** 个可用目录项，Aliens Eye 有 **7,710** 个，Maigret 有 **10,298** 个。一次双网名完整查询的初始计划为 **36,884** 次工具检查。不同引擎可能共用目录来源，一个网站也可能含多个子站或端点。原始回执保留引擎与轮次，账号页按规范化网址合并。

本版中文优先模式中，每个网名分别匹配 **1 / 83 / 85** 个目录项（Sherlock / Aliens Eye / Maigret）。Sherlock 在这份目录中匹配到 Gitee。平台公开 API 复核另行显示，B 站视频作者解析等功能也独立于三个引擎的目录。

<a name="logs"></a>

## 读懂完整日志

<p><img src="docs/screenshots/03-log.png" alt="逐站日志，可搜索网名、站点、域名、判定依据并按事件和引擎过滤" width="100%"></p>

- **派发** 表示某个站点进入本批队列。**开始处理** 表示 Aliens Eye 或 Maigret 的处理器已经取出站点。Sherlock 在提交该站点的请求时记录开始。
- **处理中** 统计从开始记录到最终判定回调之间的站点，包括请求、等待、页面分析和判定。Sherlock 的 HTTP 响应可能已经返回，判定回调随后到达。批内排队数另外列出。
- **站点回执**分为命中、可能、未匹配、异常和跳过。这五类才计入进度。工具输出、派发、开始、阶段和关联线索均可检索，浏览器每页 15 条，导出包含整个任务。
- 点引擎卡右侧箭头看完整的活动站点与排队名单、当前网名、本轮分母、CPU 和内存。CPU 的 100% 对应一个逻辑核。点轨道或引擎名称可以聚焦一个工具。
- 点任意日志行可查看事件编号、北京时间、回报站点、原始判定、已提供的 HTTP 状态、耗时、置信度及说明。不同工具提供的字段不同。没有返回的指标显示为未提供。
- 点日志上方的 **自动更新**，按钮会变成 **已暂停更新**。当前列表停在原处，后台继续查询。停止某一个引擎在该引擎详情里操作，停止整个任务在 **Docker 本机** 里操作。中断或取消后可点 **从断点续查**，已提交的最终回执会复用。进入队列但没有最终判定的站点会重新派发。
- 后台采集的是工具交给面板的完整事件流及子进程实际输出的控制台行。旧版本历史任务仍可打开。升级前没有记录的开始事件和控制台行无法从已有进度条还原。

<p><img src="docs/screenshots/02-engine.png" alt="Aliens Eye 详情，区分处理中的站点与批内等待站点" width="425"></p>

### 命中后怎样判断

| 看到的记录 | 能支持的结论 | 后续操作 |
| --- | --- | --- |
| 两个工具命中同一网址 | 两条检测回执支持同一候选网页 | 查看页面内容和工具依据，识别目录规则重叠 |
| Gitee、GitLab 或贴吧返回精确网名字段 | 该平台存在对应的公开账号记录 | 确认头像、资料、历史作品是否属于自己 |
| 新浪博客返回个人页标题 | 该公开地址可读，标题可作为核对线索 | 有同名者时保留待核 |
| 微博跳转到访客验证页，HTTP 为 200 | 取得了验证页面 | 查看附加复核，保留原始工具回执 |
| 未匹配、异常、跳过 | 工具没识别到公开页、请求失败，或网名格式不兼容 | 可用准确主页、平台 UID 或仅重试异常站点 |

<a name="dossier"></a>

## 整理个人档案

<p><img src="docs/screenshots/08-dossier.png" alt="个人档案，显示已确认账号、作品主题与可核对的证据编号" width="100%"></p>

1. 打开 **账号复核**，按命中候选、弱信号、访客验证页或已排除筛选。点候选网页和原始回执，核实后再点 **这是我的账号**。归属判断可以撤销。
2. 点 **刷新公开来源**。已确认的 GitHub 主页可读取账户创建日期、自有项目、派生仓库、公开事件、本人署名的议题与合并请求。日历采用来源记录的日期。Gitee 和 GitLab 的本人主页可读取公开项目首页，V2EX 可读取接口返回的公开主题。
3. **画像摘要**和**账号复核**首先展示跨平台发现。面板从本人 GitHub 公开目录的自有仓库中读取最多 80 份 README。指向同名 Gitee 项目的明确镜像链接、作者栏中与本人 GitHub 同列的 B 站空间各自形成一条带原文的依据。公开账号存在、作品关联、本人确认分别显示。点 **排除这个账号** 即可从画像移除其作品。
   - **B 站**按空间 UID 核对投稿作者。时间线保留标题、北京时间发布日期、BV 原文和公开接口来源。投稿列表访问失败时面板会记录失败页，并读取空间公开的合集和视频列表，逐条核对投稿人。有已知视频链接时，点 **补充证据 → 核对 B 站投稿作者**。同一 BV 在多个列表出现只收录一次，注明转载的资料保留来源说明。
   - **Gitee**展示公开目录的仓库数、与 GitHub 同名的作品数，以及可点开的镜像原文。同名镜像在作品主题里合并统计。时间线仍保留两个平台各自的来源。
   - **GitLab、贴吧**公开接口可帮助核对同名账号。用户可以逐条认领。项目简介、视频题目或校园题材可归纳成作品主题。就读或毕业学校只收录明确的本人自述与来源。
4. **思维导图**把本人主页、公开作品、活动与发言、主题、自述和线索分组。**关系图谱**把本人确认的主页连到活动与作品，用虚线连接网名和同名候选。每组显示六个末端节点，可翻组、展开来源或导出完整节点与边。手机使用可点开的分支列表。
5. **足迹时间线**按日期排列，可按公开项目、发言、活动等筛选，所有项目都能点回来源。GitHub 近期活动接口最多包含近 30 天的 300 条事件。作者搜索另外读取本人发布的公开议题、合并请求（各最多 300 条），可以补充更久以前的记录。仓库读取上限为 1,000 个。[GitHub 事件接口](https://docs.github.com/en/rest/activity/events)
6. 点 **导出报告**得到一份可离线打开的 HTML，含作品回顾、可展开的关系树、时间线、账号复核和覆盖明细。还可以从 **Docker 本机** 导出 Markdown、图谱 JSON 或完整日志。

<p><img src="docs/screenshots/04-mindmap.png" alt="个人足迹思维导图，作品分支可以按组展开并点击证据" width="100%"></p>
<p><img src="docs/screenshots/05-graph.png" alt="关系图谱，实线连接本人主页与作品，虚线连接网名候选" width="100%"></p>
<p><img src="docs/screenshots/06-timeline.png" alt="公开发言时间线，每条记录可以跳转到原始来源" width="100%"></p>

<a name="contacts"></a>

## 核对手机号、QQ 和邮箱

1. 打开已有任务的 **注册线索 → 补充线索**，填写自己用过的联系方式。可以只填 QQ，面板会生成待核对的数字 QQ 邮箱；如果实际使用英文别名邮箱，请直接填写该地址。有联系方式但忘记网名时，新建查询可将起点留空。
2. 点开「我的联系方式」中的任一条。可以看到作者联系区的精确匹配、普通提及、群组字段、成功读取的资料数量，以及公开入口的访问状态。手机号和邮箱在本机与已有公开文本比对。QQ 仅在读取腾讯空间时送往对应官方站点。联系线索不会作为网名发给三套目录。
3. 找历史注册平台时，在**自己的邮箱**里搜索「注册成功」「激活账号」「verify your email」等词。使用邮箱或邮件客户端的保存邮件功能导出原始 **.eml** 文件。在 **导入 .eml 注册邮件** 里选择文件或拖入，可多选，每封最多 1 MiB。面板优先对照投递地址，其次对照收件人，区分注册成功与激活邀请。验证码、重置密码通知和普通营销邮件会显示为跳过。重复文件只记一次。
4. 手机号可以使用工信部的 **互联网账号一证通查**。本人从官方办理入口完成身份核验，收到结果后在 **录入一证通查回执** 选择手机号，填写平台、账号数量和回执日期。页面标明「本人抄录」，同一日期与平台可以更正。具体覆盖以办理页为准。[工信部官方办理说明](https://zjca.miit.gov.cn/ztzl/ffzldxwlzp/art/2026/art_95546dc074684a46a263ec827938f924.html)
5. 联系方式默认遮盖。邮件在本机容器内解析，仅保存服务域名、日期、证据类型和去重指纹；不保存邮件正文、验证码或附件。导出的 HTML、Markdown 和图谱提供遮盖后的线索、来源和匹配结果。要移除时点开线索，选择 **移除这条线索**。
6. **公开来源核对日志**给出最近一次读取每个来源的时间与状态。远端暂时拒绝访问时，旧回执保留原时间。多个任务各自建立了同一 B 站空间的归属依据时，可沿用本机此前对该 UID 和 BV 核实过的公开投稿。

<p><img src="docs/screenshots/09-registration.png" alt="虚构账号的注册线索工作台，显示联系字段核验、邮件凭据与官方回执入口" width="100%"></p>

<a name="ai-summary"></a>

## 可选 AI 摘要

本地主题归类、时间线和图谱可直接使用。启用兼容网关后，点击 **生成 AI 摘要**会按平台和类型抽取最多 36 条公开作品。项目取标题、简短描述和标签，视频与发言取标题和标签，每条附平台与本地证据编号。服务端在发送前过滤联系字段。个人联系方式、注册邮件、官方回执和未归属候选保留在本机。每条模型结论必须引用本次交给它的编号。

1. 在仓库**外**创建只含密钥的一行文本文件，例如 Windows 的用户私有目录下的 ai.key。限制文件读取权限。
2. 在终端设置网关地址、密钥文件路径和文本模型名。地址应以 HTTPS 开头，示例仅为占位。省略模型名时，面板从 models 接口自动选择文本模型。
3. 用附加 Compose 配置重新创建面板。密钥文件会作为只读 secret 只挂到 panel 服务。查询引擎无需取得它。

~~~powershell
$env:PANEL_AI_BASE_URL = 'https://gateway.example/v1'
$env:PANEL_AI_KEY_PATH = 'C:/Users/your-name/private/ai.key'
$env:PANEL_AI_MODEL = 'your-text-model'
docker compose -f compose.yaml -f compose.ai.yaml up -d --build
~~~

在 Linux / macOS 中用 export 设置同名变量，并把密钥路径换成绝对路径。希望重启后仍保留配置时，可在被 Git 忽略的 .env 中保存这三个配置项和组合文件路径。Windows 使用 **COMPOSE_FILE=compose.yaml;compose.ai.yaml**，Linux / macOS 使用 **COMPOSE_FILE=compose.yaml:compose.ai.yaml**。之后直接运行 docker compose up -d。密钥正文只保存在仓库外的那个文件。网关失败时会显示 HTTP 状态或错误类型，本地证据仍然可读。

<a name="docker-management"></a>

## 数据与 Docker 管理

| 服务 | 固定版本 / 职责 | 内存上限 | 默认设置 |
| --- | --- | ---: | ---: |
| panel | Python 3.12 标准库 Web 服务、SQLite、公开资料与可选 AI | 384 MiB | 仅绑定本机 8787 |
| sherlock | sherlock-project 0.16.2 | 1 GiB | 每批 12 项 |
| aliens | aliens-eye[correlate] 2.12.0 | 2 GiB | 12 个站点处理器 |
| maigret | maigret 0.6.7 | 2 GiB | 12 个站点处理器 |

四个容器的内存上限合计 **5.375 GiB**。内存按需占用，运行 `docker stats --no-stream` 可以查看各容器当时的实际用量。三个引擎可以同时查询，每个引擎按网名分轮处理当前任务，后续任务在该引擎的队列里等待。应用无需额外部署搜索数据库、图数据库或本地大模型。

~~~sh
docker compose ps
docker compose logs --tail 60
docker compose stop
docker compose start
~~~

任务、证据和复核结果写入命名卷 **footprint-panel_history** 中的 **panel.sqlite3**。关网页、停止容器或正常重建镜像会保留命名卷。在稳定的本机网络上，可以在 .env 中设置 ALIENS_CONNECTIONS、MAIGRET_CONNECTIONS 或 SHERLOCK_CONNECTIONS（范围 1–32）。Sherlock 单批的原生线程池最多 20 个。修改后重新创建相应工具，并在未完成的原任务上点 **从断点续查**。网关拦截、限流或超时多时，先减少并发，再比较相同站点的回执。

**一致性备份**可以在运行期间使用 SQLite 的在线备份接口。从项目目录运行以下两行，把所得 history-backup.sqlite3 保存在个人目录。数据库包含完整的个人查询历史。

~~~sh
docker compose exec -T panel python -c "import sqlite3; a=sqlite3.connect('/data/panel.sqlite3'); b=sqlite3.connect('/tmp/history-backup.sqlite3'); a.backup(b); b.close(); a.close()"
docker compose cp panel:/tmp/history-backup.sqlite3 ./history-backup.sqlite3
~~~

<a name="api-and-exports"></a>

## 接口与导出

所有写请求使用 JSON，附加请求头 `X-Panel-Request: 1`。服务要求本机 Host，带 Origin 时校验同源。使用 Windows PowerShell 发送中文时，将 JSON 显式编码为 UTF-8 字节。

~~~powershell
$panel = 'http://127.0.0.1:8787'
$headers = @{ 'X-Panel-Request' = '1' }
$body = @{
    input = 'orbit_notes'
    aliases = @('星图手记')
    engines = @('sherlock', 'aliens', 'maigret')
    scope = 'site'
    site = 'Gitee'
    follow = $false
} | ConvertTo-Json
$job = Invoke-RestMethod "$panel/api/jobs" -Method Post -Headers $headers -ContentType 'application/json' -Body ([Text.Encoding]::UTF8.GetBytes($body))
Invoke-RestMethod "$panel/api/jobs/$($job.id)/events?limit=10"
~~~

| 方法 | 路径 | 返回 / 操作 |
| --- | --- | --- |
| GET | `/api/health` | 工具在线状态、资源、AI 是否配置 |
| GET / POST | `/api/jobs` | 按时间分页的历史 / 新建任务 |
| GET | `/api/jobs/{id}` | 实时计划、计数、当前批和处理中站点 |
| GET | `/api/jobs/{id}/events` | 完整日志。`engine`、`status`、`q`、`before`、`limit` 可组合。`before` 填上一页末尾编号，`limit` 为 1–250 |
| POST | `/api/jobs/{id}/stop`<br>`/api/jobs/{id}/resume` | 停止任务或从保存的回执继续。传 `{}` 操作整个任务，传 `engine` 字段可指定引擎 |
| GET | `/api/jobs/{id}/report`<br>`/api/jobs/{id}/report.html`<br>`/api/jobs/{id}/report.md`<br>`/api/jobs/{id}/graph.json` | 分别返回结构化档案、离线 HTML、Markdown 和完整图谱 |
| POST | `/api/jobs/{id}/review` | `url` 和 `state`，可选状态为 `owned`、`candidate` 或 `excluded` |
| POST | `/api/jobs/{id}/evidence` | `kind`、`title`、`url`，可选 `summary`、`date`。手动证据支持 `post`、`link`、`school`、`note` |
| POST | `/api/jobs/{id}/contacts` | `contacts` 数组中每项使用 `kind`（`phone`、`qq`、`email`）与 `value`。QQ 可带 `derive_email`。传 `remove`（本任务线索编号）可移除 |
| POST | `/api/jobs/{id}/mail` | `eml` 为原始邮件的 Base64 编码 |
| POST | `/api/jobs/{id}/official` | 官方回执使用 `contact`、`service`、`count`、`date`，不含证件号码 |
| POST | `/api/jobs/{id}/videos` | `urls` 为最多 12 条 B 站视频网址。返回已核作者数、同合集已核条目数、其他作者数和无法读取数 |
| POST | `/api/jobs/{id}/sources`<br>`/api/jobs/{id}/ai` | 刷新公开来源 / 生成带证据编号的摘要。请求体可用 `{}` |
| GET | `/api/jobs/{id}/export.json`<br>`/api/jobs/{id}/export.csv` | 全部任务日志。CSV 使用 UTF-8 BOM，可用 Excel 打开 |

<a name="faq"></a>

## 常见问题

**百分比为什么变动？** 工具分别加载可用目录并登记所有已知网名的计划，开始时分母可能还在增加。启用跟进后，新发现的本人公开别名也会增加计划。未知、未访问和超时都有独立记录。

**能查到微信、小红书、抖音的所有注册信息吗？** 能力取决于平台是否有可公开读取的个人页、目录里是否支持相应 ID，以及访问时是否需要登录。比如 B 站空间通常用 UID，显示昵称无法替代 UID。自己留存的作品网址可以作为补充证据。

**为什么几个工具都说有账号，我却不认识它？** 它们可能用了相同的公开规则、命中了同一个同名者，或者读到了平台对所有访客展示的页面。展开回执、平台附加核验和公开网页，再作归属判断。

**为什么查不到自己的历史发言？** GitHub 公开事件有时间窗口。已删除或设为私密的内容、需要登录的站点和只公开少量分页的接口都会降低覆盖。记得原文网址时可在 **补充证据** 里加入。AI 建立在现有证据之上。

**中文网名返回空结果怎么办？** 先区分公开昵称与账号 ID。在本人主页看到数字 UID 或公开链接时直接用它；指定一个站点检查原始回执，再逐步扩大查询。

**界面打不开或领不到任务怎么办？** 在项目目录运行 docker compose ps 与 docker compose logs --tail 60，检查 panel 健康状态和各引擎是否在线。电脑休眠、Docker Desktop 停止或端口被占用时面板会断开。应用监听 127.0.0.1。恢复容器后从任务历史进入，可续查中断的工具。旧界面也可从 [经典控制台](http://127.0.0.1:8787/classic) 打开。

<a name="upstream"></a>

## 上游与开发

- [Sherlock](https://github.com/sherlock-project/sherlock) 提供公开用户名查询与维护中的站点规则。
- [Aliens Eye](https://github.com/arxhr007/Aliens_eye) 提供扩展站点目录、逐站判定、主页解析与公开线索比对。
- [Maigret](https://github.com/soxoj/maigret) 提供启用的用户名目录、站点解析与公开关联线索。
- 字体授权文件保存在 [docs/fonts](docs/fonts)。页面使用本地 Canvas、SVG 和原生浏览器组件。没有前端包管理器或 CDN 运行时依赖。
- 后端单元回归可在项目根目录运行 **python -B -m unittest discover -s tests -v**。实际站点可用性、公开资料和 AI 网关响应应在部署后的本机环境中复核。

