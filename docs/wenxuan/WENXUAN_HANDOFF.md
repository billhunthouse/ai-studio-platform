# 文炫 17 项 · wenxuandev 分支交付说明

写给接手的人（含给朋友/AI 助手看的提示词）。

- 仓库：https://github.com/billhunthouse/ai-studio-platform
- 分支：`wenxuandev`（基于 `main` @ `1f2b7b9`）
- 目标平台：`D:\aitestplatform\ai-studio-platform-main`（React 19 + TS + Vite + FastAPI + PostgreSQL）
- 范围：Excel `平台功能开发明细.xlsx` → sheet `功能明细` → **F 列 = 文炫** 的 17 行

---

## 1. 这次改了什么（一句话版）

17 项里 **4 项补了真实实现**（模型配置真实化、WeKnora 结合、看板真实化、内网文件传输），**13 项平台本来就有**（本轮只核对 + 出证据，没动代码）。过程中修了 **5 个真实缺陷**。

---

## 2. 文件清单

### 2.1 新增文件（19 个）

**后端实现（2）**
```
backend/app/weknora.py          WeKnora 知识源客户端：登录/列库/列文档/取详情/检索/同步 + 本地词面召回回退
backend/app/fileshare.py        内网短期文件共享：上传/提取码/TTL/下载/删除/过期清理/孤儿清理
```

**后端测试（5）**
```
backend/tests/test_feature_model_providers.py    13 项  多模型配置真实化
backend/tests/test_feature_weknora.py            15 项  WeKnora 结合
backend/tests/test_feature_dashboard_real.py     13 项  看板真实化
backend/tests/test_feature_fileshare.py          19 项  内网文件传输
backend/tests/test_feature_auth_refresh.py        6 项  登录态并发修复（缺陷 4）
```

**后端交付脚本（2）**
```
backend/gen_acceptance_evidence.py   生成 17 项验收证据表（xlsx + md）
backend/gen_excel_cellmap.py         生成 Excel 单元格级对照表（xlsx + md）
```

**前端实现（4）**
```
src/api/fileshare.ts                 文件传输 API 封装
src/pages/global/FileShare.tsx       内网文件传输页
src/pages/global/WeKnora.tsx         WeKnora 知识源页
```
（`src/api/weknora` 端点写在已有的 `src/api/knowledge.ts` 里，属修改文件）

**前端测试（6）**
```
src/api/fileshare.test.ts                    8 项
src/api/weknora.test.ts                      7 项
src/pages/global/FileShare.test.tsx         12 项
src/pages/global/WeKnora.test.tsx           14 项
src/pages/global/Dashboard.test.tsx         10 项
src/pages/admin/ConnectionTest.test.tsx      7 项
```

### 2.2 修改文件（15 个）

| 文件 | 改动 |
|---|---|
| `backend/app/routers/admin.py` | 内置供应商补齐 + 真实探测 + 假状态归一化 + **补回丢失的 `import random`** |
| `backend/app/routers/ai.py` | 新增 4 个 WeKnora 端点 |
| `backend/app/routers/core.py` | 看板真实聚合 + 4 个文件传输端点 |
| `backend/app/config.py` | 新增 `WEKNORA_*` 配置项 |
| `backend/app/auth.py` | refresh token 并发宽限窗口（缺陷 4） |
| `backend/app/seed.json` | 补 MP-5 通义千问 / MP-6 硅基流动 |
| `src/pages/admin/ConnectionTest.tsx` | 日志列改显真实 `lastTestDetail` |
| `src/pages/global/Dashboard.tsx` | 统计口径提示与真实实现同步 |
| `src/api/knowledge.ts` | 新增 WeKnora 三个方法 |
| `src/api/index.ts` | 导出 `fileShareApi` |
| `src/config/menu.ts` | 注册 WeKnora / 内网文件传输菜单 |
| `src/router.tsx` | 注册 `/weknora`、`/fileshare` 路由 |
| `src/store/auth.tsx` | StrictMode 下 refresh 去重（缺陷 4） |
| `vite.config.ts` | watch 忽略 `backend/` 等目录（缺陷 5） |
| `package.json` | 新增测试依赖 jsdom / @testing-library |

---

## 3. 修的 5 个真实缺陷

| # | 文件 | 缺陷 | 后果 | 修复 |
|---|---|---|---|---|
| 1 | `backend/app/routers/admin.py` | 改版丢失 `import random` | `/admin/health/check` 直接 500 | 补回 import |
| 2 | `backend/app/fileshare.py` | 相对导入越界 `from ..config` | `/api/v1/fileshare` 线上 500，功能整体不可用 | 改 `from .config` |
| 3 | `backend/app/routers/admin.py` | 种子供应商显示假的「正常 320/410/280ms」 | 「支持连接测试」验收是假的 | 新增 `_normalize_untested()`，无 `lastTestAt` 一律归零 |
| 4 | `backend/app/auth.py` + `src/store/auth.tsx` | StrictMode 双跑导致并发 refresh 抢 token | 整页刷新后 admin 页被重定向到工作台 | 后端 60s 并发宽限 + 前端 ref 去重 |
| 5 | `vite.config.ts` | watch 监听 `backend/`，Python 写临时文件触发 EBUSY | **vite 进程直接崩掉**（HANDOFF 坑 14 的真实原因） | watch.ignored 补 `**/backend/**` 等 |

