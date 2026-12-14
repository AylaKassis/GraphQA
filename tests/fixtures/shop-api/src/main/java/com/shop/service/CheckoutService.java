package com.shop.service;

import com.shop.clients.PaymentClient;
import com.shop.config.Topics;
import org.springframework.kafka.core.KafkaTemplate;
import org.springframework.stereotype.Service;
import org.springframework.web.client.RestTemplate;

@Service
public class CheckoutService {
    private final PaymentClient payments;
    private final KafkaTemplate<String, String> kafka;
    private final RestTemplate rest = new RestTemplate();
    private final String paymentsUrl = "http://payments-api/payments";

    public CheckoutService(PaymentClient payments, KafkaTemplate<String, String> kafka) {
        this.payments = payments;
        this.kafka = kafka;
    }

    public String checkout(String order) {
        String receipt = payments.charge(order);
        kafka.send(Topics.ORDER_CREATED, order);
        return receipt;
    }

    public String paymentStatus(Long id) {
        return rest.getForObject(paymentsUrl + "/api/payments/{id}", String.class, id);
    }
}
