package com.travel.server.gateway;

import com.fasterxml.jackson.databind.DeserializationFeature;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.travel.server.dto.BudgetRequest;
import com.travel.server.dto.RouteRequest;
import com.travel.server.dto.TravelRequestDTO;
import okhttp3.*;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.*;
import java.util.concurrent.TimeUnit;
import java.util.function.Consumer;

@Component
public class AgentGateway {
    private final OkHttpClient client;
    private final ObjectMapper mapper;
    private final String baseUrl;
    private final String token;

    public AgentGateway(ObjectMapper mapper,
                        @Value("${agent.service-url:http://127.0.0.1:5000}") String baseUrl,
                        @Value("${agent.connect-timeout:10}") int connectTimeout,
                        @Value("${agent.read-timeout:180}") int readTimeout,
                        @Value("${agent.internal-token}") String token) {
        if (token == null || token.isBlank()) throw new IllegalArgumentException("AGENT_INTERNAL_TOKEN 必须配置");
        this.mapper = mapper.copy().enable(DeserializationFeature.USE_BIG_DECIMAL_FOR_FLOATS);
        this.baseUrl = baseUrl.replaceAll("/+$", "");
        this.token = token;
        this.client = new OkHttpClient.Builder().connectTimeout(connectTimeout, TimeUnit.SECONDS)
                .readTimeout(readTimeout, TimeUnit.SECONDS).callTimeout(180, TimeUnit.SECONDS).build();
    }

    private Call request(String path, Object body, OperationContext operation) throws IOException {
        operation.checkActive();
        Request request = new Request.Builder().url(baseUrl + path)
                .header("X-Agent-Token", token).header("Accept", "text/event-stream, application/json")
                .post(RequestBody.create(mapper.writeValueAsString(body), MediaType.get("application/json"))).build();
        Call call = client.newCall(request);
        operation.attach(call);
        return call;
    }

    private Map<String, Object> planBody(TravelRequestDTO plan) {
        var body = new HashMap<String, Object>();
        body.put("city", plan.getCity());
        body.put("budget", plan.getBudget());
        body.put("days", plan.getDays());
        body.put("session_id", UUID.randomUUID().toString());
        if (plan.getPreferences() != null && !plan.getPreferences().isBlank()) {
            body.put("user_preferences", plan.getPreferences());
        }
        if (plan.getRouteMode() != null) body.put("route_mode", plan.getRouteMode());
        if (plan.getBudgetOptions() != null) body.put("budget_options", plan.getBudgetOptions());
        return body;
    }

    public JsonNode budget(BudgetRequest input, OperationContext operation) throws IOException {
        try (Response response = request("/agent/budget", input, operation).execute()) {
            if (!response.isSuccessful() || response.body() == null)
                throw new AgentException("BUDGET_UNAVAILABLE", "费用估算暂时不可用，请稍后重试");
            JsonNode result = mapper.readTree(response.body().byteStream());
            operation.checkActive();
            if (result == null || !result.path("totalBudget").isNumber() || !result.path("budgetBreakdown").isObject()
                    || !result.path("budgetEstimate").isObject() || !input.budgetOptions().equals(result.path("budgetOptions"))
                    || !result.path("budgetLimit").isNumber() || input.budget().compareTo(result.path("budgetLimit").decimalValue()) != 0)
                throw new AgentException("INVALID_BUDGET", "费用估算结果无效，请重试");
            return result;
        }
    }

    public JsonNode routes(RouteRequest input, OperationContext operation) throws IOException {
        try (Response response = request("/agent/routes", input, operation).execute()) {
            if (!response.isSuccessful() || response.body() == null)
                throw new AgentException("ROUTE_UNAVAILABLE", "路线服务暂时不可用，请稍后重试");
            JsonNode route = mapper.readTree(response.body().byteStream());
            operation.checkActive();
            if (route == null || !input.mode().equals(route.path("mode").textValue())
                    || !route.path("status").isTextual())
                throw new AgentException("INVALID_ROUTE", "路线服务返回的数据无效");
            return route;
        }
    }

