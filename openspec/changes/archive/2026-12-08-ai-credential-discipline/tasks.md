# Tasks

## 1. 前端检测与引导

- [x] 1.1 新建凭据模式检测工具（`src/lib/`：password/token/secret/key/私钥等模式，注意低误伤）
- [x] 1.2 Chat 发送前检测：命中时展示提示条（去登记 → `/project/:pid/data-factory/envs?create=1`；仍要发送才发出）
- [x] 1.3 环境台账页支持 `?create=1` 直开新建表单 + 说明文案补「凭据加密存储、不回显；${变量名} 引用」

## 2. 后端提示词纪律

- [x] 2.1 `backend/app/routers/ai.py` 系统提示词组装处追加凭据纪律条款（不索要明文、${变量名} 引用、引导环境台账）

## 3. 验收

- [x] 3.1 含 password= 的消息被拦截提示；普通消息不误伤；去登记直达新建表单
- [x] 3.2 `pnpm exec tsc --noEmit` 通过；后端既有测试通过
