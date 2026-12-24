package com.example.shop

fun discountedCents(cents: Long, percent: Int): Long {
    require(percent in 0..100) { "percent out of range" }
    return cents * (100 - percent) / 100
}
