package com.example.shop

import kotlin.test.Test
import kotlin.test.assertEquals

class DiscountTest {
    @Test
    fun appliesPercent() {
        assertEquals(90, discountedCents(100, 10))
    }

    @Test
    fun zeroPercentKeepsPrice() {
        assertEquals(100, discountedCents(100, 0))
    }
}
