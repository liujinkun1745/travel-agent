package com.travel.server.controller;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.travel.server.gateway.OperationContext;
import com.travel.server.service.ChatHistoryService;
import com.travel.server.service.TravelService;
import org.junit.jupiter.api.*;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.test.web.servlet.*;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;
import java.util.List;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.ScheduledThreadPoolExecutor;
import org.springframework.web.servlet.mvc.method.annotation.SseEmitter;
import com.travel.server.gateway.AgentException;
import static org.awaitility.Awaitility.await;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.*;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;

class StreamingLifecycleTest {
    private TravelService travel;
    private ChatHistoryService history;
    private TravelController controller;
    private MockMvc mvc;
    private final CountDownLatch release=new CountDownLatch(1);
    private void initialize(long timeout) throws Exception {
        travel=mock(TravelService.class); history=mock(ChatHistoryService.class);
        when(history.register(anyLong(),anyString())).thenAnswer(ignored->new OperationContext());
        when(history.recentHistory(anyLong(),anyString())).thenReturn(List.of());
        controller=new TravelController(travel,new ObjectMapper(),history);
        // Short deadline exercises the exact production cancellation path without waiting 180 s.
        org.springframework.test.util.ReflectionTestUtils.setField(controller,"timeoutMillis",timeout);
        mvc=MockMvcBuilders.standaloneSetup(controller).build();
        SecurityContextHolder.getContext().setAuthentication(new UsernamePasswordAuthenticationToken(1L,null,List.of()));
    }
    private MvcResult send(String id) throws Exception {
        return mvc.perform(post("/api/travel/chat").contentType("application/json")
                .content("{\"message\":\"hello\",\"sessionId\":\""+id+"\"}")).andReturn();
    }
    @AfterEach void stop() {
        release.countDown(); if(controller!=null)controller.destroy(); SecurityContextHolder.clearContext();
    }
    @Test void rejectsThirtyFirstOutstandingRequestWithoutStartingAnotherModelCall() throws Exception {
        initialize(180000);
        CountDownLatch workers=new CountDownLatch(10);
        doAnswer(invocation->{ workers.countDown(); release.await(); return null; })
                .when(travel).chat(anyString(),anyString(),anyList(),any(),any());
        for(int i=0;i<30;i++)send("queued"+i);
        assertTrue(workers.await(2,TimeUnit.SECONDS));
        MvcResult overflow=send("overflow");
        var response=mvc.perform(asyncDispatch(overflow)).andReturn().getResponse().getContentAsString();
        assertTrue(response.contains("BUSY"),response);
        verify(travel,times(10)).chat(anyString(),anyString(),anyList(),any(),any());
        var sync=mvc.perform(post("/api/travel/recommend").contentType("application/json")
                .content("{\"city\":\"北京\",\"budget\":100,\"days\":1}")).andReturn();
        assertEquals(503,mvc.perform(asyncDispatch(sync)).andReturn().getResponse().getStatus());
        verify(history,never()).savePair(anyLong(),anyString(),anyString(),anyString(),any());
    }
    @Test void deadlineCancelsWorkerAndDoesNotPersistAnswer() throws Exception {
        initialize(50);
        CountDownLatch interrupted=new CountDownLatch(1);
        doAnswer(invocation->{ try {release.await();} catch(InterruptedException e){interrupted.countDown(); throw e;} return null; })
                .when(travel).chat(anyString(),anyString(),anyList(),any(),any());
        MvcResult result=send("timeout");
        result.getAsyncResult(2000);
        var response=mvc.perform(asyncDispatch(result)).andReturn().getResponse().getContentAsString();
        assertTrue(response.contains("TIMEOUT"),response);
        assertTrue(interrupted.await(2,TimeUnit.SECONDS));
        verify(history,never()).savePair(anyLong(),anyString(),anyString(),anyString(),any());
    }
    @Test void nonStreamingBudgetFailureIsReportedAsInfeasibleInput() throws Exception {
        initialize(180000);
        when(travel.recommend(any(),any()))
                .thenThrow(new AgentException("budget_insufficient","预算不足以支付估算住宿费用"));
        var request=mvc.perform(post("/api/travel/recommend").contentType("application/json")
                .content("{\"city\":\"北京\",\"budget\":100,\"days\":3}")).andReturn();
        var response=mvc.perform(asyncDispatch(request)).andReturn().getResponse();
        assertEquals(422,response.getStatus());
        assertTrue(response.getContentAsString(java.nio.charset.StandardCharsets.UTF_8).contains("预算不足"));
    }
    @Test void routeDeadlineCancelsUpstreamAndReleasesWorker() throws Exception {
        initialize(250);
        var cancelled=new CountDownLatch(1);
        when(travel.routes(any(),any())).thenAnswer(invocation->{
            OperationContext operation=invocation.getArgument(1);
            try { release.await(); }
            catch (InterruptedException e) { if (operation.isCancelled()) cancelled.countDown(); throw e; }
            return null;
        });
        var request=mvc.perform(post("/api/travel/routes").contentType("application/json").content("""
                {"city":"北京","mode":"walking","stops":["故宫","景山公园","什刹海"]}
                """)).andReturn();
        request.getAsyncResult(2000);
        assertEquals(504,mvc.perform(asyncDispatch(request)).andReturn().getResponse().getStatus());
        assertTrue(cancelled.await(2,TimeUnit.SECONDS));
    }
    @Test void completionClaimPreventsTimeoutFromWinningDuringAtomicSave() throws Exception {
        initialize(100);
        CountDownLatch saving=new CountDownLatch(1);
        doAnswer(invocation->{
            java.util.function.Consumer<String> chunk=invocation.getArgument(3);
            chunk.accept("answer"); return null;
        }).when(travel).chat(anyString(),anyString(),anyList(),any(),any());
        doAnswer(invocation->{ saving.countDown(); release.await(); return null; })
                .when(history).savePair(anyLong(),anyString(),anyString(),anyString(),any());
        MvcResult result=send("commit-race");
        assertTrue(saving.await(2,TimeUnit.SECONDS));
        ScheduledThreadPoolExecutor timer=(ScheduledThreadPoolExecutor)org.springframework.test.util.ReflectionTestUtils.getField(controller,"deadlines");
        await().atMost(2,TimeUnit.SECONDS).until(()->timer.getCompletedTaskCount()>0);
        release.countDown();
        var response=mvc.perform(asyncDispatch(result)).andReturn().getResponse().getContentAsString();
        assertTrue(response.contains("\"type\":\"done\""),response);
        assertFalse(response.contains("TIMEOUT"),response);
    }
    @Test void blockedClientOutputDoesNotBlockOtherUpstreamCancellations() throws Exception {
        initialize(180000);
        var type=java.util.Arrays.stream(TravelController.class.getDeclaredClasses())
                .filter(c->c.getSimpleName().equals("StreamRequest")).findFirst().orElseThrow();
        var constructor=type.getDeclaredConstructor(TravelController.class,OperationContext.class,Runnable.class);
        constructor.setAccessible(true);
        OperationContext first=new OperationContext(),second=new OperationContext();
        for(var operation:List.of(first,second)) {
            var stream=constructor.newInstance(controller,operation,(Runnable)()->{});
            var emitter=mock(SseEmitter.class);
            doAnswer(invocation->{release.await();return null;}).when(emitter).send(any(SseEmitter.SseEventBuilder.class));
            org.springframework.test.util.ReflectionTestUtils.setField(stream,"emitter",emitter);
            var timer=(java.util.concurrent.ScheduledExecutorService)org.springframework.test.util.ReflectionTestUtils.getField(controller,"deadlines");
            timer.execute(()->org.springframework.test.util.ReflectionTestUtils.invokeMethod(stream,"abort",new AgentException("TIMEOUT","timeout")));
        }
        await().atMost(2,TimeUnit.SECONDS).until(()->first.isCancelled()&&second.isCancelled());
    }
}
