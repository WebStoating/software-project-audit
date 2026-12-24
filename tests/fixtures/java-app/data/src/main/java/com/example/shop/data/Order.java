package com.example.shop.data;

import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;

@Entity
@Table(name = "orders")
public class Order {
    @Id
    private Long id;
    private String customer;

    public Long getId() { return id; }
    public String getCustomer() { return customer; }
}
