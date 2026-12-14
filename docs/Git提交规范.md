# Git 提交规范

## 1. 目标

提交信息必须让评审者在不展开 diff 的情况下，大致判断“改了什么、影响什么、为什么改、如何验证”，并能关联 OpenSpec change、Issue 或缺陷。Git hash 是不可变身份，不承担语义说明；语义由提交信息和关联记录提供。

## 2. 提交格式

采用 Conventional Commits 兼容格式：

```text
<type>(<scope>)!: <subject>

<body>

<footer>
```

标题必填，body 和 footer 按变更风险补充。示例：

```text
feat(regression): add release-aware case selection

Bind regression selection to an immutable release snapshot instead of
comparing branch names. Record excluded cases and reasons for audit.

OpenSpec-Change: release-aware-regression-governance
Refs: #184
Validation: pytest backend/tests/test_release_regression.py -q
```

## 3. type 与 scope

允许的常用 type：

- `feat`：新增用户可感知能力；
- `fix`：修复缺陷或错误行为；
- `refactor`：不改变外部行为的重构；
- `test`：仅增加或修正测试；
- `docs`：仅文档或规格说明；
- `perf`：性能改进；
- `build`：构建、依赖和打包；
- `ci`：持续集成配置；
- `chore`：不属于上述类型的维护工作；
- `revert`：撤销一个既有提交。

scope 使用稳定模块名，如 `trace`、`testcases`、`regression`、`runtime`、`knowledge`、`auth`、`frontend`、`backend`、`openspec`。不要用文件名堆砌 scope。

## 4. 标题规则

- 使用英文 type/scope，subject 可使用简洁中文或英文；同一提交保持一种语言；
- subject 使用祈使或结果描述，不写“修改代码”“更新一下”“fix bug”等无信息文本；
- 不在标题中粘贴 hash、完整路径、测试日志或大段需求；
- 一个提交只表达一个可独立理解、可安全回滚的问题；
- 破坏性变更在 type/scope 后加 `!`，并在 footer 写 `BREAKING CHANGE:`。

## 5. body 与 footer

以下情况必须写 body：新增功能、跨模块变更、数据迁移、安全/权限变化、复杂修复、行为兼容性变化。body 至少回答：

- 为什么需要该变更；
- 用户可感知行为或关键技术边界如何变化；
- 有哪些限制、迁移或风险。

适用 footer：

```text
OpenSpec-Change: <change-name>
Refs: #<issue-id>
Fixes: #<issue-id>
Validation: <实际执行的检查及结果摘要>
BREAKING CHANGE: <迁移说明>
```

不得填写未实际执行的 Validation。验证过多时引用仓库内证据文档，并在摘要中写明核心结果。

## 6. OpenSpec 关联

- 属于 OpenSpec 门禁范围的提交必须包含 `OpenSpec-Change: <change-name>`；
- propose 阶段只允许提交规格、调查和治理文件，不得混入业务实现；
- apply 提交必须在 change 获人工批准后产生，并按 tasks 拆成可审查的原子提交；
- verify/archive 可独立提交，不能通过改写历史掩盖失败实验或未验证边界。

## 7. 禁止事项

- 禁止 `update`、`changes`、`WIP`、`temp`、`misc fixes` 等无语义标题进入共享分支；
- 禁止把格式化、依赖升级、业务功能和无关修复塞进同一提交；
- 禁止提交密钥、令牌、私有验收配置、大体积原始证据或用户未授权内容；
- 禁止为通过提交规范而虚构 Issue、OpenSpec change 或验证结果；
- 禁止默认 amend、force push 或跳过 hooks；确需改写共享历史必须获得明确授权。

## 8. 推荐拆分

一个完整功能通常拆为：

1. `docs(openspec): propose ...`
2. `feat(backend): ...`
3. `feat(frontend): ...`
4. `test(regression): ...`
5. `docs(openspec): verify and archive ...`

具体数量以可独立审查和回滚为准，不机械拆分，也不把未通过验证的实现伪装为完成。
