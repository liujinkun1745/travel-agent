package com.travel.server.service;

import com.fasterxml.jackson.databind.JsonNode;
import com.travel.server.dto.BudgetRequest;
import com.travel.server.dto.RouteRequest;
import com.travel.server.dto.TravelRequestDTO;
import com.travel.server.gateway.AgentGateway;
import com.travel.server.vo.TravelRecommendVO;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;

import java.io.IOException;
import java.util.Map;
import com.travel.server.gateway.OperationContext;
import java.util.ArrayList;
import java.util.List;
import java.util.function.Consumer;

/**
 * 旅游推荐服务
 * 对接 Python Agent 服务（Agent + Memory + RAG + Tool Calling）
 */
@Service
public class TravelService {

    private static final Logger log = LoggerFactory.getLogger(TravelService.class);

    private final AgentGateway agentGateway;

    public TravelService(AgentGateway agentGateway) {
        this.agentGateway = agentGateway;
    }

    public JsonNode routes(RouteRequest request, OperationContext operation) throws IOException {
        return agentGateway.routes(request, operation);
    }

    public JsonNode budget(BudgetRequest request, OperationContext operation) throws IOException {
        return agentGateway.budget(request, operation);
    }

    /**
     * 生成旅游规划 — 通过 Python Agent
     */
    public TravelRecommendVO recommend(TravelRequestDTO request, OperationContext operation) throws IOException {
        var result = new java.util.concurrent.atomic.AtomicReference<TravelRecommendVO>();
        recommendStream(request, ignored -> {}, result::set, operation);
        if (result.get() == null || !Boolean.TRUE.equals(result.get().getSuccess()))
            throw new com.travel.server.gateway.AgentException("INVALID_PLAN", "行程校验失败");
        return result.get();
    }

    /**
     * 流式 AI 对话 — 通过 Python Agent
     */
    public void chat(String message, String sessionId, List<Map<String, String>> history, Consumer<String> chunkConsumer, OperationContext operation) throws IOException {
        agentGateway.chat(message, sessionId, history, chunkConsumer, operation);
    }

    /**
     * 流式旅游规划 — 通过 Python Agent SSE
     */
    public void recommendStream(TravelRequestDTO request,
                                 Consumer<String> progressConsumer,
                                 Consumer<TravelRecommendVO> resultConsumer, OperationContext operation) throws IOException {
        agentGateway.planStream(request,
                progressConsumer,
                resultData -> {
                    TravelRecommendVO vo = parseAgentResponse(resultData);
                    vo.setPreferences(request.getPreferences());
                    vo.setRouteMode(request.getRouteMode());
                    resultConsumer.accept(vo);
                }, operation
        );
    }

    /**
     * 解析 Agent 返回的 JSON → TravelRecommendVO
     */
    private TravelRecommendVO parseAgentResponse(JsonNode node) {
        TravelRecommendVO result = new TravelRecommendVO();

        try {
            boolean success = node.path("success").asBoolean(false);

            if (success) {
                result.setSuccess(true);
                result.setCity(node.path("city").asText());
                // 保留规划请求标识，行程咨询使用独立的聊天会话。
                if (node.has("session_id") && !node.path("session_id").isNull()) {
                    result.setSessionId(node.path("session_id").asText());
                }
                // 使用 has() + asInt() 区分"字段缺失"和"值为 0"
                if (node.has("days") && !node.path("days").isNull()) {
                    result.setDays(node.path("days").asInt());
                }
                if (node.has("totalBudget") && !node.path("totalBudget").isNull()) {
                    result.setTotalBudget(node.path("totalBudget").decimalValue());
                }
                if (node.path("budgetLimit").isNumber()) result.setBudgetLimit(node.get("budgetLimit").decimalValue());
                if (node.path("budgetOptions").isObject()) result.setBudgetOptions(node.get("budgetOptions"));
                if (node.path("budgetEstimate").isObject()) result.setBudgetEstimate(node.get("budgetEstimate"));

                // 解析每日行程
                JsonNode itinerary = node.path("dailyItinerary");
                if (itinerary.isArray()) {
                    List<TravelRecommendVO.DailyItinerary> days = new ArrayList<>();
                    for (JsonNode dayNode : itinerary) {
                        TravelRecommendVO.DailyItinerary day = new TravelRecommendVO.DailyItinerary();
                        day.setDay(dayNode.path("day").asInt());
                        day.setDate(dayNode.path("date").asText());
                        day.setMorning(parseTimeSlot(dayNode.path("morning")));
                        day.setAfternoon(parseTimeSlot(dayNode.path("afternoon")));
                        day.setEvening(parseTimeSlot(dayNode.path("evening")));
                        if (dayNode.path("route").isObject()) day.setRoute(dayNode.get("route"));
                        days.add(day);
                    }
                    result.setDailyItinerary(days);
                }

                // 解析预算明细
                JsonNode budget = node.path("budgetBreakdown");
                TravelRecommendVO.BudgetBreakdown breakdown = new TravelRecommendVO.BudgetBreakdown();
                breakdown.setAccommodation(budget.path("accommodation").decimalValue());
                breakdown.setFood(budget.path("food").decimalValue());
                breakdown.setTransportation(budget.path("transportation").decimalValue());
                breakdown.setTickets(budget.path("tickets").decimalValue());
                breakdown.setOther(budget.path("other").decimalValue());
                result.setBudgetBreakdown(breakdown);

                // 解析 tips / warnings
                result.setTips(jsonArrayToList(node.path("tips")));
                result.setWarnings(jsonArrayToList(node.path("warnings")));

            } else {
                result.setSuccess(false);
                result.setError(node.path("error").asText("未知错误"));
                String raw = node.path("rawResponse").asText(null);
                if (raw != null) {
                    result.setRawResponse(raw);
                }
            }
        } catch (Exception e) {
            log.error("解析 Agent 响应失败", e);
            result.setSuccess(false);
            result.setError("AI 服务返回了无效行程");
        }

        return result;
    }

    private TravelRecommendVO.TimeSlot parseTimeSlot(JsonNode node) {
        if (node == null || node.isNull() || node.isMissingNode()) return null;
        TravelRecommendVO.TimeSlot slot = new TravelRecommendVO.TimeSlot();
        slot.setSpot(node.path("spot").asText());
        slot.setDuration(node.path("duration").asText());
        slot.setTicket(node.path("ticket").asText());
        slot.setTransportation(node.path("transportation").asText());
        slot.setDescription(node.path("description").asText());
        return slot;
    }

    private List<String> jsonArrayToList(JsonNode node) {
        List<String> list = new ArrayList<>();
        if (node != null && node.isArray()) {
            for (JsonNode item : node) {
                list.add(item.asText());
            }
        }
        return list;
    }
}
