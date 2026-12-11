package com.aitp.dubbo.sidecar;

import com.fasterxml.jackson.annotation.JsonProperty;
import jakarta.annotation.PreDestroy;
import org.apache.dubbo.config.ApplicationConfig;
import org.apache.dubbo.config.ReferenceConfig;
import org.apache.dubbo.config.RegistryConfig;
import org.apache.dubbo.rpc.service.GenericService;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RestController;

import java.math.BigDecimal;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;

@RestController
public class InvokeController {

    private final Map<String, ReferenceConfig<GenericService>> references = new ConcurrentHashMap<>();

    @Value("${SIDECAR_TOKEN:}")
    private String expectedToken;

    @Value("${DUBBO_REGISTRY:}")
    private String defaultRegistry;

    @GetMapping("/health")
    public Map<String, Object> health() {
        return Map.of("status", "ok");
    }

    @PostMapping("/invoke")
    public ResponseEntity<Map<String, Object>> invoke(
            @RequestHeader(value = "X-Sidecar-Token", required = false) String token,
            @RequestBody InvokeRequest request) {
        if (!expectedToken.isBlank() && !expectedToken.equals(token)) {
            return ResponseEntity.status(401).body(error("sidecar token 无效"));
        }
        long started = System.currentTimeMillis();
        try {
            validate(request);
            GenericService service = reference(request).get();
            Object[] args = request.args == null ? new Object[0] : request.args.toArray();
            List<String> types = request.parameterTypes == null ? List.of() : request.parameterTypes;
            for (int i = 0; i < args.length && i < types.size(); i++) {
                args[i] = coerce(types.get(i), args[i]);
            }
            Object data = service.$invoke(request.method, types.toArray(new String[0]), args);
            Map<String, Object> body = new LinkedHashMap<>();
            body.put("code", 0);
            body.put("message", "success");
            body.put("data", data);
            body.put("elapsedMs", System.currentTimeMillis() - started);
            return ResponseEntity.ok(body);
        } catch (IllegalArgumentException ex) {
            return ResponseEntity.badRequest().body(error(ex.getMessage()));
        } catch (Exception ex) {
            return ResponseEntity.status(500).body(error(ex.getMessage() == null ? ex.getClass().getName() : ex.getMessage()));
        }
    }

    private void validate(InvokeRequest request) {
        if (request.interfaceName == null || request.interfaceName.isBlank()) {
            throw new IllegalArgumentException("interface 不能为空");
        }
        if (request.method == null || request.method.isBlank()) {
            throw new IllegalArgumentException("method 不能为空");
        }
        int argCount = request.args == null ? 0 : request.args.size();
        int typeCount = request.parameterTypes == null ? 0 : request.parameterTypes.size();
        if (typeCount != 0 && typeCount != argCount) {
            throw new IllegalArgumentException("parameterTypes 与 args 数量不一致");
        }
    }

    private ReferenceConfig<GenericService> reference(InvokeRequest request) {
        String registry = request.registry == null || request.registry.isBlank() ? defaultRegistry : request.registry;
        String group = request.group == null ? "" : request.group;
        String version = request.version == null ? "" : request.version;
        String key = registry + "|" + request.interfaceName + "|" + group + "|" + version;
        return references.computeIfAbsent(key, ignored -> {
            ReferenceConfig<GenericService> reference = new ReferenceConfig<>();
            reference.setApplication(new ApplicationConfig("aitp-dubbo-sidecar"));
            boolean direct = registry != null
                    && (registry.startsWith("dubbo://") || registry.startsWith("tri://"));
            if (direct) {
                // 直连模式：跳过注册中心，便于本地/联调环境验证
                reference.setUrl(registry);
            } else if (registry != null && !registry.isBlank()) {
                reference.setRegistry(new RegistryConfig(registry));
            }
            reference.setInterface(request.interfaceName);
            reference.setGeneric("true");
            reference.setCheck(false);
            reference.setTimeout(request.timeoutMs <= 0 ? 5000 : request.timeoutMs);
            if (!group.isBlank()) {
                reference.setGroup(group);
            }
            if (!version.isBlank()) {
                reference.setVersion(version);
            }
            return reference;
        });
    }

    /** JSON 数字默认是 Integer，按参数类型转换为 Dubbo 泛化调用需要的装箱类型。 */
    private Object coerce(String type, Object value) {
        if (value == null || type == null) {
            return value;
        }
        String normalized = type.trim();
        try {
            if (normalized.equals("long") || normalized.equals("java.lang.Long")) {
                return value instanceof Number number ? number.longValue() : Long.parseLong(value.toString());
            }
            if (normalized.equals("int") || normalized.equals("java.lang.Integer")) {
                return value instanceof Number number ? number.intValue() : Integer.parseInt(value.toString());
            }
            if (normalized.equals("short") || normalized.equals("java.lang.Short")) {
                return value instanceof Number number ? number.shortValue() : Short.parseShort(value.toString());
            }
            if (normalized.equals("double") || normalized.equals("java.lang.Double")) {
                return value instanceof Number number ? number.doubleValue() : Double.parseDouble(value.toString());
            }
            if (normalized.equals("float") || normalized.equals("java.lang.Float")) {
                return value instanceof Number number ? number.floatValue() : Float.parseFloat(value.toString());
            }
            if (normalized.equals("boolean") || normalized.equals("java.lang.Boolean")) {
                return value instanceof Boolean ? value : Boolean.parseBoolean(value.toString());
            }
            if (normalized.equals("java.math.BigDecimal")) {
                return value instanceof BigDecimal ? value : new BigDecimal(value.toString());
            }
            if (normalized.equals("java.lang.String")) {
                return value.toString();
            }
        } catch (Exception ex) {
            throw new IllegalArgumentException("参数类型转换失败：" + type + " = " + value + "，" + ex.getMessage());
        }
        return value;
    }

    private Map<String, Object> error(String message) {
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("code", 500);
        body.put("message", message);
        body.put("data", null);
        return body;
    }

    @PreDestroy
    public void destroy() {
        references.values().forEach(ReferenceConfig::destroy);
        references.clear();
    }

    public static class InvokeRequest {
        public String registry;
        @JsonProperty("interface")
        public String interfaceName;
        public String method;
        public List<String> parameterTypes = new ArrayList<>();
        public List<Object> args = new ArrayList<>();
        public String group = "";
        public String version = "";
        public int timeoutMs = 5000;
    }
}
