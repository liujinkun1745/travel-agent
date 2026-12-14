package com.travel.server.gateway;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.travel.server.controller.TravelController;
import com.travel.server.service.TravelService;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import com.sun.net.httpserver.HttpServer;
import org.junit.jupiter.api.*;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.io.IOException;
import java.util.ArrayList;
import static org.junit.jupiter.api.Assertions.*;

class AgentGatewayTest {
    private HttpServer server;
    private AgentGateway gateway;
    private String events;
    @BeforeEach void setUp() throws Exception {
        server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        server.createContext("/agent/chat", exchange -> {
            byte[] bytes = events.getBytes(StandardCharsets.UTF_8);
            exchange.getResponseHeaders().add("Content-Type", "text/event-stream");
            exchange.sendResponseHeaders(200, bytes.length);
            exchange.getResponseBody().write(bytes);
            exchange.close();
        });
        server.start();
        gateway = new AgentGateway(new ObjectMapper(), "http://127.0.0.1:" + server.getAddress().getPort(), 2, 2, "test-internal-token");
    }
    @AfterEach void stop() { server.stop(0); }
    @Test void bothPlanRoutesForwardPreferencesToAgent() throws Exception {
        var mapper = new ObjectMapper();
        var inputs = new java.util.concurrent.ConcurrentLinkedQueue<String>();
        server.createContext("/agent/plan/stream", exchange -> {
            var input = mapper.readTree(exchange.getRequestBody());
            inputs.add(input.path("user_preferences").asText());
            byte[] bytes = "data: {\"type\":\"error\",\"error\":\"test\",\"code\":\"budget_insufficient\"}\n\n".getBytes(StandardCharsets.UTF_8);
            exchange.getResponseHeaders().add("Content-Type", "text/event-stream");
            exchange.sendResponseHeaders(200, bytes.length);
            exchange.getResponseBody().write(bytes);
            exchange.close();
        });
        var controller = new TravelController(new TravelService(gateway), mapper, null);
        var mvc = MockMvcBuilders.standaloneSetup(controller).build();
        try {
            for (String path : java.util.List.of("/recommend", "/recommend/stream")) {
                var result = mvc.perform(post("/api/travel" + path).contentType("application/json")
                    .content("{\"city\":\"杭州\",\"days\":1,\"budget\":500,\"preferences\":\" 少走路 \"}")).andReturn();
                mvc.perform(asyncDispatch(result));
            }
            assertEquals(java.util.List.of("少走路", "少走路"), java.util.List.copyOf(inputs));
        } finally { controller.destroy(); }
    }
    @Test void upstreamErrorMustNotBecomeSuccess() {
        events = "data: {\"type\":\"error\",\"error\":\"mock failure\",\"code\":\"LLM_ERROR\"}\n\n";
        assertThrows(IOException.class, () -> gateway.chat("hello", "session", java.util.List.of(), ignored -> {}, new OperationContext()));
    }
    @Test void abruptEofMustNotBecomeSuccess() {
        events = "data: {\"type\":\"chunk\",\"content\":\"partial\"}\n\n";
        assertThrows(IOException.class, () -> gateway.chat("hello", "session", java.util.List.of(), ignored -> {}, new OperationContext()));
    }
    @Test void emptyAnswerMustNotBecomeSuccess() {
        events = "data: {\"type\":\"done\"}\n\n";
        assertThrows(IOException.class, () -> gateway.chat("hello", "session", java.util.List.of(), ignored -> {}, new OperationContext()));
    }
    @Test void completedAnswerIsDeliveredOnce() throws Exception {
        events = "data: {\"type\":\"chunk\",\"content\":\"hello\"}\n\ndata: {\"type\":\"done\"}\n\n";
        var chunks = new ArrayList<String>();
        gateway.chat("hello", "session", java.util.List.of(), chunks::add, new OperationContext());
        assertEquals(java.util.List.of("hello"), chunks);
    }
}
