package com.shop.clients;

import org.springframework.cloud.openfeign.FeignClient;
import org.springframework.web.bind.annotation.*;

@FeignClient(name = "payments-api", path = "/api/payments")
public interface PaymentClient {

    @PostMapping
    String charge(@RequestBody String order);
}
