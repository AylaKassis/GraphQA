package com.payments.events;

import org.springframework.kafka.annotation.KafkaListener;
import org.springframework.stereotype.Component;

@Component
public class OrderEvents {

    @KafkaListener(topics = "order-created", groupId = "payments")
    public void onOrderCreated(String event) {
        reserveFunds(event);
    }

    void reserveFunds(String event) { }
}
