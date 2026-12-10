# Tasks

## 1. 类型与 API 层

- [x] 1.1 在 `src/api/types.ts` 定义：`ToolDef`（key/name/category/description/params[]/returns/supportsVariable/available/requires）、`ToolParam`、`ToolResult`、`ToolRecord`（含标签与掩码字段）、`VariableFunction`、`AiDraft`/`AiDsl`；验证：`pnpm exec tsc --noEmit` 通过
- [x] 1.2 新增 `src/api/data-tools.ts`：`catalog / execute / batchGenerate / records / recordDelete / variableFunctions CRUD / validate / debug / aiCompile / aiExecute / saveAsDataset / exportCsv / registerFunction`；统一走 `src/api/http`；验证：无直接 fetch

## 2. 后端：工具注册表与执行框架

- [x] 2.1 新增 `backend/app/data_tools/registry.py`：工具声明结构（key/name/category/params schema/returns/supportsVariable/requires）、注册装饰器、按分类索引、可用性探测（依赖缺失标记 `available=false` 并给出 `requires`）；验证：单测断言目录接口返回的工具数与分类一致
- [x] 2.2 新增 `backend/app/data_tools/executor.py`：统一入参校验（按 params schema）、统一出参结构、异常转可读错误、批量生成（1~1000 条，超限拒绝）、可选依赖缺失时返回「依赖 X 未安装」；验证：单测覆盖必填缺失、类型错误、超限、依赖缺失四类
- [x] 2.3 新增 `backend/app/routers/data_tools.py` 并注册：`GET /data-tools/catalog`、`POST /data-tools/execute`、`POST /data-tools/batch`、`GET/DELETE /data-tools/records`、`GET /data-tools/stats`；验证：`/docs` 可见，权限为 `project_scope`/`project_editor_scope`
- [x] 2.4 工具历史落库（工具名、分类、入参、出参、标签、创建人）与敏感字段掩码逻辑；验证：单测断言身份证/银行卡在列表中被掩码、详情中还原

## 3. 后端：83 个工具实现（按分类）

> 每个分类一个文件，单文件不超过 300 行；每个工具必须注册声明并至少有一条单测。

- [x] 3.1 测试数据 11 个：中文姓名、手机号、邮箱、地址、身份证号（含校验位）、公司名称、银行卡号（含 Luhn）、香港身份证号、营业执照号、经纬度、用户档案
- [x] 3.2 JSON 10 个：格式化、校验、对比（结构化差异）、JSONPath 查询、扁平化、路径枚举、JSON↔XML、JSON↔YAML
- [x] 3.3 字符 9 个：文本对比、正则测试、去空白换行、替换、转义/反转义、字数统计、大小写转换、字符串格式化
- [x] 3.4 编码 15 个：条码生成、二维码生成/解析、时间戳转换、进制转换、Unicode/ASCII 转换、颜色值转换、URL 编解码、JWT 解码、图片↔Base64（5MB 上限）、Base64 编解码
- [x] 3.5 随机 11 个：整数、浮点数、字符串、UUID、布尔、MAC、IP、日期、密码、颜色、序列数据
- [x] 3.6 加密 9 个：MD5、SHA1、SHA256、SHA512、哈希比对、AES 加解密、密码强度分析、随机盐
- [x] 3.7 Crontab 4 个：生成表达式、解析表达式、下次执行时间、校验
- [x] 3.8 Mock 14 个：字符串、数字、布尔、邮箱、手机号、日期、日期时间、姓名、地址、URL、UUID、IP、数组、对象
- [x] 3.9 额外时间函数 6 个（不进工具箱 UI，仅可被 `${}` 调用）：timestamp、timestamp_sec、datetime、date、time、date_offset
- [x] 3.10 工具注册总表校验测试：断言注册表恰好包含 83 个工具 + 6 个时间函数，且分类数量与 spec 一致；验证：`pytest backend/tests/test_data_tools_registry.py`

## 4. 后端：变量解析器

- [x] 4.1 新增 `backend/app/data_tools/variable_resolver.py`：解析 `${函数名(参数)}`，支持字面量参数（数字/字符串/布尔）、嵌套表达式、多表达式混合文本；解析顺序为 `${}` → `{{}}`；语法或求值失败时返回含位置信息的结构化错误；验证：单测覆盖正常、缺括号、未知函数、参数类型错、嵌套五类
- [x] 4.2 编译缓存：按表达式缓存编译结果的可调用对象，不缓存求值结果；验证：同一表达式两次求值结果不同但编译只发生一次（可用计数器断言）
- [x] 4.3 接入数据工厂造数模板：字段值支持 `${}`，按行求值，单行失败不阻断其余行并在任务结果中标注；验证：单测覆盖成功行与失败行混合
- [x] 4.4 接入 API 测试执行：请求头、查询参数、请求体、断言值在请求发出前求值；验证：单测断言同一请求内两次引用各自求值
- [x] 4.5 接入 UI/App 自动化步骤执行：输入值、断言值、等待条件求值；验证：单测覆盖输入值与断言值

## 5. 后端：自定义变量函数

