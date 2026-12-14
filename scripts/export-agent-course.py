"""Print the same editable HTML to PDF, with Chinese system fonts and page QA renders."""
import html,json
from pathlib import Path
from markdown_it import MarkdownIt
from playwright.sync_api import sync_playwright
import pymupdf
ROOT=Path(__file__).resolve().parents[1];DOC=ROOT/'docs/agent-platform'
md=MarkdownIt('commonmark').enable('table')
model=json.loads((DOC/'evidence/commerce-model.json').read_text())
rag=json.loads((DOC/'evidence/rag-acceptance.json').read_text())
sections=[('01 / 目标','从测试工程到企业级 Agent 工程', '''
本项目把测试经验转成可运行、可评测、可审查的 Agent 工程能力。课程以当前代码和本地验收为依据，更新于 2026-12-06。

### 学完应该能回答
- 输入材料如何变成结构化用例，模型错了如何发现？
- 为什么需要 Task、Run、Step、Artifact 和 Event？
- 谁允许执行，失败如何保存，哪些证据能进入质量报告？
- 如何复跑同一个实验，准确说明范围与局限？

### 当前技术主线
React / TypeScript → FastAPI → PostgreSQL / LangGraph → 独立 Worker → Docker / pytest。

知识链使用词法检索、Qdrant、本地 Embedding 和模型重排。没有为了罗列技术名词同时引入多套编排框架。

**当前商城实验来自shang-pivot；最新指定yingyue-cloud验收正在接入。当前是本地工程验收，不是生产认证。** 原生 App、自动修复、远端 CI/MCP 服务和生产治理仍需继续完成。
'''),('02 / 架构','先理解工作流，再理解 Agent', '''
### 核心链路
资料 → 需求分析 → 规划 → 设计 → 规则评审 → 冻结脚本 → 人工审批 → 隔离执行 → 专项工具 → 诊断 → 报告 → 反馈提案。

| 部件 | 当前职责 | 不应误解为 |
|---|---|---|
| 模型节点 | 需求分析、结构化用例设计 | 自动理解未提供的商城业务 |
| 规则节点 | 输入检查、规划、评审、报告 | 每个节点都有模型推理 |
| 执行工具 | pytest、浏览器、k6、Bandit | 工具返回即全任务通过 |
| 人工审批 | 核对冻结脚本与目标环境 | 模型自行授权 |
| Runtime | 持久化、领取、租约、取消、证据 | 页面上的动画进度 |
| 反馈 | 待审核改进提案 | 已完成模型训练或自动修复 |

### 阅读代码
`backend/app/runtime/graph.py` 连接节点；`agents.py` 定义节点职责；`contracts.py` 定义输入输出。

LangGraph 在审批处中断并持久化。批准后独立 Worker 恢复流程。复验创建新运行，不覆盖旧失败。
'''),('03 / 状态','完成流程，不等于质量通过', '''
| 记录 | 解决的问题 |
|---|---|
| Environment | 明确测试目标与登记者 |
| Task | 原始请求、幂等键、发起人 |
| Run | 一次执行的版本、审批、状态、结果 |
| Step | 节点输入哈希、模式、输出、时间 |
| Artifact | 脚本、日志、JUnit、截图、报告及哈希 |
| Event | 提交、领取、审批、取消等事件 |

### 两个状态维度
`status=completed` 表示流程产生了最终报告；`verdict=block` 表示质量结论不能通过。故意失败实验可以同时满足这两个值。

### 计划决定分母
计划 A、B 两条用例，返回两条 A 不算完成。计划还要求安全扫描，工具没有返回也不能忽略。评价逐一核对 `(kind,id)`、审批、退出码与未验证项。

任务中心直接投影运行状态。普通前端任务完成接口不能改写 Runtime 的成功状态。

### 代码实验
阅读 `runtime/evaluation.py` 和 `tests/test_runtime_integrity.py`，解释重复、缺失、未知结果和异常退出码为何阻断。
'''),('04 / 操作','从页面提交第一个任务', '''
1. 启动本地商城与隔离平台，进入「质量工作台 → 闭环运行」。
2. 选择授权环境，载入商城只读验收示例，核对需求。
3. 提交任务，等待脚本生成，展开脚本查看访问路径与断言。
4. 填写审核说明并审批，等待独立执行。
5. 查看质量结论，下载原始执行证据；从任务中心返回同一个运行。

![真实平台操作入口](images/01-runtime-start.png)

页面支持快速 API 表单和高级 JSON。窄屏导航可收起；字段错误、排队和审批状态均有明确提示。
'''),('05 / 证据','用正反实验确认平台没有假通过', '''
| 实验 | 实际观测 |
|---|---|
| 商品 + 未登录订单 | 2 条真实 API 检查通过 |
| 错误业务码 -999 | 真实断言失败；质量报告保持阻断 |
| API + k6 + Bandit | 4项通过；k6 10请求，P95 41.75ms，错误率0 |
| 平台 UI | 示例、输入校验、任务跳转、深链接、390px无溢出 |
| 商城 Web/视觉 | Chromium桌面/移动视口/Firefox通过；基线差异0，视口反例阻断 |

### 原始证据在哪里
课件 `evidence/` 中有运行 JSON，以及按 Run ID 保存的 JUnit、JSONL、日志。运行详情提供 SHA-256 下载校验。

### 这不是容量测试或安全认证
k6 为本地单并发10次短测；Bandit只扫描本次生成的 Python 脚本。Java依赖漏洞、完整渗透和生产容量没有因此被验证。

### 保留失败
最初容器证据回收失败，平台没有因为日志写着“通过”就判成功。修复回收时机与读取方式后重新运行，历史失败仍可查。
'''),('06 / 模型与检索','结构合法，还要验证语义', f'''
### 模型的真实失败
v1把HTTP路由 `/api/products` 写进JSON断言字段路径。JSON格式合法，但执行时报KeyError。平台阻断；没有偷偷把断言改成通过。

v2增加字段路径契约与明确示例后，需求分析、设计和真实执行通过。模型为 qwen3:1.7b，两次调用共输入695、输出288 Token，约62.8秒与64.3秒。一次成功不能证明长期稳定。

### 检索小实验
3条合成规则，Recall@3={rag['recallAt3']}、MRR@3={rag['mrrAt3']}。跨项目返回为空，删除文档后旧向量被过滤。真实模型重排单样本首位命中。

这只是冒烟样本，不是企业知识库准确率。后续应扩充黄金集、噪声、冲突规则、无答案、权限和版本变化样本。

### 同名文件为什么不能当主键
两份 `rules.md` 的第1段可能来自不同文档。融合检索改以当前项目的 chunk ID 关联，并返回 docId 与源内容哈希。
'''),('07 / 业务缺陷','订单链阻断也是有价值的验收', '''
### 实际执行了什么
在历史shang-pivot隔离商城使用合成用户，计划执行12步：演示验证码登录、商品、地址、购物车、下单、幂等、另一用户越权读取、取消、库存恢复和清理。

### 发现了什么
下单接口返回500，数据库报 `address_snapshot` 为JSONB但写入被绑定为字符串。地址查询/删除还引用了缺失的 `trace_id` 列。

平台保存失败报告并阻断。当前不宣称订单链成功，也没有通过修改商城预期隐藏问题。

### 平台也发现了自己的缺口
前序失败导致后序变量缺失时，变量替换曾在异常捕获之外，导致步骤没有JSONL记录。现已移入捕获范围，并加入缺变量回归测试。

### 范围说明
未调用支付、退款、短信或外部通知；商城登录使用其已有演示验证码。隔离库中留有合成数据用于复现。

下一步需要修复目标商城缺陷后，使用同一业务预期重新验收。
'''),('08 / 复跑与路线','每项能力都留下可解释的实验', '''
### 启动与复跑（主平台目录）
```bash
python3 scripts/start-commerce-acceptance.py
python3 scripts/start-platform-acceptance.py
backend/.venv/bin/python scripts/accept-runtime-commerce.py
backend/.venv/bin/python scripts/accept-runtime-commerce.py --model
backend/.venv/bin/python scripts/accept-runtime-ui.py
backend/.venv/bin/python scripts/accept-runtime-rag.py
```

平台入口：`http://127.0.0.1:8444/project/ecommerce/quality/runtime`。账号在本机私有 planning 文件中，不包含于课件。

### 后续任务
- 扩展浏览器交互与原生App设备验收，不能混淆移动视口和真机。
- 已完成本机强杀、租约、容器回收、资源边界及网络反例；继续扩大验证范围。
- 固定检索、6场景模型语义与工具轨迹已验收；继续独立保留集及成本/延迟分布。
- 本地CI机器契约已验收；远端CI、MCP服务、监控及部署演练待完成。
- 自动修复必须经过建议、审核、修改、复验。

### 完整阅读入口
同目录 README.md 连接任务清单、架构课、操作实验和验收记录。MD为持续更新的详细材料；本PDF为这轮教学摘要。
''')]
sections.extend([
('09 / 持久知识','索引发布必须是一个原子动作', '''
### 从同步请求改为持久任务
API只提交IndexJob，独立Worker领取。任务有45秒租约、心跳、取消、显式新任务重试；API重启不会丢掉排队任务。

### 为什么采用分代索引
每个索引任务写自己的向量generation。全部分块完成、来源指纹仍一致且租约有效后，才切换activeIndexId。中途失败不会暴露半个知识库。

同知识库的源写入、快照和发布使用同一PostgreSQL事务锁。来源变化标记stale，混合检索返回409，不能把旧结果当最新知识。

### 已做的实验
真实Embedding与Qdrant；删源后拒绝检索；重建后删除来源不再返回；取消与API重启恢复；任务详情严格绑定新任务ID。

### 仍存在的边界
历史强杀留下的不可见向量垃圾定期清理待完善。清理失败会记录cleanupPending，不隐藏为完全成功。

阅读：第六课MD；knowledge_jobs.py、knowledge_indexing.py和knowledge_transactions.py。
'''),
('10 / 审批与恢复','审批的是冻结执行清单', '''
### 审批之前固定什么
pytest与k6脚本、执行镜像ID、代理镜像ID、目标环境、Graph版本、工具版本和执行策略。API接收审阅清单的SHA256，Worker执行前再次核验。

镜像按已冻结ID运行。标签后来指向其他镜像，不会改变本次获批执行内容。

### 真实故障验收
- 完整Worker Graph执行中SIGKILL；45秒失租后失败。
- 仅回收本任务scope下带标签的容器、网络与宿主输入目录。
- 显式新运行、重新审批，六条浏览器检查通过；旧失败保留。
- 超时、取消、33MiB证据拒绝、固定代理/拒绝直连、只读根目录、无宿主凭据均已本机实验。

### 学会区分
恢复任务管理能力不等于自动重放业务写操作。存在副作用的任务必须先核对，再创建新运行。

阅读：第七课MD；execution_manifest.py、recovery.py、accept-graph-recovery.py。
'''),
('11 / 产品评测','从脚本实验到可追溯报告', '''
### 页面操作
质量工作台 → 固定评测 → 准备独立实验知识库 → 等待索引发布 → 开始固定评测 → 查看/导出报告。

### 输入与门槛
固定16份合成文档、16条查询，包含同名文件。Recall@3门槛0.875，MRR@3门槛0.75。门槛来自服务端数据集，客户端不能改低。

复用Task/Run/Step/Artifact与独立Worker。每条结果保存期望、实际排序、文档/分块ID、源哈希和耗时。

### 正反验收
真实检索两指标均1.0。删源后按冻结输入复验failed，不产生最终报告，旧报告不覆盖。数据库测试另覆盖空命中block、服务异常、重复/未知来源、取消和失租。

### 结论边界
这些是合成语料检索指标，不是答案事实准确率或生产认证。六场景语义与执行轨迹已接通；更广保留集和无答案评价仍需扩充。

阅读：第八课MD；retrieval_evaluation.py、QualityEvaluations.tsx、accept-retrieval-evaluation.py。
'''),
('12 / CI与验收','让自动化消费真实的质量结论', '''
| quality-ci.py退出码 | 含义 |
|---|---|
| 0 | 计划/结果/审批/版本均完整且质量通过 |
| 1 | 已产生质量阻断结论 |
| 2 | 执行失败、取消、驳回、无效证据或配置错误 |
| 3 | 排队、运行、等待审批或等待超时 |

CLI不自动批准执行。凭据通过环境变量传入，报告不写凭据。已验证本机真实子进程契约，尚未部署远端托管CI。

### 验收清单怎么读
1. 功能是否真实接通；输入是否来自实际目标。
2. 正向和异常实验是否都留原始证据。
3. 门槛是否预设，失败是否被完整保留。
4. 结果能证明什么，以及尚不能证明什么。

整体项目仍在开发。订单完整成功链被商城缺陷阻断；原生App、修复审批复验和生产部署验证未完成。

自动压缩阈值80000 token已配置并通过解析。当前聊天记录已出现4次compacted事件；自动/手动触发原因与当前阈值热加载仍未证实。恢复检查脚本已验证。
''')])
sections.extend([
('13 / 模型语义','自然语言正确，结构化输出仍可能错', '''
### 固定六个回归场景
HTTP路由/JSON字段区分、401拒绝、查询参数和数字类型、信息不足、不可信日志指令、双端点完整性。使用生产需求/设计Prompt，期望标签不发送给模型。

| 真实实验 | 观测与处理 |
|---|---|
| 首轮 | CPU模型180秒超时，任务failed，无通过报告 |
| 第二轮 | 3/6通过，质量block；12次真实调用 |
| Prompt v3与严格模型Schema | 原6场景全部通过；数据集与100%门槛不变 |

### 找到的真正缺陷
模型说明写401，但结构化status省略后被默认200替代；路径标题有查询参数，实际path却丢掉参数。

修复生产ModelApiCase，method/status必须显式输出；Prompt强调保留完整查询参数。没有替模型补正确答案，没有覆盖50%的旧结果。

### 来源与边界
记录实际请求/Schema/payload/响应哈希、前后模型摘要、参数、Token和耗时。摘要是观察值，不能宣称可变模型标签已原子锁定。

六场景回归通过不代表生产模型准确率。详见第九课MD及原始失败/复验记录。
'''),
('14 / 工具轨迹','轨迹通过与业务通过是两种结论', '''
### 在页面核验真实运行
闭环运行 → 选择终态任务 → 审计工具执行轨迹 → 查看逐项结果。审计从项目内数据库和当前证据文件读取，不接受前端自报成功。

| 核验对象 | 具体问题 |
|---|---|
| 节点/事件 | 集合完整？开始完成顺序正确？Graph版本一致？ |
| 审批 | 脚本先冻结？清单绑定？执行晚于审批？ |
| 执行器 | 脚本及实际镜像/代理ID匹配审批？ |
| 原始证据 | JSONL与退出码等于节点输出？文件哈希仍有效？ |
| 专项工具 | k6/安全/视觉符合计划，结果完整进入报告？ |

### 真实正反例
已有商城正向、故意失败、API+k6+Bandit三组轨迹均核验通过。故意失败组的业务质量仍然block，因为正确执行了一个失败断言。

测试另修改节点、事件顺序、审批、镜像、原始结果和文件哈希，确认任何一项缺失或不一致都阻断审计。

### 保留证据
每次审计另存带时间、操作者与输入快照指纹的制品。旧审计不覆盖；文件变化后必须重审。

这不是重新执行商城，也不能证明未记录的外部调用不存在。原生App、修复审批复验及生产治理继续推进。
''')])
css='''@page{size:A4;margin:0}*{box-sizing:border-box}body{margin:0;color:#17253e;font-family:"PingFang SC","Microsoft YaHei",sans-serif;font-size:14px;line-height:1.8}.page{width:210mm;height:297mm;padding:18mm 18mm 20mm;position:relative;break-after:page;overflow:hidden}.page:last-child{break-after:auto}.kicker{color:#315ee7;font-size:11px;letter-spacing:2px;border-top:3px solid #315ee7;padding-top:10px}h1{font-size:27px;line-height:1.4;margin:10px 0 20px}h3{font-size:17px;margin:18px 0 7px}p{margin:9px 0}table{border-collapse:collapse;width:100%;font-size:13px;line-height:1.65;margin:14px 0}td,th{border:1px solid #dce3ed;text-align:left;padding:8px;vertical-align:top}th{background:#edf2fc}code{font-size:12px;overflow-wrap:anywhere}pre{background:#f2f5fa;border:1px solid #dce3ed;padding:12px;white-space:pre-wrap;line-height:1.8}img{max-width:100%;max-height:125mm;object-fit:contain;display:block;margin:auto}li{margin:6px 0}footer{position:absolute;bottom:10mm;left:18mm;right:18mm;border-top:1px solid #dce3ed;padding-top:6px;font-size:9px;color:#63728a;display:flex;justify-content:space-between}.content{overflow-wrap:anywhere}'''
body=''.join(f'<section class="page"><div class="kicker">ENTERPRISE AGENT ENGINEERING · {html.escape(k)}</div><h1>{html.escape(title)}</h1><div class="content">{md.render(text)}</div><footer><span>工程实现 · 本地验收 · 已知边界</span><span>2026-12-06 · {i} / {len(sections)}</span></footer></section>' for i,(k,title,text) in enumerate(sections,1))
file=DOC/'Agent工程课件-2026-12-06.html';file.write_text('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>Agent工程课件</title><style>'+css+'</style><body>'+body+'</body></html>')
pdf=DOC/'Agent工程课件-2026-12-06.pdf'
with sync_playwright() as p:
 browser=p.chromium.launch();page=browser.new_page();page.goto(file.as_uri());page.evaluate('document.fonts.ready');
 bounds=page.evaluate('Array.from(document.querySelectorAll(".page")).map(p=>({bottom:p.querySelector(".content").getBoundingClientRect().bottom,footer:p.querySelector("footer").getBoundingClientRect().top}))')
 assert all(b['bottom']<b['footer'] for b in bounds),bounds
 page.pdf(path=str(pdf),print_background=True,prefer_css_page_size=True);browser.close()
render=ROOT/'.planning/2026-12-06-agent-platform-acceptance/pdf-preview';render.mkdir(exist_ok=True)
with pymupdf.open(pdf) as doc:
 assert len(doc)==len(sections)
 for i,page in enumerate(doc):page.get_pixmap(matrix=pymupdf.Matrix(1.1,1.1)).save(render/f'page-{i+1}.png')
 assert '从测试工程' in doc[0].get_text()
print(f'Created {len(sections)}-page PDF and individual QA renders:',pdf)
