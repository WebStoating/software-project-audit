package com.example.shop.api;

import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RestController;

@RestController
public class OrderController {
    private final PriceCalculator prices = new PriceCalculator();

    @GetMapping("/orders/{id}/total")
    public long total(@PathVariable long id) throws InterruptedException {
        Thread.sleep(2000); // planted: a blocking wait in the request handler
        return prices.total(id, 3);
    }
}
