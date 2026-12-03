import { describe, expect, it } from "vitest";
import type { ChainNode } from "@/api/types";
import { layerOf } from "./layer";

const node = (klass: string, name: string): ChainNode => ({
  id: `${klass}#${name}`,
  klass,
  name,
  file: `${klass}.java`,
  line: 1,
  covered: false,
  level: 0,
  callees: [],
});

describe("layerOf 分层角色判定", () => {
  it("Controller 类识别为 controller", () => {
    expect(layerOf(node("OrderController", "list")).role).toBe("controller");
    expect(layerOf(node("OrderHandler", "query")).role).toBe("controller");
  });
  it("Service/ServiceImpl 识别为 service", () => {
    expect(layerOf(node("OrderService", "query")).role).toBe("service");
    expect(layerOf(node("OrderServiceImpl", "query")).role).toBe("service");
    expect(layerOf(node("PaymentBiz", "settle")).role).toBe("service");
  });
  it("Repository/Mapper/Dao 识别为 repository", () => {
    expect(layerOf(node("OrderRepository", "findById")).role).toBe("repository");
    expect(layerOf(node("OrderMapper", "selectById")).role).toBe("repository");
    expect(layerOf(node("OrderDao", "get")).role).toBe("repository");
  });
  it("DB 中间件识别为 db", () => {
    expect(layerOf(node("JdbcTemplate", "query")).role).toBe("db");
    expect(layerOf(node("SqlSessionFactory", "openSession")).role).toBe("db");
  });
  it("Redis 识别为 redis", () => {
    expect(layerOf(node("RedisTemplate", "opsForValue")).role).toBe("redis");
    expect(layerOf(node("StringRedisTemplate", "get")).role).toBe("redis");
  });
  it("MQ 识别为 mq", () => {
    expect(layerOf(node("KafkaProducer", "send")).role).toBe("mq");
    expect(layerOf(node("OrderListener", "onMessage")).role).toBe("mq");
    expect(layerOf(node("RabbitTemplate", "convertAndSend")).role).toBe("mq");
  });
  it("未命中归 other", () => {
    expect(layerOf(node("FooBar", "doSomething")).role).toBe("other");
  });
});
