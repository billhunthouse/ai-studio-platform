# feat: 文炫 17 项功能（4 项真实化 + 13 项核对 + 5 项缺陷修复）

## 背景

Excel `平台功能开发明细.xlsx` → sheet `功能明细` → **F 列 = 文炫** 的 17 行功能。
基线 `main` @ `1f2b7b9`。

> ⚠ 源表表头与数据错位：表头 `C1` 写「平台入口/页面」但 C 列实际是功能说明；`D1` 写「核实说明」但 D 列实际是平台入口。本 PR 按数据真实语义处理。

## 改动范围

### 一、4 项补真实实现

| Excel 行 | 功能 | 改动 |
|---|---|---|
| row5 | 多模型配置 | 内置供应商幂等补齐通义千问/硅基流动；`test_provider` 从假随机延迟改为真实 `GET {baseUrl}/models` + Bearer，记录 `status/latencyMs/lastTestDetail/lastTestAt`；未配 key 如实报「未配置密钥」 |
| row6 | AI 智能浏览器模式（WeKnora 结合） | 新增 `backend/app/weknora.py` + 4 个端点（status / knowledge-bases / search / sync）；前端新增 `/weknora` 页 |
| row32 | 数据看板 | `core.py::dashboard` 从 store + 关系库实时聚合，去掉 486 / 92.4% / 12.8M 假数；页面统计口径提示同步 |
| row41 | 内网文件传输 | 新增 `backend/app/fileshare.py` + 4 个端点（上传/列表/下载/删除）；前端新增 `/fileshare` 页 |

### 二、13 项平台已有（本轮只核对 + 出证据，未改代码）

row27/28/29/30/31/33/34/35/36/37/38/39/40 —— 逐项核实实现位置并写入证据表。
其中 5 项存在**形态差异**（已在证据表标注）：Allure 报告为平台自有格式、性能脚本引擎是 k6 非 JMeter、实时性能指标存自有 store 未接 InfluxDB、压测节点用于 App 执行、消息模板为内置无编辑器。

### 三、5 个真实缺陷修复

| # | 文件 | 缺陷 | 后果 |
|---|---|---|---|
| 1 | `backend/app/routers/admin.py` | 丢失 `import random` | `/admin/health/check` 500 |
| 2 | `backend/app/fileshare.py` | 相对导入越界 `from ..config` | `/api/v1/fileshare` 线上 500，功能不可用 |
| 3 | `backend/app/routers/admin.py` | 种子供应商显示假的「正常 320/410/280ms」 | 「支持连接测试」验收为假 |
| 4 | `backend/app/auth.py` + `src/store/auth.tsx` | StrictMode 双跑 → 并发 refresh 抢 token | 整页刷新后 admin 页被重定向到工作台 |
| 5 | `vite.config.ts` | watch 监听 `backend/`，Python 写临时文件触发 EBUSY | vite 进程崩溃（原 HANDOFF 记为「莫名退出」） |

## 测试

### 新增测试（66 后端 + 58 前端）

```
backend/tests/test_feature_model_providers.py    13
backend/tests/test_feature_weknora.py            15
backend/tests/test_feature_dashboard_real.py     13
backend/tests/test_feature_fileshare.py          19
backend/tests/test_feature_auth_refresh.py        6
```

前端：`src/api/{fileshare,weknora}.test.ts`、`src/pages/global/{FileShare,WeKnora,Dashboard}.test.tsx`、`src/pages/admin/ConnectionTest.test.tsx`

### 验证结果

- 后端本轮 66 项：**66 passed**
- 前端全量：**103 passed**（原有 45 + 新增 58）
- `tsc --noEmit`：**exit 0**

### 已知既有失败

全量 pytest 有 29 项失败，全部位于既有测试，用原版备份（未改动源码）同样复现。成因：外网不可达、Windows 进程信号差异、git 依赖缺失。与本次改动无关。

## 新增依赖

`devDependencies`：`jsdom`、`@testing-library/react`、`@testing-library/dom`（用于页面级 vitest）。

## 安全检查

- 无 `.env` 提交（`.gitignore` 已覆盖）
- `backend/.env` 中 WeKnora 密码未进入版本库
- 文件上传已做路径穿越防护（`Path(file_name).name`）
- refresh 宽限窗口外仍返回 401，未削弱 token 轮换语义

## 文档

- `docs/wenxuan/WENXUAN_HANDOFF.md` —— 完整交接说明、部署方式、坑清单
- `docs/wenxuan/文炫17项_Excel单元格对照表.md` —— 17 项 × A~G 单元格级对照
- `docs/wenxuan/文炫17项验收证据表.md` —— 逐项证据
- `docs/report/index.html` —— 实现截图报告（单文件自包含）

## 部署报告

报告是纯静态单文件 HTML（图片内嵌 base64，1.76MB），可直接挂 nginx 或 GitHub Pages，详见 `WENXUAN_HANDOFF.md` 第 5 节。
