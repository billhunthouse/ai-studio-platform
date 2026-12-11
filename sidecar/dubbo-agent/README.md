# Dubbo Sidecar

平台不直接实现 Dubbo 协议，而是通过本 sidecar 做 **泛化调用**：平台发 HTTP JSON，sidecar 用 Apache Dubbo `GenericService.$invoke` 调目标服务。

## 运行

```bash
cd sidecar/dubbo-agent
mvn -q package
DUBBO_REGISTRY='zookeeper://127.0.0.1:2181' \
SIDECAR_TOKEN='optional-token' \
SIDECAR_PORT=8090 \
java -jar target/dubbo-sidecar.jar
```

- `DUBBO_REGISTRY`：默认注册中心；请求里也可以单独传 `registry`
- `SIDECAR_TOKEN`：可选；设置后平台请求需带 `X-Sidecar-Token`
- 支持 Zookeeper / Nacos 注册中心（pom 已包含对应依赖）
- 联调/无注册中心时，`registry` 可直接传 `dubbo://host:port` 走直连

## 接口

### `GET /health`

```json
{"status":"ok"}
```

### `POST /invoke`

请求：

```json
{
  "registry": "zookeeper://127.0.0.1:2181",
  "interface": "com.demo.UserService",
  "method": "getUser",
  "parameterTypes": ["java.lang.Long"],
  "args": [1],
  "group": "",
  "version": "",
  "timeoutMs": 5000
}
```

- `interface` 是 JSON 字段名，Java 侧映射为 `interfaceName`
- `parameterTypes` 为空表示无参
- 参数按 `parameterTypes` 顺序传数组
- POJO 参数用 JSON 对象，Dubbo 泛化调用按 Map 传递

成功：

```json
{"code":0,"message":"success","data":{"id":1},"elapsedMs":12}
```

失败：

```json
{"code":500,"message":"...","data":null}
```

## 平台配置

调试面板协议选择 `Dubbo`：

- 目标填 sidecar 地址：`http://127.0.0.1:8090`
- 接口：`com.demo.UserService`
- 方法：`getUser`
- 参数类型：`java.lang.Long`
- 参数 JSON：`[1]`

## 注意

- sidecar 只做泛化调用，不负责业务断言；断言在平台侧完成
- 目标服务的接口必须支持 Dubbo 泛化调用
- 不同注册中心/版本/分组会缓存独立的 ReferenceConfig
