package com.travel.server.entity;

import jakarta.persistence.*;
import java.math.BigDecimal;
import java.time.LocalDateTime;

@Entity
@Table(name = "saved_plans", indexes = @Index(columnList = "user_id, updated_at, id"))
public class SavedPlan {
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(name = "user_id", nullable = false, updatable = false)
    private Long userId;

    @Column(nullable = false, length = 80)
    private String city;

    @Column(nullable = false)
    private int days;

    @Column(name = "total_budget", nullable = false, precision = 9, scale = 2)
    private BigDecimal totalBudget;

    @Column(name = "plan_json", nullable = false, columnDefinition = "TEXT")
    private String planJson;

    @Column(name = "updated_at", nullable = false)
    private LocalDateTime updatedAt;

    protected SavedPlan() {}

    public SavedPlan(Long userId) { this.userId = userId; }

    public void replace(String city, int days, BigDecimal totalBudget, String planJson) {
        this.city = city;
        this.days = days;
        this.totalBudget = totalBudget;
        this.planJson = planJson;
        this.updatedAt = LocalDateTime.now();
    }

    public Long getId() { return id; }
    public LocalDateTime getUpdatedAt() { return updatedAt; }
    public String getPlanJson() { return planJson; }
}