- [x] 5.1 新增 `backend/app/data_tools/custom_functions.py`：创建/编辑/启停/删除；AST 白名单校验（禁止 Import/ImportFrom 白名单外模块、`open/eval/exec/compile/__import__`、属性名含 `__` 的访问）；保存前试运行一次；验证：单测覆盖合法保存、危险调用拒绝、语法错误拒绝
- [x] 5.2 调试接口：输入示例参数返回返回值或异常栈（栈信息裁剪路径前缀）；执行超时与输出长度上限；验证：单测覆盖超时与超长输出
- [x] 5.3 自定义函数并入变量函数目录，支持 `${函数名(参数)}` 调用；验证：注册后解析器可查到并可执行

## 6. 后端：AI 造数

- [x] 6.1 定义造数 DSL 结构与校验（root_type、字段 kind=tool/enum/template/literal/array、pick_from、group、unique、count≤10000、嵌套深度≤3）；工具参数枚举取自注册表，拦截 AI 自创参数名；验证：单测覆盖合法 DSL、非法参数名、超深嵌套
- [x] 6.2 实现编译：自然语言 / JSON 示例 / JSON Schema → DSL；模型输出 `json_object`，校验失败回传错误重试最多 2 轮；未配置模型时返回明确不可用错误；验证：单测用假模型覆盖成功、重试后成功、两次失败三种情况
- [x] 6.3 实现 DSL 执行器：按行执行、`unique` 冲突重试上限、字段内 `${}` 运行时解析；验证：单测断言 unique 字段无重复
- [x] 6.4 实现四个出口：存接口数据集、导出 CSV、存性能数据集、注册为变量函数（DSL → 自包含脚本 → AST 校验 → 试运行 → 注册）；验证：单测覆盖四个出口
- [x] 6.5 新增 AI 造数路由：`POST /data-tools/ai/compile`、`POST /data-tools/ai/execute`、`POST /data-tools/ai/save-as-dataset`、`POST /data-tools/ai/export-csv`、`POST /data-tools/ai/register-function`；验证：`/docs` 可见

## 7. 前端：工具箱与变量函数页

- [x] 7.1 新增 `src/pages/project/datafactory/ToolboxTab.tsx`：分类导航 + 搜索 + 工具卡片网格，依赖缺失的工具标注「依赖未安装」；验证：83 个工具全部展示，分类计数正确
- [x] 7.2 新增 `ToolDialog.tsx`：按 `params` schema 渲染表单（必填、类型、默认值、示例）、字段级校验、执行与结果区（JSON 树 / 图片预览 / 下载按钮）；验证：新增工具无需改前端即可渲染
- [x] 7.3 新增工具历史区：按工具/分类/标签筛选、删除、批量结果下载；敏感字段列表掩码、详情展开；验证：掩码与展开行为正确
- [x] 7.4 新增 `VariableFunctionsTab.tsx`：内置函数目录（含 6 个时间函数）+ 自定义函数列表；新建/编辑（Monaco 编辑实现片段）、校验、调试（参数 + 结果/异常栈）、启停、删除；验证：危险实现保存被拒并给出位置
- [x] 7.5 提供「插入变量」辅助：在输入框旁展示函数目录，点击插入 `${函数名(...)}` 模板；验证：插入后光标位置正确

## 8. 前端：AI 造数页

- [x] 8.1 新增 `AiFactoryTab.tsx`：三种输入方式（自然语言 / JSON 示例 / JSON Schema）切换 + 描述输入 + 模型信息展示；未配置模型时禁用生成并提示去配置；验证：未配置模型时按钮禁用且有提示
- [x] 8.2 新增 DSL 展示与编辑区：生成后可查看 DSL、手动修改后重新执行、展示编译轮次与错误；验证：编译失败展示可读错误并可重试
- [x] 8.3 新增结果区与四个出口按钮，出口前展示目标与影响范围；验证：注册为函数后可直接在工具箱调用

## 9. 跨模块接入与菜单

- [x] 9.1 在 `src/config/menu.ts` 的 `data` 菜单追加「工具箱」「变量函数」「AI 造数」三个页签，并在 `src/router.tsx` 注册对应路径；验证：侧栏与面包屑正确
- [x] 9.2 在 API 测试参数编辑器接入变量语法提示（未闭合括号、未知函数名）；验证：输入 `${md5}` 时给出提示
- [x] 9.3 在 UI/App 自动化步骤输入接入同样的提示；验证：提示行为一致

## 10. 回归检查

- [x] 10.1 `pnpm exec tsc --noEmit`、`pnpm build` 通过；后端 `pytest backend/tests/test_data_tools_*.py` 全绿
- [x] 10.2 规范走查：仅复用 `src/components/ui` 既有组件、无 emoji、状态色语义化、文案中文、单文件 ≤300 行
- [x] 10.3 端到端走查：工具箱生成身份证并保存标签 → 在 API 参数中引用 `${random_phone()}` 执行 → 创建自定义函数并在 UI 步骤调用 → AI 造数生成 20 条并注册为函数 → 在工具箱调用该函数
