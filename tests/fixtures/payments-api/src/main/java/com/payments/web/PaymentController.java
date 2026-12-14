package com.payments.web;

import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/payments")
public class PaymentController {

    @PostMapping
    public String charge(@RequestBody String order) { return "paid:" + order; }

    @GetMapping("/{id}")
    public String status(@PathVariable Long id) { return "ok"; }
}
