package com.demo;
public class OrderService {
    private OrderRepository orderRepository;
    public Object createOrder(Long userId) {
        lock(userId);
        return orderRepository.insert(userId);
    }
    public Object getOrder(Long id) {
        return orderRepository.selectById(id);
    }
    private void lock(Long userId) {
        // redis.lock(userId)
    }
}
