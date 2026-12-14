package com.travel.server.controller;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.*;
import com.travel.server.dto.SavedPlanRequest;
import com.travel.server.entity.SavedPlan;
import com.travel.server.repository.SavedPlanRepository;
import com.travel.server.vo.Result;
import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import org.springframework.data.domain.PageRequest;
import org.springframework.http.ResponseEntity;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.validation.annotation.Validated;
import org.springframework.web.bind.annotation.*;
import java.io.IOException;
import java.io.InputStream;
import java.util.Map;

@RestController
@RequestMapping("/api/plans")
@Validated
public class SavedPlanController {
    private static final int MAX_BYTES = 256 * 1024;
    private final SavedPlanRepository repository;
    private final ObjectReader reader;

    public SavedPlanController(SavedPlanRepository repository, ObjectMapper mapper) {
        this.repository = repository;
        this.reader = mapper.reader().with(DeserializationFeature.USE_BIG_DECIMAL_FOR_FLOATS,
                DeserializationFeature.FAIL_ON_READING_DUP_TREE_KEY, DeserializationFeature.FAIL_ON_TRAILING_TOKENS);
    }

    @GetMapping
    public Result<?> list(@RequestParam(defaultValue = "0") @Min(0) int page,
                          @RequestParam(defaultValue = "20") @Min(1) @Max(100) int size) {
        var plans = repository.findByUserIdOrderByUpdatedAtDescIdDesc(
                ChatHistoryController.getCurrentUserId(), PageRequest.of(page, size));
        return Result.ok(Map.of("content", plans.getContent(), "number", plans.getNumber(), "last", plans.isLast()));
    }

    @GetMapping("/{id}")
    public ResponseEntity<?> detail(@PathVariable Long id) throws IOException {
        var saved = repository.findByUserIdAndId(ChatHistoryController.getCurrentUserId(), id);
        return saved.isEmpty() ? missing() : detail(saved.get(), reader.readTree(saved.get().getPlanJson()));
    }

    @PostMapping
    public ResponseEntity<?> create(InputStream body) throws IOException {
        return save(new SavedPlan(ChatHistoryController.getCurrentUserId()), body);
    }

    @PutMapping("/{id}")
    @Transactional
    public ResponseEntity<?> update(@PathVariable Long id, InputStream body) throws IOException {
        var saved = repository.findByUserIdAndId(ChatHistoryController.getCurrentUserId(), id);
        return saved.isEmpty() ? missing() : save(saved.get(), body);
    }

    @DeleteMapping("/{id}")
    public ResponseEntity<?> delete(@PathVariable Long id) {
        int count = repository.deleteByUserIdAndId(ChatHistoryController.getCurrentUserId(), id);
        return count == 0 ? missing() : ResponseEntity.ok(Result.ok(Map.of("message", "已删除")));
    }

    private ResponseEntity<?> save(SavedPlan saved, InputStream body) throws IOException {
        // Bound the input before parsing, including requests without a Content-Length header.
        byte[] bytes = body.readNBytes(MAX_BYTES + 1);
        if (bytes.length > MAX_BYTES) return invalid("行程数据不能超过 256 KiB");
        JsonNode plan;
        try {
            plan = reader.readTree(bytes).path("plan");
        } catch (JsonProcessingException e) {
            return invalid("行程数据格式错误");
        }
        var request = new SavedPlanRequest(plan);
        if (!request.hasValidItinerary()) return invalid("请检查目的地、天数及每日行程内容");
        if (!request.hasValidBudget()) return invalid("请检查预算上限和出行设置，金额需为非负数且最多两位小数，各项费用之和需等于预计总额");
        saved.replace(plan.get("city").textValue(), plan.get("days").intValue(),
                plan.get("totalBudget").decimalValue(), plan.toString());
        return detail(repository.save(saved), plan);
    }

    private ResponseEntity<?> detail(SavedPlan saved, JsonNode plan) {
        return ResponseEntity.ok(Result.ok(Map.of("id", saved.getId(), "plan", plan, "updatedAt", saved.getUpdatedAt())));
    }

    private ResponseEntity<?> invalid(String message) {
        return ResponseEntity.badRequest().body(Result.fail(400, message));
    }

    private ResponseEntity<?> missing() {
        return ResponseEntity.status(404).body(Result.fail(404, "行程不存在"));
    }
}
