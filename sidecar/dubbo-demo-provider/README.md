# Dubbo Demo Provider

用于联调 sidecar 的最小 Dubbo 3 服务，不依赖注册中心，直接导出到 `20880`。

## 构建

```bash
cd sidecar/dubbo-demo-provider
mvn -q -DskipTests package dependency:build-classpath -Dmdep.outputFile=target/cp.txt
```

## 运行

```bash
java -cp "target/classes:$(cat target/cp.txt)" com.aitp.demo.DemoProvider
```

默认导出：

- 接口：`com.aitp.demo.DemoService`
- 方法：
  - `String echo(String message)`
  - `String hello(String name, int age)`
- 地址：`dubbo://127.0.0.1:20880`

## 平台调试

协议选 `Dubbo`：

```text
sidecar：http://127.0.0.1:8090
接口：com.aitp.demo.DemoService
方法：echo
参数类型：java.lang.String
registry：dubbo://127.0.0.1:20880（直连，无需注册中心）
参数：[ "hello" ]
```

预期：

```json
{"code":0,"data":"echo: hello"}
```
