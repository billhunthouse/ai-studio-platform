# Skill Hub（技能市场）设计文档

> 对应任务组 1。覆盖：Skill 元模型、生命周期、上传发布卡点、版本治理、权限控制、市场检索。
> 术语对齐：L1=辅助型（人主导）、L2=增强辅助、L3=条件自主，详见《L分级规范质量体系设计.md》。

---

## 一、Skill 资源元模型

### 1.1 分类枚举与能力边界

| 分类 | code | 能力边界 | 典型内容 | 能否在 L3 流程中自主执行 |
| --- | --- | --- | --- | --- |
| 规范类 | `spec` | 只输出**校验结论/评审意见/验收判定**，不直接改业务产物；产出为结构化规则命中结果 | 公司通用流程规范、评审规范、验收标准、需求规范、编码规范、测试验收规范 | 是（作为判定节点，结论决定流程走向） |
| 执行类 | `executor` | 执行具体动作并产出业务结果 | 接口压测、数据构造、脚本执行 | 是 |
| 工具类 | `tool` | 无副作用的辅助计算/转换 | 报文格式化、Diff 对比、加解密 | 是 |
| 断言类 | `assertion` | 对输入做断言，输出 pass/fail + 明细 | 响应断言、UI 断言、DB 断言 | 是 |
| 用例生成类 | `case_gen` | 基于需求/接口/原型生成用例草稿 | AI 生成用例、用例补全 | 受控（L2 起可用，L3 需配合规范类 Skill 验收） |

规范类 vs 普通执行 Skill 的核心差异：

| 维度 | 规范类 Skill | 普通执行 Skill |
| --- | --- | --- |
| 输入 | 待校验对象（需求文本/代码/用例/流程上下文） | 业务参数 |
| 输出 | `RuleCheckResult`：规则命中列表、严重度、是否阻断、整改建议 | 业务数据 |
| 副作用 | 禁止写业务数据，只写校验记录 | 可写业务数据 |
| 可被引用位置 | L1/L2/L3 流程的**校验/评审/验收节点** | 流程的**执行节点** |
| 版本变更影响 | 影响流程判定口径，需记录"流程执行时的规范版本" | 影响执行结果 |

### 1.2 统一元模型（TypeScript）

```typescript
// src/api/types.ts（对接后端后与 schemas/skill.py 对齐）
type SkillCategory = 'spec' | 'executor' | 'tool' | 'assertion' | 'case_gen';
type LLevel = 'L1' | 'L2' | 'L3';            // 该 Skill 允许参与的最高自主等级
type RiskLevel = 'high' | 'medium' | 'low' | 'info';
type VersionTag = 'beta' | 'stable' | 'archived';
type Visibility = 'private' | 'team' | 'public';  // 内部私有 / 团队共享 / 公司公开

interface SkillMeta {
  id: string;
  name: string;
  category: SkillCategory;
  description: string;
  tags: string[];
  lLevel: LLevel;               // 声明可用的最高 L 等级
  visibility: Visibility;
  ownerTeamId: string;
  currentVersion: string;       // 当前稳定版
  riskLevel: RiskLevel;         // 由最近一次安全扫描得出
  scanStatus: 'pending' | 'passed' | 'failed' | 'exempted';
  rating: number;               // 市场评分（评价反馈闭环写入）
  downloadCount: number;
  createdAt: string;
  updatedAt: string;
}

interface SkillVersion {
  version: string;              // semver
  tag: VersionTag;
  packageUri: string;           // MinIO 包地址
  entrypoint: string;           // 执行入口声明
  inputSchema: JSONSchema;      // 入参 schema
  outputSchema: JSONSchema;     // 出参 schema
  specDocUri?: string;          // 规范类专属：规范说明文档
  rules?: RuleDefinition[];     // 规范类专属：机器可识别规则
  scanReportId?: string;        // 关联安全扫描报告
  changelog: string;
  publishedAt: string;
}
```

规范类 Skill 的入参/出参结构（与普通 Skill 差异化）：

```typescript
// 规范类入参
interface SpecSkillInput {
  targetType: 'requirement' | 'code' | 'testcase' | 'flow_context';
  targetContent: string;        // 或对象引用 ID
  ruleSubset?: string[];        // 只跑指定规则子集
}
// 规范类出参
interface RuleCheckResult {
  passed: boolean;
  blocking: boolean;            // 是否存在阻断级违规
  hits: Array<{
    ruleId: string;
    severity: 'blocker' | 'major' | 'minor' | 'suggest';
    message: string;
    location?: string;          // 命中位置（行号/字段路径）
    suggestion?: string;        // 整改建议
  }>;
  summary: string;              // AI 汇总结论
}
```

