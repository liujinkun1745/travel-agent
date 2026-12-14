package com.travel.server.dto;

import com.fasterxml.jackson.annotation.JsonIgnore;
import com.fasterxml.jackson.databind.JsonNode;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import java.math.BigDecimal;
import java.util.List;
import java.util.Set;

/** Reprice a trip using only the stops and current fares. No itinerary text or route geometry is required. */
public record BudgetRequest(
        @NotBlank(message = "城市不能为空") @Size(max = 80, message = "城市名称过长") String city,
        @NotNull(message = "缺少预算上限") @DecimalMin(value = "100", message = "预算不能低于100元")
        @DecimalMax(value = "1000000", message = "预算不能超过100万元")
        @Digits(integer = 7, fraction = 2, message = "预算最多两位小数") BigDecimal budget,
        JsonNode budgetOptions,
        @NotNull(message = "缺少行程") @Size(min = 1, max = 30, message = "行程应为1至30天")
        List<@NotNull @Valid Day> days) {

    public record Day(
            @NotNull @Size(min = 3, max = 3, message = "每天需要三个时段")
            List<@NotNull @Valid Stop> stops,
            @NotNull @Size(min = 2, max = 2, message = "每天需要两段交通")
            List<@Valid Leg> legs) {}

    public record Stop(@NotBlank @Size(max = 500) String spot, @NotBlank @Size(max = 500) String ticket) {}

    public record Leg(
            @NotNull @Pattern(regexp = "walking|transit|taxi|driving", message = "交通方式无效") String mode,
            @DecimalMin("0") @DecimalMax("1000000")
            @Digits(integer = 7, fraction = 2, message = "交通费最多两位小数") BigDecimal cost) {}

    private static final Set<String> TIERS = Set.of("economy", "comfort", "premium");

    // Retain the JSON numeric types. Jackson's default integer conversion truncates fractional counts.
    static boolean validOptions(JsonNode options) {
        if (options == null || !options.isObject() || options.size() != 3) return false;
        var people = options.path("people");
        var rooms = options.path("rooms");
        return people.isIntegralNumber() && people.canConvertToInt() && people.intValue() >= 1 && people.intValue() <= 20
                && rooms.isIntegralNumber() && rooms.canConvertToInt() && rooms.intValue() >= 1 && rooms.intValue() <= people.intValue()
                && TIERS.contains(options.path("tier").asText(""));
    }

    @JsonIgnore
    @AssertTrue(message = "请检查人数、房间数和消费档次")
    public boolean isBudgetOptionsValid() { return validOptions(budgetOptions); }
}
