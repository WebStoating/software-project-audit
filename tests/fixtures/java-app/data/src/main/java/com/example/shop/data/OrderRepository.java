package com.example.shop.data;

import jakarta.persistence.EntityManager;
import java.sql.Connection;
import java.sql.PreparedStatement;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.sql.Statement;
import java.util.List;
import org.jooq.DSLContext;
import org.jooq.impl.DSL;
import org.springframework.jdbc.core.JdbcTemplate;

public class OrderRepository {
    private final EntityManager em;
    private final JdbcTemplate jdbc;
    private final DSLContext dsl;

    public OrderRepository(EntityManager em, JdbcTemplate jdbc, DSLContext dsl) {
        this.em = em;
        this.jdbc = jdbc;
        this.dsl = dsl;
    }

    // --- plain JDBC ---
    public ResultSet byCustomerUnsafe(Connection conn, String customer) throws SQLException {
        Statement st = conn.createStatement();
        return st.executeQuery("SELECT * FROM orders WHERE customer = '" + customer + "'");
    }

    public ResultSet byCustomerSafe(Connection conn, String customer) throws SQLException {
        PreparedStatement ps = conn.prepareStatement("SELECT * FROM orders WHERE customer = ?");
        ps.setString(1, customer);
        return ps.executeQuery();
    }

    // --- JPA ---
    public List<?> jpaUnsafe(String customer) {
        return em.createQuery("SELECT o FROM Order o WHERE o.customer = '" + customer + "'").getResultList();
    }

    public List<?> jpaSafe(String customer) {
        return em.createQuery("SELECT o FROM Order o WHERE o.customer = :c").setParameter("c", customer)
                .getResultList();
    }

    public List<?> nativeUnsafe(String customer) {
        return em.createNativeQuery(String.format("SELECT * FROM orders WHERE customer = '%s'", customer))
                .getResultList();
    }

    // --- JdbcTemplate ---
    public List<String> templateUnsafe(String customer) {
        return jdbc.queryForList("SELECT id FROM orders WHERE customer = '" + customer + "'", String.class);
    }

    public List<String> templateSafe(String customer) {
        return jdbc.queryForList("SELECT id FROM orders WHERE customer = ?", String.class, customer);
    }

    // --- jOOQ ---
    public int jooqUnsafe(String customer) {
        return dsl.fetchCount(DSL.table("orders"), DSL.condition("customer = '" + customer + "'"));
    }

    public int jooqSafe(String customer) {
        return dsl.fetchCount(DSL.table("orders"), DSL.field("customer").eq(customer));
    }
}
