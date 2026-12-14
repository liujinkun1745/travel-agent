package com.travel.server.dto;

import com.fasterxml.jackson.databind.JsonNode;
import java.math.BigDecimal;
import java.util.List;

/** Keep the complete generated itinerary while checking the fields used for display and editing. */
public record SavedPlanRequest(JsonNode plan) {
    private static final List<String> SLOTS = List.of("morning", "afternoon", "evening");
    private static final List<String> DETAILS = List.of("spot", "duration", "ticket", "transportation", "description");
    private static final List<String> COSTS = List.of("accommodation", "food", "transportation", "tickets", "other");

    public boolean hasValidItinerary() {
        if (!plan.path("success").isBoolean() || !plan.path("success").booleanValue()
                || !hasText(plan.path("city")) || plan.path("city").textValue().length() > 80
                || !optionalText("sessionId", 100) || !optionalText("preferences", 2000)
                || !textList(plan.path("tips")) || !textList(plan.path("warnings"))) return false;

        var days = plan.path("days");
        var itinerary = plan.path("dailyItinerary");
        if (!itinerary.isArray() || itinerary.isEmpty() || itinerary.size() > 30
                || !days.isIntegralNumber() || !days.canConvertToInt() || days.intValue() != itinerary.size()) return false;
        int expected = 1;
        for (var day : itinerary) {
            var number = day.path("day");
            if (!number.isIntegralNumber() || !number.canConvertToInt() || number.intValue() != expected++
                    || !hasText(day.path("date"))) return false;
            for (var slot : SLOTS) {
                for (var field : DETAILS) {
                    if (!hasText(day.path(slot).path(field))) return false;
                }
            }
        }
        return true;
    }

    public boolean hasValidBudget() {
        if (plan.has("budgetOptions") && !BudgetRequest.validOptions(plan.get("budgetOptions"))) return false;
        var limit = plan.path("budgetLimit");
        if (!limit.isMissingNode() && (!isMoney(limit) || limit.decimalValue().compareTo(BigDecimal.valueOf(100)) < 0)) return false;
        var total = plan.path("totalBudget");
        var costs = plan.path("budgetBreakdown");
        if (!isMoney(total) || !costs.isObject() || costs.size() != COSTS.size()) return false;
        BigDecimal sum = BigDecimal.ZERO;
        for (var field : COSTS) {
            var cost = costs.path(field);
            if (!isMoney(cost)) return false;
            sum = sum.add(cost.decimalValue());
        }
        return sum.compareTo(total.decimalValue()) == 0;
    }

    private static boolean isMoney(JsonNode value) {
        if (!value.isNumber()) return false;
        var amount = value.decimalValue();
        return amount.signum() >= 0 && amount.scale() <= 2 && amount.compareTo(BigDecimal.valueOf(1_000_000)) <= 0;
    }

    private boolean optionalText(String field, int limit) {
        var value = plan.path(field);
        return value.isMissingNode() || value.isNull() || value.isTextual() && value.textValue().length() <= limit;
    }

    private static boolean hasText(JsonNode value) {
        return value.isTextual() && !value.textValue().isBlank();
    }

    private static boolean textList(JsonNode value) {
        if (!value.isArray()) return false;
        for (var item : value) if (!hasText(item)) return false;
        return true;
    }
}
