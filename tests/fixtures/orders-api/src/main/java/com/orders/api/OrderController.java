package com.orders.api;

import com.orders.service.OrderService;
import org.springframework.web.bind.annotation.RestController;

@RestController
public class OrderController implements OrdersApi {
    private final OrderService service = new OrderService();

    public String listOrders() { return "[]"; }

    public String getOrder(Integer orderId) { return service.getOrder(orderId); }
}