---

## 4. 验证命令（跑完应全绿）

```powershell
# 后端：本轮 5 个测试文件，应 66 passed
cd backend
.\.venv\Scripts\python.exe -m pytest `
  tests/test_feature_model_providers.py `
  tests/test_feature_weknora.py `
  tests/test_feature_dashboard_real.py `
  tests/test_feature_fileshare.py `
  tests/test_feature_auth_refresh.py -q

# 前端：应 103 passed（原有 45 + 新增 58）
cd ..
D:\environment\nodejs\node.exe node_modules\vitest\vitest.mjs run

# 类型检查：应 exit 0
D:\environment\nodejs\node.exe node_modules\typescript\bin\tsc --noEmit
```

**已知既有失败**：全量 pytest 有 29 项失败，全部在既有测试里，用原版备份同样复现（外网不可达 / Windows 进程信号差异 / git 依赖），与本次改动无关。

---

## 5. 部署 17 项报告到服务器

报告是**纯静态单文件 HTML**（图片已 base64 内嵌，1.76MB），不需要后端、不需要数据库。三种部署方式按条件选：

### 方式 A：Nginx（推荐，服务器已有 nginx）

```bash
# 1. 上传（在本地执行）
scp "D:\testhub\aistudio_compare\文炫17项实现报告.html" root@[SERVER_IP]:/var/www/wenxuan/index.html

# 2. 服务器上配置
cat > /etc/nginx/conf.d/wenxuan-report.conf <<'EOF'
server {
    listen 80;
    server_name [SERVER_IP];

    location /wenxuan/ {
        alias /var/www/wenxuan/;
        index index.html;
        # 单文件 1.76MB，放开 gzip 传输更快
        gzip on;
        gzip_types text/html;
        gzip_min_length 1024;
    }

    # 报告里图片是内嵌 base64，无需额外静态目录
}
EOF

nginx -t && nginx -s reload
```

访问地址：`http://[SERVER_IP]/wenxuan/`

### 方式 B：Python 一行起服务（服务器没 nginx 时最快）

```bash
mkdir -p /opt/wenxuan
# 上传 index.html 后
cd /opt/wenxuan && nohup python3 -m http.server 8088 --bind 0.0.0.0 > /var/log/wenxuan.log 2>&1 &
```

访问地址：`http://[SERVER_IP]:8088/index.html`

记得开防火墙：
```bash
# CentOS / RHEL
firewall-cmd --permanent --add-port=8088/tcp && firewall-cmd --reload
# Ubuntu
ufw allow 8088/tcp
```

### 方式 C：GitHub Pages（不占服务器，但要公开仓库）

```bash
# 在 wenxuandev 分支上建 docs 目录放报告
mkdir -p docs/report
cp "D:\testhub\aistudio_compare\文炫17项实现报告.html" docs/report/index.html
git add docs/report/index.html
git commit -m "docs(report): 文炫 17 项实现报告"
git push origin wenxuandev

# 然后在 GitHub 仓库 Settings → Pages
#   Source: Deploy from a branch
#   Branch: wenxuandev  /docs
```

访问地址：`https://billhunthouse.github.io/ai-studio-platform/report/`

> 注意：GitHub Pages 对单文件大小限制 100MB，1.76MB 完全没问题。

---

## 6. 怎么把报告发给朋友

报告是**单文件自包含**的，直接发文件就行，不用管目录结构：

| 渠道 | 说明 |
|---|---|
| 微信 / 飞书 / 钉钉 直接发文件 | 1.76MB，可直接发，对方双击浏览器打开 |
| 邮件附件 | 同上 |
| 内网共享盘 | 放上去给链接 |
| 部署到服务器 | 发 URL 最省事（见第 5 节） |

**不要**把 `实现截图\` 目录单独发——报告里图片已内嵌，单独发目录反而容易丢图。

---

## 7. 合入 main 的流程

```bash
# 1. 推分支
cd D:\aitestplatform\_wenxuandev_work
git push -u origin wenxuandev

# 2. 开 PR（用 GitHub CLI 或网页）
gh pr create \
  --base main \
  --head wenxuandev \
  --title "feat: 文炫 17 项功能（4 项真实化 + 13 项核对 + 5 项缺陷修复）" \
  --body-file PR_BODY.md

