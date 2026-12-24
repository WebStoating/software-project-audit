package com.example.shop.api;

public class PriceCalculator {
    public long total(long unitCents, int quantity) {
        if (quantity <= 0) {
            return 0;
        }
        return unitCents * quantity;
    }
}