    public void chat(String message, String sessionId, List<Map<String, String>> history,
                     Consumer<String> chunks, OperationContext operation) throws IOException {
        var body = new HashMap<String, Object>();
        body.put("message", message); body.put("session_id", sessionId); body.put("history", history);
        StringBuilder answer = new StringBuilder();
        try (Response response = request("/agent/chat", body, operation).execute()) {
            consume(response, operation, node -> {
                String type = node.path("type").asText();
                if ("chunk".equals(type)) {
                    String text = node.path("content").asText("");
                    if (answer.length() + text.length() > 20_000)
                        throw new AgentException("UPSTREAM_PROTOCOL", "AI 回复过长");
                    answer.append(text); chunks.accept(text);
                    return false;
                }
                if ("done".equals(type)) {
                    if (answer.toString().isBlank()) throw new AgentException("EMPTY_RESPONSE", "AI 返回了空回答");
                    return true;
                }
                throw new AgentException("UPSTREAM_PROTOCOL", "AI 服务返回了无效事件");
            });
        } catch (UncheckedIOException e) { throw e.getCause(); }
    }

    public void planStream(TravelRequestDTO plan,
                           Consumer<String> progress, Consumer<JsonNode> result,
                           OperationContext operation) throws IOException {
        try (Response response = request("/agent/plan/stream", planBody(plan), operation).execute()) {
            consume(response, operation, node -> {
                switch (node.path("type").asText()) {
                    case "progress": progress.accept(node.path("message").asText("")); return false;
                    case "result":
                        JsonNode data = node.path("data");
                        if (!data.path("success").asBoolean(false))
                            throw new AgentException("INVALID_PLAN", data.path("error").asText("行程校验失败"));
                        result.accept(data); return true;
                    default: throw new AgentException("UPSTREAM_PROTOCOL", "AI 服务返回了无效事件");
                }
            });
        } catch (UncheckedIOException e) { throw e.getCause(); }
    }

    @FunctionalInterface private interface EventHandler { boolean accept(JsonNode event) throws IOException; }

    private void consume(Response response, OperationContext operation, EventHandler handler) throws IOException {
        checkResponse(response);
        try (BufferedReader reader = new BufferedReader(new InputStreamReader(
                Objects.requireNonNull(response.body()).byteStream(), StandardCharsets.UTF_8))) {
            StringBuilder event = new StringBuilder();
            String line;
            while ((line = reader.readLine()) != null) {
                operation.checkActive();
                if (line.isEmpty()) {
                    if (event.length() == 0) continue;
                    JsonNode node;
                    try { node = mapper.readTree(event.toString()); }
                    catch (IOException e) { throw new AgentException("UPSTREAM_PROTOCOL", "AI 服务返回了无效数据"); }
                    event.setLength(0);
                    if (node == null || !node.isObject()) throw new AgentException("UPSTREAM_PROTOCOL", "AI 服务返回了无效数据");
                    if ("error".equals(node.path("type").asText())) {
                        String code = node.path("code").asText("UPSTREAM_ERROR");
                        if (!code.matches("[A-Za-z_][A-Za-z0-9_]{1,39}")) code = "UPSTREAM_ERROR";
                        throw new AgentException(code, node.path("error").asText(node.path("message").asText("AI 服务暂时不可用")));
                    }
                    if (handler.accept(node)) return;
                } else if (line.startsWith("data:")) {
                    if (event.length() > 1_000_000) throw new AgentException("UPSTREAM_PROTOCOL", "AI 数据帧过长");
                    if (event.length() > 0) event.append('\n');
                    String value = line.substring(5);
                    event.append(value.startsWith(" ") ? value.substring(1) : value);
                }
            }
        }
        throw new AgentException("UPSTREAM_EOF", "AI 连接中断，请重试");
    }

    private void checkResponse(Response response) throws IOException {
        if (!response.isSuccessful()) throw new AgentException("UPSTREAM_HTTP", "AI 服务请求失败（HTTP " + response.code() + "）");
        if (response.body() == null) throw new AgentException("EMPTY_RESPONSE", "AI 服务未返回数据");
    }
}
