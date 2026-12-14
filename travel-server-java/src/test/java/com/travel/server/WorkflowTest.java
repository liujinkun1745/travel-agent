package com.travel.server;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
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
            server.createContext("/agent/routes",exchange->{
                var input=JSON.readTree(exchange.getRequestBody());
                requests.add(input);
                boolean fail="失败样例".equals(input.path("city").asText());
                var result="auto".equals(input.path("mode").asText())
                        ? Map.of("mode","auto","provider","amap","status","ok","stops",input.path("stops"),
                          "issues",List.of(),"points",List.of(Map.of("lat",22.55),Map.of("lat",22.54)),
                          "options",List.of(Map.of("mode","transit","seconds",660,"walkMeters",283),
                                            Map.of("mode","walking","seconds",1200)),
                          "recommended",0,"reason","公交直达")
                        : Map.of("mode",input.path("mode"),"provider","fake",
                          "status","ok","points",input.path("stops"),"order",List.of(1,0,2));
                byte[] bytes=fail ? "internal map error with private address".getBytes(StandardCharsets.UTF_8)
                        : JSON.writeValueAsBytes(result);
                exchange.getResponseHeaders().set("Content-Type","application/json");
                boolean authenticated="test-internal-token".equals(exchange.getRequestHeaders().getFirst("X-Agent-Token"));
                exchange.sendResponseHeaders(!authenticated ? 401 : fail ? 503 : 200,bytes.length);
                exchange.getResponseBody().write(bytes);
                exchange.close();
            });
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
    private ObjectNode itinerary() {
        var slot = Map.of("spot","故宫","duration","2小时","ticket","60元","transportation","地铁","description","提前预约");
        return mapper.valueToTree(Map.of(
            "success",true, "city","北京", "days",1, "totalBudget",100.25,
            "dailyItinerary",List.of(Map.of("day",1,"date","第1天","morning",slot,"afternoon",slot,"evening",slot)),
            "budgetBreakdown",Map.of("accommodation",0,"food",30.25,"transportation",10,"tickets",60,"other",0),
            "tips",List.of("穿舒适的鞋"),"warnings",List.of("核实开放时间"),"sessionId","test-plan","preferences","轻松游"));
    }
    @Test void routeCheckUsesAuthenticatedAgentAndValidatedDayInput() throws Exception {
        String token=account("route-check");
        String path="/api/travel/routes";
        var body=new HashMap<String,Object>(Map.of("city","北京","mode","walking",
            "stops",List.of("景山公园","故宫","什刹海"),"base","前门","locked",List.of(2)));
        requests.clear();
        assertEquals(401,call(HttpMethod.POST,path,null,body).getStatusCode().value());
        for (var invalid : List.of(Map.of("mode","flying"), Map.of("stops",List.of("故宫","景山")),
                Map.of("stops",List.of("故宫"," ", "什刹海")), Map.of("city"," "), Map.of("base","名".repeat(101)),
                Map.of("locked",List.of(3)), Map.of("locked",List.of(1,1)), Map.of("locked",List.of(1.5)))) {
            var bad=new HashMap<>(body);
            bad.putAll(invalid);
            assertEquals(400,call(HttpMethod.POST,path,token,bad).getStatusCode().value(),invalid.toString());
        }
        assertEquals(400,call(HttpMethod.POST,"/api/travel/recommend",token,
                Map.of("city","北京","budget",500,"days",1,"routeMode","invalid")).getStatusCode().value());
        assertTrue(requests.isEmpty());
        var route=data(call(HttpMethod.POST,path,token,body));
        assertEquals(mapper.valueToTree(body),requests.remove());
        assertEquals("fake",route.path("provider").asText());
        assertEquals(2,route.at("/order/2").asInt());
        body.remove("base");
        body.remove("locked");
        data(call(HttpMethod.POST,path,token,body));
        assertEquals(mapper.valueToTree(body),requests.remove());
        body.put("city","失败样例");
        var failed=call(HttpMethod.POST,path,token,body);
        assertEquals(502,failed.getStatusCode().value());
        assertFalse(failed.getBody().contains("private address"));
    }
    @Test void automaticRoutesCompareModesForOneDistinctPairOnly() throws Exception {
        String token=account("route-segment");
        String path="/api/travel/routes";
        var body=Map.<String,Object>of("city","深圳","mode","auto","stops",List.of("莲花山公园","深圳博物馆"));
        requests.clear();
        assertEquals(401,call(HttpMethod.POST,path,null,body).getStatusCode().value());
        for (var invalid : List.of(Map.of("stops",List.of("莲花山公园")),
                Map.of("stops",List.of("莲花山公园","深圳博物馆","深圳湾公园")),
                Map.of("stops",List.of("莲花山公园"," 莲花山公园 ")), Map.of("stops",List.of("莲花山公园"," ")),
                Map.of("stops",Arrays.asList("莲花山公园",null)), Map.of("base","深圳北站"), Map.of("locked",List.of(1)))) {
            var bad=new HashMap<>(body);
            bad.putAll(invalid);
            assertEquals(400,call(HttpMethod.POST,path,token,bad).getStatusCode().value(),invalid.toString());
        }
        assertTrue(requests.isEmpty());
        var route=data(call(HttpMethod.POST,path,token,body));
        assertEquals(mapper.valueToTree(body),requests.remove());
        assertEquals("amap",route.path("provider").asText());
        assertEquals(0,route.path("recommended").asInt(-1));
        assertEquals(283,route.at("/options/0/walkMeters").asInt());
        assertEquals("walking",route.at("/options/1/mode").asText());
    }
    @Test void budgetRecalculationOnlyForwardsValidItineraryInputsToLocalAgent() throws Exception {
        String token=account("budget-check");
        String path="/api/travel/budget";
        var body=(ObjectNode)mapper.readTree("""
            {"city":"都江堰","budget":3000.25,"budgetOptions":{"people":2,"rooms":1,"tier":"comfort"},
             "days":[{"stops":[{"spot":"青城山","ticket":"待核实"},{"spot":"灌县古城","ticket":"免费"},
                               {"spot":"南桥","ticket":"免费"}],
                      "legs":[{"mode":"taxi","cost":22.25},null]}]}
            """);
        requests.clear();
        assertEquals(401,call(HttpMethod.POST,path,null,body).getStatusCode().value());
        for (var invalid : List.of(body.deepCopy().put("budget",100.001), body.deepCopy().put("budget",99),
                body.deepCopy().put("budget",1000001), body.deepCopy().put("city"," "),
                body.deepCopy().putNull("budgetOptions"), body.deepCopy().putNull("days"))) {
            assertEquals(400,call(HttpMethod.POST,path,token,invalid).getStatusCode().value());
        }
        for (var field : List.of("legs","stops")) {
            var invalid=body.deepCopy();
            invalid.withArray("/days/0/"+field).remove(0);
            assertEquals(400,call(HttpMethod.POST,path,token,invalid).getStatusCode().value());
        }
        for (var cost : List.of(-1,2.011,1000001)) {
            var invalid=body.deepCopy();
            ((ObjectNode)invalid.at("/days/0/legs/0")).put("cost",cost.doubleValue());
            assertEquals(400,call(HttpMethod.POST,path,token,invalid).getStatusCode().value());
        }
        var invalidMode=body.deepCopy();
        ((ObjectNode)invalidMode.at("/days/0/legs/0")).put("mode","auto");
        assertEquals(400,call(HttpMethod.POST,path,token,invalidMode).getStatusCode().value());
        assertTrue(requests.isEmpty());
        agent.createContext("/agent/budget",exchange->{
            var input=mapper.readTree(exchange.getRequestBody());
            requests.add(input);
            var response=Map.of("budgetLimit",input.get("budget"),"budgetOptions",input.get("budgetOptions"),
                    "totalBudget",142.25,"budgetBreakdown",Map.of("accommodation",0,"food",120,
                            "transportation",22.25,"tickets",0,"other",0),"budgetEstimate",Map.of("pending",1));
            byte[] bytes=mapper.writeValueAsBytes(response);
            boolean authenticated="test-internal-token".equals(exchange.getRequestHeaders().getFirst("X-Agent-Token"));
            exchange.getResponseHeaders().set("Content-Type","application/json");
            exchange.sendResponseHeaders(authenticated ? 200 : 401,bytes.length);
            exchange.getResponseBody().write(bytes);
            exchange.close();
        });
        try {
            var result=data(call(HttpMethod.POST,path,token,body));
            assertEquals(body,requests.remove());
            assertEquals(142.25,result.path("totalBudget").asDouble());
            assertEquals(3000.25,result.path("budgetLimit").asDouble());
            assertEquals(1,result.at("/budgetEstimate/pending").asInt());
            assertTrue(requests.isEmpty());
        } finally {
            agent.removeContext("/agent/budget");
        }
    }
    @Test void invalidGroupSettingsCannotBeUsedForPlanningRepricingOrSaving() throws Exception {
        String token=account("budget-options");
        var planning=Map.of("city","北京","budget",3000,"days",1);
        var stop=Map.of("spot","故宫","ticket","60元");
        var days=List.of(Map.of("stops",List.of(stop,stop,stop),"legs",Arrays.asList(null,null)));
        var valid=Map.of("people",2,"rooms",1,"tier","comfort");
        requests.clear();
        for (var change : List.of(Map.of("people",0),Map.of("people",21),Map.of("people",2.5),
                Map.of("rooms",0),Map.of("rooms",3),Map.of("rooms",1.5),Map.of("tier","unknown"))) {
            var options=new HashMap<String,Object>(valid);
            options.putAll(change);
            var body=new HashMap<String,Object>(planning);
            body.put("budgetOptions",options);
            assertEquals(400,call(HttpMethod.POST,"/api/travel/recommend",token,body).getStatusCode().value());
            body.put("days",days);
            assertEquals(400,call(HttpMethod.POST,"/api/travel/budget",token,body).getStatusCode().value());
            var plan=itinerary();
            plan.set("budgetOptions",mapper.valueToTree(options));
            assertEquals(400,call(HttpMethod.POST,"/api/plans",token,Map.of("plan",plan)).getStatusCode().value());
        }
        assertTrue(requests.isEmpty());
        var plan=itinerary().put("budgetLimit",100);
        plan.set("budgetOptions",mapper.valueToTree(valid));
        var saved=data(call(HttpMethod.POST,"/api/plans",token,Map.of("plan",plan)));
        String path="/api/plans/"+saved.path("id").asLong();
        for (double limit : new double[]{99.99,100.001,1000001}) {
            var invalid=plan.deepCopy().put("budgetLimit",limit);
            assertEquals(400,call(HttpMethod.PUT,path,token,Map.of("plan",invalid)).getStatusCode().value());
        }
        assertEquals(plan,data(call(HttpMethod.GET,path,token,null)).path("plan"));
    }
    @Test void generatedRouteIsOptionalAndSurvivesSaving() throws Exception {
        String token=account("route-plan");
        var generated=itinerary();
        var route=mapper.readTree("""
            {"mode":"walking","provider":"test","status":"ok","points":[{"lat":39.93}],"seconds":1020}
            """);
        ((ObjectNode)generated.at("/dailyItinerary/0")).set("route",route);
        agent.createContext("/agent/plan/stream",exchange->{
            var input=mapper.readTree(exchange.getRequestBody());
            requests.add(input);
            byte[] bytes=("data: "+mapper.writeValueAsString(Map.of("type","result","data",generated))+"\n\n")
                    .getBytes(StandardCharsets.UTF_8);
            exchange.getResponseHeaders().set("Content-Type","text/event-stream");
            exchange.sendResponseHeaders(200,bytes.length);
            exchange.getResponseBody().write(bytes);
            exchange.close();
        });
        try {
            requests.clear();
            var body=Map.of("city","北京","days",1,"budget",500,"routeMode","walking");
            var plan=data(call(HttpMethod.POST,"/api/travel/recommend",token,body));
            assertEquals("walking",requests.remove().path("route_mode").asText());
            assertEquals("walking",plan.path("routeMode").asText());
            assertEquals(route,plan.at("/dailyItinerary/0/route"));
            var streamed=call(HttpMethod.POST,"/api/travel/recommend/stream",token,body);
            var frame=streamed.getBody().lines().filter(line->line.startsWith("data:")).findFirst().orElseThrow();
            assertEquals("walking",requests.remove().path("route_mode").asText());
            assertEquals(plan,mapper.readTree(frame.substring(5)).path("data"));
            var saved=data(call(HttpMethod.POST,"/api/plans",token,Map.of("plan",plan)));
            var reopened=data(call(HttpMethod.GET,"/api/plans/"+saved.path("id").asLong(),token,null));
            assertEquals(plan,reopened.path("plan"));
            ((ObjectNode)generated.at("/dailyItinerary/0")).remove("route");
            var automatic=data(call(HttpMethod.POST,"/api/travel/recommend",token,
                    Map.of("city","北京","days",1,"budget",500,"routeMode","auto")));
            assertEquals("auto",requests.remove().path("route_mode").asText());
            assertEquals("auto",automatic.path("routeMode").asText());
            assertFalse(automatic.at("/dailyItinerary/0").has("route"));
            var legacy=data(call(HttpMethod.POST,"/api/travel/recommend",token,Map.of("city","北京","days",1,"budget",500)));
            assertFalse(requests.remove().has("route_mode"));
            assertFalse(legacy.has("routeMode"));
            assertFalse(legacy.at("/dailyItinerary/0").has("route"));
            assertFalse(legacy.has("budgetOptions"));
            var options=mapper.readTree("{\"people\":2,\"rooms\":1,\"tier\":\"economy\"}");
            generated.put("budgetLimit",500.55);
            generated.set("budgetOptions",options);
            generated.putObject("budgetEstimate").put("pending",1);
            var priced=data(call(HttpMethod.POST,"/api/travel/recommend",token,
                    Map.of("city","北京","days",1,"budget",500.55,"budgetOptions",options)));
            assertEquals(options,requests.remove().path("budget_options"));
            assertEquals(500.55,priced.path("budgetLimit").asDouble());
            assertEquals(100.25,priced.path("totalBudget").asDouble());
            assertEquals(options,priced.path("budgetOptions"));
            assertEquals(1,priced.at("/budgetEstimate/pending").asInt());
        } finally {
            agent.removeContext("/agent/plan/stream");
        }
    }
    @Test void savedPlansArePrivateEditableAndOrderedByLastChange() throws Exception {
        String a=account("plan-owner"), b=account("plan-visitor");
        var plan=itinerary();
        var body=Map.of("plan",plan);
        assertEquals(401,call(HttpMethod.POST,"/api/plans",null,body).getStatusCode().value());
        var first=data(call(HttpMethod.POST,"/api/plans",a,body));
        long id=first.path("id").asLong();
        assertTrue(id>0);
        assertEquals(plan,first.path("plan"));
        String path="/api/plans/"+id;
        assertEquals(plan,data(call(HttpMethod.GET,path,a,null)).path("plan"));
        assertEquals(0,data(call(HttpMethod.GET,"/api/plans",b,null)).path("content").size());
        for (var method : List.of(HttpMethod.GET,HttpMethod.PUT,HttpMethod.DELETE)) {
            var denied=call(method,path,b,method==HttpMethod.PUT ? body : null);
            var missing=call(method,"/api/plans/99999999",b,method==HttpMethod.PUT ? body : null);
            assertEquals(404,denied.getStatusCode().value());
            assertEquals(404,missing.getStatusCode().value());
            assertEquals(missing.getBody(),denied.getBody());
        }
        assertEquals(plan,data(call(HttpMethod.GET,path,a,null)).path("plan"));
        var second=data(call(HttpMethod.POST,"/api/plans",a,Map.of("plan",itinerary().put("city","上海"))));
        assertEquals(second.path("id"),data(call(HttpMethod.GET,"/api/plans",a,null)).at("/content/0/id"));
        ((ObjectNode)plan.at("/dailyItinerary/0/evening")).put("spot","后海");
        var changed=data(call(HttpMethod.PUT,path,a,body));
        assertEquals(id,changed.path("id").asLong());
        assertEquals(plan,changed.path("plan"));
        assertEquals(plan,data(call(HttpMethod.GET,path,a,null)).path("plan"));
        var page=data(call(HttpMethod.GET,"/api/plans?size=1",a,null));
        assertEquals(0,page.path("number").asInt(-1));
        assertFalse(page.path("last").asBoolean(true));
        assertEquals(1,page.path("content").size());
        var summary=page.at("/content/0");
        assertEquals(id,summary.path("id").asLong());
        assertEquals("北京",summary.path("city").asText());
        assertEquals(1,summary.path("days").asInt());
        assertEquals(100.25,summary.path("totalBudget").asDouble());
        assertFalse(summary.path("updatedAt").asText().isEmpty());
        assertFalse(summary.has("plan"));
        var next=data(call(HttpMethod.GET,"/api/plans?page=1&size=1",a,null));
        assertTrue(next.path("last").asBoolean());
        assertEquals(second.path("id"),next.at("/content/0/id"));
        data(call(HttpMethod.DELETE,path,a,null));
        assertEquals(404,call(HttpMethod.GET,path,a,null).getStatusCode().value());
        assertEquals(1,data(call(HttpMethod.GET,"/api/plans",a,null)).path("content").size());
    }
    @Test void invalidPlanOrBudgetCannotCreateOrOverwriteSavedData() throws Exception {
        String token=account("plan-validation");
        var original=itinerary();
        long id=data(call(HttpMethod.POST,"/api/plans",token,Map.of("plan",original))).path("id").asLong();
        String path="/api/plans/"+id;
        var noSpot=itinerary();
        ((ObjectNode)noSpot.at("/dailyItinerary/0/morning")).remove("spot");
        var negative=itinerary().put("totalBudget",99.25);
        ((ObjectNode)negative.get("budgetBreakdown")).put("other",-1);
        var tooPrecise=itinerary().put("totalBudget",100.251);
        ((ObjectNode)tooPrecise.get("budgetBreakdown")).put("other",0.001);
        var oversized=itinerary();
        ((ObjectNode)oversized.at("/dailyItinerary/0/morning")).put("description","文".repeat(100000));
        for (var invalid : List.of(itinerary().put("success",false),itinerary().put("days",2),noSpot,
                itinerary().put("totalBudget",300),negative,tooPrecise,oversized)) {
            var body=Map.of("plan",invalid);
            assertEquals(400,call(HttpMethod.POST,"/api/plans",token,body).getStatusCode().value());
            assertEquals(400,call(HttpMethod.PUT,path,token,body).getStatusCode().value());
        }
        assertEquals(400,call(HttpMethod.POST,"/api/plans",token,Map.of()).getStatusCode().value());
        assertEquals(400,call(HttpMethod.GET,"/api/plans?size=0",token,null).getStatusCode().value());
        assertEquals(1,data(call(HttpMethod.GET,"/api/plans",token,null)).path("content").size());
        assertEquals(original,data(call(HttpMethod.GET,path,token,null)).path("plan"));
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