# 或网页开：https://github.com/billhunthouse/ai-studio-platform/compare/main...wenxuandev
```

**PR 描述模板**见同目录 `PR_BODY.md`。

**合入前检查清单**：
- [ ] `pytest` 本轮 5 个文件 66 项全绿
- [ ] `vitest run` 103 项全绿
- [ ] `tsc --noEmit` exit 0
- [ ] 无 `.env` / `node_modules` / `.venv` 被提交
- [ ] 确认 `backend/.env` 里的 WeKnora 密码没进仓库

---

## 8. 给朋友 / AI 助手的提示词

### 8.1 让 AI 助手接手继续开发

```
先读仓库根目录的 WENXUAN_HANDOFF.md，里面有完整上下文。
我在做 Excel「平台功能开发明细.xlsx」里标"文炫"的 17 项功能，
目标是 ai-studio-platform（React 19 + TS + Vite + FastAPI + PostgreSQL），
分支 wenxuandev，基线 main@1f2b7b9。

目前状态：4 项已补真实实现（多模型配置真实化、WeKnora 结合、看板真实化、内网文件传输），
13 项平台已有，另修了 5 个真实缺陷。

本地起服务：
  PostgreSQL 端口 55432，库 ai_test_platform，角色 ai / ai_local_password
  后端 backend/.env 需配 APP_SECRET / SEED_ADMIN_PASSWORD / WEKNORA_*
  cd backend && .venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
  node node_modules\vite\bin\vite.js --host 127.0.0.1 --port 8443
  账号 zhangwei@corp.com / Admin@2026

接下来我要 [在这里写下一步要做的事]，按 WENXUAN_HANDOFF.md 的坑清单避开已知问题。
```

### 8.2 让 AI 助手 review 这次改动

```
请 review 分支 wenxuandev 相对 main 的全部改动（15 个修改 + 19 个新增文件）。

重点看：
1. backend/app/weknora.py 的 _request 是否始终绕过系统代理（内网服务，走代理会 502）
2. backend/app/fileshare.py 的路径处理是否防住 ../ 穿越
3. backend/app/auth.py 的 refresh 宽限窗口是否削弱了安全语义（窗口外必须 401）
4. backend/app/routers/admin.py 的 _normalize_untested 会不会误清真实探测结果
5. vite.config.ts 的 watch.ignored 是否漏了需要监听的目录

跑验证：
  cd backend && .venv\Scripts\python.exe -m pytest tests/test_feature_*.py -q
  node node_modules\vitest\vitest.mjs run
  node node_modules\typescript\bin\tsc --noEmit
```

### 8.3 让 AI 助手帮忙部署报告

```
把 D:\testhub\aistudio_compare\文炫17项实现报告.html 部署到服务器 [SERVER_IP]，
要求：
- 用 nginx 挂在 /wenxuan/ 路径下
- 开启 gzip（文件 1.76MB，图片是内嵌 base64）
- 部署完给我可访问的 URL
服务器登录方式：[SSH_USER]@[SERVER_IP]:[SSH_PORT]，密钥在 [KEY_PATH]
```

---

## 9. 坑清单（接手必看）

1. **WeKnora 是内网服务**：`[WEKNORA_HOST]`，任何访问它的代码必须显式 `ProxyHandler({})` 绕过系统代理，否则 502。
2. **pydantic-settings 只读声明字段**：`.env` 加了 `WEKNORA_*` 但 `Settings` 没声明就读不到。
3. **cwd 必须是 `backend/`**：否则 `.env` 路径不对。
4. **uv 装包用官方源**：`--index-url https://pypi.org/simple`，清华源会 TLS 握手失败。
5. **uv 建的 venv 没 pip**：用 `uv pip install --python <venv>/Scripts/python.exe`。
6. **端口冲突**：TestHub 也用 8000，起 ai-studio 前先 `Get-NetTCPConnection -LocalPort 8000`。
7. **vite 崩溃看 err log**：`D:\testhub\ai_studio_vite.err.log`，EBUSY 就是 watch 撞到后端临时文件（本轮已修）。
8. **WeKnora 检索必须带 `knowledge_base_id`**：不带会 400。
9. **WeKnora 文档详情端点是 `/api/v1/knowledge/{id}`**：不是嵌套路径。
10. **`store.put` 是整体替换**：改字段要先 get 再 update 再 put。
11. **改 TSX 别用 PowerShell `-replace`**：会把含 `<` `$` 反引号的代码改坏，用 Python 或 edit 工具。
12. **Playwright 截图要 `NO_PROXY=*`**：否则浏览器走代理导致 502/401。
13. **UI 提示语要跟真实实现同步**：改了统计口径必须同步改页面文案。
14. **两份备份都要留**：`ai-studio-platform-main-原版-20261211` 不要删。
