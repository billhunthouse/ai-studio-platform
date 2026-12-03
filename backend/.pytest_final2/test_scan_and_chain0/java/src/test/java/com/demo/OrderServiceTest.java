package com.demo;
public class OrderServiceTest {
    public void testOrder() {
        service.createOrder(1L);
        service.getOrder(1L);
    }
}
