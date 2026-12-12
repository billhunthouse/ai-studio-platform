# 测试用例：C 端「加入购物车」

> 适用项目：`/Users/imac/Desktop/shang-pivot`（Desktop 副本）
> 生成日期：2026-12-09 ｜ 对应实现：`POST /api/cart/items`、`CartService.addItem()`、`shang-mall/src/views/ProductView.vue`
> 说明：本用例同时覆盖 API 与 Web/H5 前端。接口业务错误通过 **HTTP 200 + body.code** 返回，只有认证失败是 HTTP 401。

---

## 1. 测试环境与前置数据

### 1.1 服务地址

| 服务 | 地址 |
|---|---|
| 商城 C 端（Web） | http://127.0.0.1:5174 |
| 商城 C 端（H5） | 同地址，切换 UA 或使用 `clientType=h5` |
| 后端 API | http://127.0.0.1:8087 |
| API 文档 | http://127.0.0.1:8087/doc.html |

### 1.2 测试账号（验证码固定 `123456`）

| 账号 | 手机号 | 状态 | 用途 |
|---|---|---|---|
| 正常会员 A | `13900000002` | NORMAL | 主要加购账号 |
| 正常会员 B | `13800000001` | NORMAL | 用户隔离验证 |
| 冻结会员 | `13500000005` | FROZEN | 冻结边界 |

登录示例：
```bash
curl -s -X POST -H 'Content-Type: application/json' \
  -d '{"phone":"13900000002","code":"123456","clientType":"web"}' \
  http://127.0.0.1:8087/api/auth/login
```

### 1.3 商品测试数据（当前库实测）

| SKU | SPU | 状态 | 物理库存 | 锁定库存 | 可用库存 | 用途 |
|---|---|---|---|---|---|---|
| `10001` | 101 | ENABLED / ON | 100 | 2 | 98 | 正向、累加、边界 |
| `10002` | 101 | ENABLED / ON | 80 | 0 | 80 | 多 SKU 加购 |
| `10046` | 247 DRAFT | SKU ENABLED | — | — | — | SPU 未上架 |
| `10047` | 248 OFF | SKU ENABLED | — | — | — | SPU 已下架 |
| 不存在 | `999999` | — | — | — | — | SKU 不存在 |

> 零库存场景需要单独准备：在测试库把某 SKU 的 `physical_stock - locked_stock` 调整为 0，测试后还原。

### 1.4 清理

每个用例结束后删除测试购物车项：
```bash
curl -X DELETE -H "Authorization: Bearer $TOKEN" \
  http://127.0.0.1:8087/api/cart/items/{cartItemId}
```
或用会员 A 账号执行一次「清空购物车」后再开始下一组。

---

## 2. API 测试用例

| 编号 | 场景 | 前置条件 | 步骤 | 预期结果 | 优先级 |
|---|---|---|---|---|---|
| API-01 | 首次加购成功 | 会员 A 购物车为空 | `POST /api/cart/items` `{"skuId":10001,"quantity":1}` | HTTP 200；`code=0`；`data.selected=true`；`data.quantity=1`；返回 `cartItemId` | P0 |
| API-02 | 同 SKU 再次加购累加 | 已有 API-01 的 1 件 | 同 SKU 再加 `quantity=2` | `code=0`；`data.quantity=3`；购物车中该 SKU **仍只有一行** | P0 |
| API-03 | 不同 SKU 新增一行 | 购物车已有 SKU 10001 | 加 SKU `10002` 1 件 | `code=0`；`GET /api/cart` 返回 2 个 item，各自 skuId 正确 | P0 |
| API-04 | 数量恰好等于可用库存 | SKU 10001 可用 98，购物车为空 | 加 `quantity=98` | `code=0`，数量 98（临界值通过） | P1 |
| API-05 | 累加后超过可用库存 | 购物车已有 SKU 10001 共 97 件 | 再加 2 件 | `code=40901`「库存不足」；原数量仍为 97，**未被部分写入** | P0 |
| API-06 | 数量为 0 | 会员 A 已登录 | 加 `quantity=0` | `code=40000`「数量须 ≥ 1」；购物车无变化 | P0 |
| API-07 | 数量为负数 | 会员 A 已登录 | 加 `quantity=-1` | `code=40000`「数量须 ≥ 1」 | P0 |
| API-08 | SKU 不存在 | 会员 A 已登录 | 加 `skuId=999999` | `code=40410`「商品不存在或未上架」 | P0 |
| API-09 | SPU 草稿（SKU 本身 ENABLED） | 会员 A 已登录 | 加 `skuId=10046` | `code=40410`；不得只按 SKU 状态放行 | P0 |
| API-10 | SPU 已下架 | 会员 A 已登录 | 加 `skuId=10047` | `code=40410` | P0 |
| API-11 | 可用库存为 0 的 SKU | 测试库准备可用=0 的 SKU | 加 1 件 | `code=40901`「库存不足」 | P1 |
| API-12 | 未登录加购 | 不带 Authorization | `POST /api/cart/items` | **HTTP 401**；`code=40100`「未认证」 | P0 |
| API-13 | 冻结账号 | 手机号 `13500000005` | 登录 | `code=40310`「账号不可用」，不签发 token；无法加购 | P1 |
| API-14 | skuId 类型非法 | 会员 A 已登录 | `{"skuId":"abc","quantity":1}` | 期望 `code=40000`；**当前实测为 HTTP 500 / code=50000，记为缺陷** | P1 |
| API-15 | quantity 缺失或非数字 | 会员 A 已登录 | 省略 quantity / 传 `"abc"` | 期望 `code=40000`；当前实现可能 500，需确认 | P1 |
| API-16 | 用户购物车隔离 | A、B 均已登录 | A 加购拿到 `cartItemId`；B 查 `/api/cart`、PUT/DELETE 该 id | B 的购物车不含 A 的商品；PUT/DELETE 返回 `code=40400`「购物车项不存在」 | P0 |
| API-17 | 同一用户并发加购 | 购物车为空 | 同一 token 并发发 2 次加 SKU 10001 各 1 件 | 两次均 `code=0`；最终数量为 2（或按事务串行结果一致），不出现脏数据/重复行 | P1 |
| API-18 | 加购后金额汇总 | 购物车只有 10001 × 3 且均选中 | `GET /api/cart` | `selectedAmount = price × 3`；item.selected=true、valid=true、available=true | P0 |
| API-19 | 商品加购后下架 | 购物车含 SKU 10001 | 后台把 SPU 101 置 OFF 后查购物车 | item `valid=false`、`available=false`，`invalidReason=商品已下架`，`selectedAmount` 不计入该项 | P1 |

