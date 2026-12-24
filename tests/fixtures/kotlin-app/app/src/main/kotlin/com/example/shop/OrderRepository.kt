package com.example.shop

import org.jetbrains.exposed.v1.jdbc.transactions.transaction
import org.springframework.jdbc.core.JdbcTemplate
import org.springframework.r2dbc.core.DatabaseClient

class OrderRepository(private val jdbc: JdbcTemplate, private val r2dbc: DatabaseClient) {

    // --- JdbcTemplate with a Kotlin string template ---
    fun templateUnsafe(customer: String): List<String?> =
        jdbc.queryForList("SELECT id FROM orders WHERE customer = '$customer'", String::class.java)

    fun templateSafe(customer: String): List<String?> =
        jdbc.queryForList("SELECT id FROM orders WHERE customer = ?", String::class.java, customer)

    // --- R2DBC ---
    fun r2dbcUnsafe(customer: String) =
        r2dbc.sql("SELECT id FROM orders WHERE customer = '$customer'").fetch().all()

    fun r2dbcSafe(customer: String) =
        r2dbc.sql("SELECT id FROM orders WHERE customer = :c").bind("c", customer).fetch().all()

    // --- Exposed ---
    fun exposedUnsafe(customer: String) = transaction {
        exec("SELECT id FROM orders WHERE customer = '$customer'") { it.next() }
    }
}
