# PRD 模板（需求文档规范 v2）

本模板与 `backend/agents/prd_rewrite.py` 产出的 v2 schema（`requirement_prd.doc`）一一对齐，
也是 `GET /prd/{id}/export.md` 的渲染依据。用于：人工撰写需求的参照、评审 checklist、导出归档。

- 结构：21 个固定章节，顺序即文档顺序；未生成的章节导出时标注「（本章未生成）」。
- 规范来源：ISO/IEC/IEEE 29148 + GWT（Given/When/Then）+ INVEST。
- 机器可读：各章节对应 `doc.sections.<key>`，Agent 与脚本按 key 解析，不解析自然语言标题。

| # | 章节 | sections key | 关键字段 | 必填 |
|---|------|--------------|----------|------|
| 1 | 文档信息 | `docInfo` | docId / version / author / status / changeLog[] | 是 |
| 2 | 需求概述 | `overview` | background / goal / problem / businessValue / consequence | 是 |
| 3 | 范围 | `scope` | inScope[] / outOfScope[] / assumptions[] | 是 |
| 4 | 角色与权限 | `roles` | role / entry / operations[] / dataScope | 是 |
| 5 | 术语表 | `glossary` | term / definition / aliases[] / forbidden[] | 建议 |
| 6 | 用户故事 | `userStories` | role / want / benefit / as_json（作为…我希望…以便…） | 是 |
| 7 | 功能规格 | `features` | FR-xx / behavior / precondition / trigger / rules[] / relatedApis[] / relatedData[] | 是 |
| 8 | 业务流程与状态机 | `flows` + `stateMachine` | 步骤串；from / event / to / actor / effect / illegal | 建议 |
| 9 | 业务规则 | `businessRules` | text / evidence（证据出处） | 是 |
| 10 | 验收标准（GWT） | `acceptance` | AC-xx / frId / type / given / when / then[] / anchors[]（≥2 锚点） | 是 |
| 11 | 非功能需求 | `nfr` | category / metric / target / measure（量化目标+测量方法） | 建议 |
| 12 | 数据字典 | `dataDictionary` | tables[].fields[]（required/unique/masked/audit）/ invariants[] | 建议 |
| 13 | 异常与边界 | `exceptions` | 七类：参数非法/权限/状态不允许/资源不存在/并发冲突/依赖失败/极限值 | 是 |
| 14 | 依赖与假设 | `dependencies` | name / type / assumption / fallback | 建议 |
| 15 | 遗留与待定 | `openIssues` | severity / issue / owner / deadline | 有则填 |
| 16 | 接口清单 | `apis` | method / path / params[] / bodyFields[] / auth / specRef | 有则填 |
| 17 | 数据模型 | `dataModel` | database / schema / columns[]（字段级） | 有则填 |
| 18 | 覆盖与缺口 | `coverage` | coveredLayers[] / missingLayers[] / layerEntities | 自动 |
| 19 | 追溯矩阵 | `traceability` | rows[]（需求→页面→接口→代码→表→用例）/ layerCoverage | 自动 |
| 20 | 质量门禁 | `quality` | 12 项质量属性 + 自动门禁，score / grade（A-D） | 自动 |
| 21 | 代码证据 | `codeEvidence` | entryPoint / filePath / commit / service | 自动 |

## 与平台能力的衔接

- 「功能规格」的 `relatedApis` / `relatedData` 是**全景追踪矩阵**（需求字段列 · 全景矩阵）中"功能点→接口"高亮的依据。
- 「验收标准」的 `anchors`（≥2 个接口/页面锚点）是覆盖率五维口径之一（AC 锚点率）。
- 「接口清单」「数据模型」由代码扫描回填，与 `trace_apis` / `trace_tables` 对齐，支撑字段级展示。
- 异常七类清单是测试用例「异常场景」策略的生成来源（负面场景逐条转用例）。

## 导出

需求详情页「导出 MD」按钮，或：

```bash
curl -H "Authorization: Bearer <token>" -H "X-Project-Id: <pid>" \
  http://localhost:8443/api/v1/prd/<REQ-ID>/export.md -o prd.md
```
