package com.travel.server.dto;

import com.fasterxml.jackson.annotation.JsonIgnore;
import com.fasterxml.jackson.annotation.JsonInclude;
import jakarta.validation.constraints.*;
import java.util.List;

/** Auto compares travel modes for a single leg. Other modes compare a day's stop order. */
@JsonInclude(JsonInclude.Include.NON_NULL)
public record RouteRequest(
        @NotBlank(message = "城市不能为空") @Size(max = 80, message = "城市名称过长") String city,
        @NotNull(message = "请选择出行方式") @Pattern(regexp = MODES, message = "出行方式无效") String mode,
        @NotNull(message = "缺少地点")
        List<@NotBlank(message = "地点不能为空") @Size(max = 100, message = "地点名称过长") String> stops,
        @Size(max = 100, message = "住宿地点过长") String base,
        @Size(max = 3, message = "锁定时段过多") List<?> locked) {
    public static final String MODES = "walking|driving|transit|auto";

    @JsonIgnore
    @AssertTrue(message = "整日测算请提供三个时段的地点")
    public boolean isDayValid() {
        return "auto".equals(mode) || stops == null || stops.size() == 3;
    }

    @JsonIgnore
    @AssertTrue(message = "单段推荐仅需两个不同的地点，请勿指定往返地点或固定时段")
    public boolean isSegmentValid() {
        if (!"auto".equals(mode) || stops == null) return true;
        return base == null && (locked == null || locked.isEmpty())
                && stops.size() == 2 && stops.get(0) != null && stops.get(1) != null
                && !stops.get(0).strip().equals(stops.get(1).strip());
    }

    // Preserve the JSON types here so Jackson cannot silently truncate a fractional slot number.
    @JsonIgnore
    @AssertTrue(message = "锁定时段必须是 0 至 2 之间不重复的整数")
    public boolean isLockedValid() {
        return locked == null || (locked.stream().allMatch(v -> v instanceof Integer i && i >= 0 && i <= 2)
                && locked.stream().distinct().count() == locked.size());
    }
}
