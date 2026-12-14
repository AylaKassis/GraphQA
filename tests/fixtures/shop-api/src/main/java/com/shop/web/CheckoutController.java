package com.shop.web;

import com.shop.service.CheckoutService;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/checkout")
public class CheckoutController {
    private final CheckoutService checkout;

    public CheckoutController(CheckoutService checkout) { this.checkout = checkout; }

    @PostMapping
    public String checkout(@RequestBody String order) { return checkout.checkout(order); }
}