---

## 二、生命周期状态机

```
                ┌──────────────┐
                │   草稿/上传   │
                └──────┬───────┘
                       │ 提交发布
                       ▼
                ┌──────────────┐  扫描不通过
          ┌────►│  安全扫描中   ├────────►┌──────────┐
          │     └──────┬───────┘         │ 扫描驳回  │（可修复后重新提交）
          │            │ 扫描通过/豁免     └──────────┘
          │            ▼
          │     ┌──────────────┐
          │     │   已上架     │◄────────────────┐
          │     └──┬───┬───┬───┘                 │
          │  软下架│   │   │ 硬下架               │ 重新上架
          │        ▼   │   ▼                     │（需重新扫描）
          │ ┌─────────┐│ ┌─────────┐             │
          └─┤ 软下架   ││ │ 硬下架   ├─────────────┘
            │(存量可用)││ │(全禁用)  │
            └─────────┘│ └────┬────┘
                       │      │ 管理员删除
                       │      ▼
                       │  ┌────────┐
                       └─►│ 已归档  │
                          └────────┘
```

| 状态 | 可订阅 | 存量引用可用 | 可被流程引用 | 说明 |
| --- | --- | --- | --- | --- |
| 已上架 | ✅ | ✅ | ✅ | 正常流通 |
| 软下架 | ❌ | ✅ | 存量流程继续，新编排不可选 | 新用户不可订阅 |
| 硬下架 | ❌ | ❌ | ❌（触发引用方降级策略，见联动文档） | 安全事件时使用 |
| 已归档 | ❌ | ❌ | ❌ | 只读保留历史 |

---

## 三、上传发布链路与卡点

```
上传Skill包(zip) → 元数据校验 → 静态解析(schema/入口) → 【卡点1】AI安全漏洞扫描
    → 扫描通过/中低危豁免 → 版本入库(默认 beta) → 标记 stable → 上架
```

**卡点 1：安全扫描（强制，不可跳过）**
- 提交即异步创建扫描任务（复用统一安全扫描 Agent，见《统一安全扫描能力设计.md》），推送全局任务悬浮窗
- 输出：漏洞等级（高危/中危/低危/提示）、漏洞详情（文件/行号/类型）、修复建议
- 准入策略：**高危 → 阻断上架**；中低危 → 可走"风险确认豁免"审批流，留存审批记录

**卡点 2：上架前完整性校验**
- 规范类 Skill 额外校验：规则可解析、prompt 模板变量完整、specDoc 已上传

### 关键接口草案

```
POST   /api/v1/skills                      上传 Skill 包（multipart）
POST   /api/v1/skills/{id}/versions        发布新版本
POST   /api/v1/skills/{id}/versions/{v}/tag   标记 beta/stable/archived
POST   /api/v1/skills/{id}/offline         下架 {mode: soft|hard}
POST   /api/v1/skills/{id}/online          重新上架（触发复扫）
POST   /api/v1/skills/{id}/versions/{v}/rollback   版本回滚
GET    /api/v1/skills                      市场检索（见第六节）
GET    /api/v1/skills/{id}                 详情（含描述、规范文档、校验规则预览）
POST   /api/v1/skills/{id}/subscribe       订阅/引用
GET    /api/v1/skills/{id}/scan-reports    扫描报告列表
```

---

## 四、版本治理

1. **多版本共存**：同一 Skill 可同时存在 beta / stable / archived 多版本；流程引用默认锁定 `stable`，也可显式 pin 版本号。
2. **版本回滚**：`currentVersion` 指针回退到历史 stable 版本；回滚本身生成一条审计记录，不删除任何版本包。
3. **版本标记流转**：`beta → stable → archived`，stable 可退回 beta（需说明原因），archived 不可逆。
4. **下架区分**：
   - 软下架：`visible=false`，存量订阅和流程引用继续可用，市场检索不可见
   - 硬下架：`enabled=false`，所有调用入口返回 410，触发依赖方降级（见联动文档第 3 节）

---

## 五、调用权限控制

- **可见性三级**：`private`（仅创建者/团队管理员）、`team`（团队内）、`public`（全公司）
- **引用鉴权**：订阅时生成引用凭证（`subscription_token`），流程/任务调用时携带，网关侧校验
- **调用配额**：按订阅维度配置 QPS / 日调用上限；超限返回 429 并告警
- **调用日志埋点**：每次调用记录 `skill_id, version, caller(任务/流程/人), latency, result_status`，供市场评分与链路追溯使用

---

## 六、市场检索能力

