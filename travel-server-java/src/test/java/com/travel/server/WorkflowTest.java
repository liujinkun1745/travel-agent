package com.travel.server;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.sun.net.httpserver.HttpServer;
import org.junit.jupiter.api.*;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.web.client.TestRestTemplate;
import org.springframework.http.*;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.util.*;
import java.util.concurrent.ConcurrentLinkedQueue;
import static org.junit.jupiter.api.Assertions.*;

@SpringBootTest(webEnvironment=SpringBootTest.WebEnvironment.RANDOM_PORT, properties={
    "spring.datasource.url=jdbc:h2:mem:quality-workflow;DB_CLOSE_DELAY=-1",
    "spring.jpa.hibernate.ddl-auto=create-drop",
    "jwt.secret=quality-tests-only-secret-at-least-64-characters-long-never-use-in-production",
    "agent.internal-token=test-internal-token"
})
class WorkflowTest {
    static final ObjectMapper JSON=new ObjectMapper();
    static final ConcurrentLinkedQueue<JsonNode> requests=new ConcurrentLinkedQueue<>();
    static final HttpServer agent=startAgent();
    static HttpServer startAgent() {
        try {
            var server=HttpServer.create(new InetSocketAddress("127.0.0.1",0),0);
            server.createContext("/agent/chat",exchange->{
                assertEquals("test-internal-token",exchange.getRequestHeaders().getFirst("X-Agent-Token"));
                var input=JSON.readTree(exchange.getRequestBody()); requests.add(input);
                String body="data: {\"type\":\"chunk\",\"content\":\"模拟回答\"}\n\ndata: {\"type\":\"done\"}\n\n";
                if (input.path("message").asText().equals("fail"))
                    body="data: {\"type\":\"chunk\",\"content\":\"partial\"}\n\ndata: {\"type\":\"error\",\"error\":\"模拟失败\",\"code\":\"provider_error\"}\n\n";
                byte[] bytes=body.getBytes(StandardCharsets.UTF_8);
                exchange.getResponseHeaders().set("Content-Type","text/event-stream");
                exchange.sendResponseHeaders(200,bytes.length); exchange.getResponseBody().write(bytes); exchange.close();
            });
            server.start(); return server;
        } catch(Exception e) { throw new ExceptionInInitializerError(e); }
    }
    @DynamicPropertySource static void gateway(DynamicPropertyRegistry registry) {
        registry.add("agent.service-url",()->"http://127.0.0.1:"+agent.getAddress().getPort());
    }
    @AfterAll static void stopAgent() { agent.stop(0); }
    @Autowired TestRestTemplate rest;
    @Autowired ObjectMapper mapper;
    private ResponseEntity<String> call(HttpMethod method,String path,String token,Object body) {
        var headers=new HttpHeaders(); headers.setContentType(MediaType.APPLICATION_JSON);
        if(token!=null) headers.setBearerAuth(token);
        return rest.exchange(path,method,new HttpEntity<>(body,headers),String.class);
    }
    private JsonNode data(ResponseEntity<String> response) throws Exception {
        assertEquals(200,response.getStatusCode().value(),response.getBody());
        var node=mapper.readTree(response.getBody()); assertEquals(200,node.path("code").asInt(),response.getBody());
        return node.path("data");
    }
    private String account(String username) throws Exception {
        data(call(HttpMethod.POST,"/api/auth/register",null,Map.of("username",username,"password","test-password")));
        return data(call(HttpMethod.POST,"/api/auth/login",null,Map.of("username",username,"password","test-password"))).path("token").asText();
    }
    @Test void registrationChatHistoryFavoritesIsolationAndDeleteWorkflow() throws Exception {
        String a=account("workflow-a"), b=account("workflow-b");
        requests.clear();
        var answer=call(HttpMethod.POST,"/api/travel/chat",a,Map.of("message","first","sessionId","shared"));
        assertTrue(answer.getBody().contains("\"type\":\"done\""),answer.getBody());
        assertEquals(0,requests.remove().path("history").size());
        answer=call(HttpMethod.POST,"/api/travel/chat",a,Map.of("message","second","sessionId","shared"));
        assertTrue(answer.getBody().contains("\"type\":\"done\""),answer.getBody());
        var history=requests.remove().path("history");
        assertEquals(2,history.size()); assertEquals("first",history.get(0).path("content").asText());
        assertEquals("assistant",history.get(1).path("role").asText());
        call(HttpMethod.POST,"/api/travel/chat",b,Map.of("message","private","sessionId","shared"));
        assertEquals(0,requests.remove().path("history").size());
        var page=data(call(HttpMethod.GET,"/api/chat/sessions?page=0&size=20",a,null));
        assertEquals(1,page.path("totalElements").asInt()); assertEquals(4,page.path("content").get(0).path("messageCount").asInt());
        assertEquals(4,data(call(HttpMethod.GET,"/api/chat/sessions/shared/messages",a,null)).size());
        assertEquals(2,data(call(HttpMethod.GET,"/api/chat/sessions/shared/messages",b,null)).size());
        var favorite=data(call(HttpMethod.POST,"/api/favorites",a,Map.of("question","first","answer","模拟回答")));
        assertEquals(0,data(call(HttpMethod.GET,"/api/favorites",b,null)).size());
        data(call(HttpMethod.DELETE,"/api/favorites/"+favorite.path("id").asLong(),b,null));
        assertEquals(1,data(call(HttpMethod.GET,"/api/favorites",a,null)).size());
        data(call(HttpMethod.DELETE,"/api/chat/sessions/shared",a,null));
        call(HttpMethod.POST,"/api/travel/chat",a,Map.of("message","after delete","sessionId","shared"));
        assertEquals(0,requests.remove().path("history").size());
    }
    @Test void failedStreamDoesNotPersistEitherHalfOrEmitDone() throws Exception {
        String token=account("workflow-fail");
        var response=call(HttpMethod.POST,"/api/travel/chat",token,Map.of("message","fail","sessionId","failed"));
        assertTrue(response.getBody().contains("provider_error"),response.getBody());
        assertFalse(response.getBody().contains("\"type\":\"done\""));
        assertEquals(0,data(call(HttpMethod.GET,"/api/chat/sessions/failed/messages",token,null)).size());
        requests.clear();
    }
    @Test void authenticationValidationAndDisabledConsole() throws Exception {
        assertEquals(401,call(HttpMethod.GET,"/api/chat/sessions",null,null).getStatusCode().value());
        String token=account("workflow-validation");
        assertEquals(400,call(HttpMethod.POST,"/api/travel/chat",token,Map.of("message","hi")).getStatusCode().value());
        assertEquals(400,call(HttpMethod.POST,"/api/travel/recommend",token,Map.of("city","北京","days",1,"budget",100.123)).getStatusCode().value());
        assertEquals(400,call(HttpMethod.GET,"/api/chat/sessions?size=0",token,null).getStatusCode().value());
        assertEquals(404,call(HttpMethod.GET,"/h2-console/",token,null).getStatusCode().value());
        assertEquals(401,call(HttpMethod.GET,"/api/chat/sessions","bad-token",null).getStatusCode().value());
    }
}