### API 执行模板

```bash
TOKEN=$(curl -s -X POST -H 'Content-Type: application/json' \
  -d '{"phone":"13900000002","code":"123456","clientType":"web"}' \
  http://127.0.0.1:8087/api/auth/login | python3 -c 'import sys,json;print(json.load(sys.stdin)["data"]["accessToken"])')

# 加购
curl -s -X POST -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"skuId":10001,"quantity":1}' http://127.0.0.1:8087/api/cart/items

# 查看购物车
curl -s -H "Authorization: Bearer $TOKEN" http://127.0.0.1:8087/api/cart
```

---

## 3. 前端 UI 测试用例

| 编号 | 场景 | 前置条件 | 步骤 | 预期结果 | 优先级 |
|---|---|---|---|---|---|
| UI-01 | 未登录加购后可继续流程 | 未登录，打开商品详情 | 选规格 → 点「加入购物车」→ 登录 → 完成 | 先弹出登录层；登录成功后自动完成加购，弹出「加入成功」层，购物车角标 +1；不会要求用户重新选规格 | P0 |
| UI-02 | 已登录正常加购 | 已登录，商品有货 | 选规格 → 数量 1 → 加入购物车 | 出现成功弹层；点「去购物车」跳转 CartView，商品/规格/价格/图片正确 | P0 |
| UI-03 | 多规格未选全 | 商品有多个规格维度 | 只选部分规格 → 点加入购物车 | 规格错误高亮提示；**不发起加购请求** | P0 |
| UI-04 | 选中不可售规格 | 存在售罄规格 | 选无货规格 → 点加购 | 不可加购，提示该规格不可售 | P0 |
| UI-05 | 数量下限 | 规格弹层已打开 | 数量减到 1 后继续点减 | 数量保持 1，不再减少 | P1 |
| UI-06 | 数量上限 | SKU 可售 98 件 | 连续点「+」超过 98 | 数量停在 98，提示「该规格当前可售 98 件，数量已停在最大可售数」 | P1 |
| UI-07 | 库存不足加购失败 | 购物车已有 97 件 | 在商品页选 2 件加购 | 请求返回 40901；页面显示库存不足提示；**规格层保留**，数量不清零，可改选后重试 | P0 |
| UI-08 | 快速重复点击 | 已登录、网络稍慢 | 连续快速点「加入购物车」2 次 | 提交中按钮禁用（`submitting`），只产生一次加购，不重复累加 | P1 |
| UI-09 | 加购结果持久化 | 已完成一次加购 | 刷新页面后再打开购物车 | 商品仍在，数量与加购结果一致 | P0 |
| UI-10 | 购物车角标同步 | 已登录 | 加购成功后查看顶部购物车角标 | 角标数量更新为实际件数，与 `/api/cart` 一致 | P1 |
| UI-11 | 商品图片展示 | 已登录，商品页/购物车页 | 打开商品详情与购物车 | 商品主图、购物车缩略图正常显示（回归 MinIO 桶配置 `luoshu-rag`） | P1 |
| UI-02 扩展 | H5 端加购 | 手机 UA 或 clientType=h5 | 重复 UI-01 | 流程与 Web 一致，弹层不遮挡，按钮可点击 | P1 |
| UI-12 | 加购后跳转购物车 | 加购成功弹层出现 | 点「去购物车」 | 弹层关闭并跳转购物车页，商品名称、规格、价格、数量正确 | P1 |

---

## 4. 预验证记录（2026-12-09 实测）

已对关键异常路径做过真实请求，结果如下，可作为判定基线：

| 场景 | 实测响应 |
|---|---|
| 未登录加购 | HTTP 401，`code=40100`「未认证」 |
| `quantity=0` / `-1` | HTTP 200，`code=40000`「数量须 ≥ 1」 |
| `skuId=999999` | HTTP 200，`code=40410`「商品不存在或未上架」 |
| `skuId=10046 / 10047`（SPU 草稿/下架） | `code=40410` |
| `quantity=9999` | `code=40901`「库存不足」 |
| `skuId="abc"` | **HTTP 500 / code=50000（应记为缺陷）** |
| 正常加购 | `code=0`, `cartItemId`, `quantity=1`, `selected=true` |
| 冻结账号登录 | `code=40310` |

## 5. 发现的待确认问题

1. **参数类型非法返回 500**：`skuId` 传非数字时，`StorefrontController.addCart()` 直接 `Long.valueOf(...)`，未捕获 `NumberFormatException`，返回 500 而非 `40000 参数校验失败`。建议改为 DTO + `@Valid` 或显式捕获。
2. 业务错误统一走 HTTP 200 + body.code，自动化测试不能用 HTTP 状态码判断成败，**必须解析 body.code**。
3. 加购接口没有幂等键；并发用例（API-17）为观察项，若出现重复行或数量异常应提缺陷。
