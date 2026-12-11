package com.orders.service;

public class OrderService implements Auditable {
    public String getOrder(Integer orderId) { return "o" + orderId; }
}
