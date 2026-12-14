# 测试用例设计器（平台内置 v1.0.0）

## 用途

根据需求、接口契约与已有用例生成结构化、可追溯的测试用例，并给出自动化转换建议。本 Skill 属于平台仓库资产，随代码分发，不依赖任何本机用户目录。

## 输入

- `feature`：功能名
- `requirement`：需求 ID、标题、描述、验收标准、业务规则、非功能要求、异常场景
- `apis`：已登记的 API 契约（method/path/summary/params/bodyFields）
- `existingCases`：该项目已有用例标题，用于去重

## 输出

`output.schema.json` 定义的 JSON：每条用例包含 `scenario/type/priority/precondition/data/steps/assertions/trace/automation`。

## 生成规则

1. 主流程：每条验收标准至少一条正向用例。
2. 异常与边界：参数缺失/类型错误/负数/极大值、对象不存在、状态冲突、权限不足。
3. 状态与跨模块：状态迁移、非法转换、上下游联动、幂等。
4. 数据与权限：用户隔离、脏数据、事务一致性、未登录/冻结账号。
5. 推断内容标 `[待确认]`，不得编造接口字段或错误码。
6. 每条用例必须有 `trace`，断言必须可机器判定。

## 质量门禁

生成后必须调用 `scripts/validate_cases.py` 检查：字段完整性、ID 唯一、断言 ≤5、trace 非空、自动化等级合法、覆盖度与冗余。未通过的质量报告随草稿保存并提示人工复核。

## 兜底

- 材料不足（L2）：返回待补问题，不生成。
- 模型不可用：使用确定性规则模板生成，标记 `degraded=true`、`sourceLevel=L1`。
- 输出非法：丢弃非法用例并报告；全部非法则生成失败。

## 资源

- `references/`：输入规范、覆盖维度、质量评分、自动化指南
- `scripts/validate_cases.py`：确定性质量门禁
- `scripts/build_input.py`：输入规范化
- `examples/`：校准样例