### 筛选维度
分类（含规范类）/ 标签 / L 分级 / 风险等级 / 评分（≥N 星）/ 最近更新（7天/30天/90天）/ 可见范围；关键词匹配名称+描述+标签。

```
GET /api/v1/skills?category=spec&lLevel=L3&risk=low&minRating=4&updatedWithin=30d&keyword=评审
```

### 详情预览（不下载即可看）
- Skill 描述、README
- 规范类专属：规范文档在线预览、校验规则列表（规则名/严重度/示例）
- 版本列表 + 各版本扫描结论摘要 + 评分与反馈

### 前端页面映射（落地阶段）
- 全局层「技能市场」：列表（筛选栏复用 `Toolbar`+`Select`）→ 详情抽屉（描述/版本/规则预览/扫描结论）
- 新增子 Tab：`tabs: [全部, 规范类, 执行类, 工具类, 断言类, 用例生成类]`，复用 `Card`/`Tag`/`Table`/`Stat` 组件，不引入新 UI 库
- 上传发布走向导弹窗：上传包 → 元信息 → 扫描进度（接任务悬浮窗）→ 上架结果

---

## 七、数据表草案（PostgreSQL）

```sql
skill(id, name, category, l_level, visibility, owner_team_id,
      current_version, risk_level, scan_status, rating, download_count,
      online_status, created_at, updated_at)
skill_version(id, skill_id, version, tag, package_uri, entrypoint,
              input_schema jsonb, output_schema jsonb, spec_doc_uri,
              rules jsonb, scan_report_id, changelog, published_at)
skill_subscription(id, skill_id, subscriber_id/team_id, token,
                   quota_qps, quota_daily, created_at)
skill_invoke_log(id, skill_id, version, caller_type, caller_id,
                 flow_run_id, latency_ms, status, created_at)
skill_feedback(id, skill_id, user_id, rating, comment, created_at)
```

---

## 八、外部市场接入与内置目录

### 8.1 能力目标
平台不闭门造车：可对接外部 Skill 目录（参考 skills.sh），检索、预览、一键导入到平台市场；同时默认内置 6 个最流行的 Skill，开箱即用。

### 8.2 注册中心
- 默认内置注册中心 `skills.sh`（`https://www.skills.sh/api/skills`），另有 `mcpserverhub.com` 服务于 MCP 市场
- 支持自定义注册中心：名称、类型（skill/mcp）、目录数据地址（返回 JSON 数组）、启停、删除（内置不可删）
- 同步（`POST /market/registries/{id}/sync`）：在线拉取并归一化字段；网络异常 / 非 JSON / 空数据 → **自动回退平台离线精选目录**，写 `marketSyncLogs` 留痕，不阻断导入
- 同步结果写入 `marketCatalogCache`，目录检索接口按 id 合并覆盖内置精选，支持 `keyword` 过滤

### 8.3 默认内置 6 个 Skill（启动时幂等 seed）
| 名称 | 分类 | 来源 | 说明 |
| --- | --- | --- | --- |
| pentest-skills | 执行类 | skills.sh | 安全相关：渗透测试标准化流程（重点内置） |
| code-review | 规范类 | skills.sh | 代码评审规则集（含 3 条 RuleDefinition） |
| frontend-design | 工具类 | skills.sh | 前端设计生成 |
| web-design-guidelines | 规范类 | skills.sh | Web 设计准则（含 2 条规则） |
| prototype | 工具类 | skills.sh | 快速原型 |
| find-skills | 工具类 | skills.sh | 技能检索 |

内置资源统一由「平台内置」持有、`public` 可见、1.0.0 stable、已生成扫描报告并上架；详情页可查看版本、规则与报告。

### 8.4 一键导入链路
外部目录项 → 判重（按 `externalId`，避免同一 repo 下多个技能互相误判）→ 构建 SKILL.md 内容 → 调用统一 Scanner Agent 扫描 → 高危阻断（`scan_blocked`，落草稿）→ 通过则自动标记 `stable` 并上架，生成版本与扫描报告资产，`tags` 标注「外部导入」。
导入产物与手工发布共用同一套生命周期、版本治理、下架降级与追溯链路。

### 8.5 接口与前端
- `GET /hub/skills/external/catalog?keyword=`、`POST /hub/skills/external/import/{externalId}`
- `GET/POST /market/registries`、`PUT/DELETE /market/registries/{id}`、`POST .../{id}/sync`、`GET /market/registries/sync-logs`
- 前端：`SkillMarket` 页「接入外部市场」→ 共享组件 `ExternalMarketPanel`（目录 / 注册中心双视图）；市场卡片以「平台内置」「外部导入」Tag 区分来源
