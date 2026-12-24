package com.example.shop.api;

import static org.junit.jupiter.api.Assertions.assertEquals;

import org.junit.jupiter.api.Test;

class PriceCalculatorTest {
    @Test
    void multipliesUnitPrice() {
        assertEquals(300, new PriceCalculator().total(100, 3));
    }

    @Test
    void zeroQuantityIsFree() {
        assertEquals(0, new PriceCalculator().total(100, 0));
    }
}
