package com.demo;
@RestController
public class OrderController {
    private final OrderService orderService;
    public OrderController(OrderService orderService) { this.orderService = orderService; }
    @PostMapping("/api/orders")
    public Object create(Long userId) {
        return orderService.createOrder(userId);
    }
    @GetMapping("/api/orders/{id}")
    public Object detail(Long id) {
        return orderService.getOrder(id);
    }
}
