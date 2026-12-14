package com.travel.server.controller;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.travel.server.dto.BudgetRequest;
import com.travel.server.dto.ChatRequestDTO;
import com.travel.server.dto.RouteRequest;
import com.travel.server.dto.TravelRequestDTO;
import com.travel.server.gateway.AgentException;
import com.travel.server.gateway.OperationContext;
import com.travel.server.service.ChatHistoryService;
import com.travel.server.service.TravelService;
import com.travel.server.vo.*;
import jakarta.annotation.PreDestroy;
import jakarta.validation.Valid;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.servlet.mvc.method.annotation.SseEmitter;
import org.springframework.web.context.request.async.DeferredResult;
import java.io.*;
import java.net.SocketTimeoutException;
import java.util.concurrent.*;
import java.util.concurrent.atomic.*;

@RestController
@RequestMapping("/api/travel")
public class TravelController {
    private static final Logger log = LoggerFactory.getLogger(TravelController.class);
    private final TravelService travelService;
    private final ObjectMapper mapper;
    private final ChatHistoryService history;
    private long timeoutMillis = 180_000L;
    private final ThreadPoolExecutor executor = new ThreadPoolExecutor(10,10,0L,TimeUnit.MILLISECONDS,
            new ArrayBlockingQueue<>(20),new ThreadPoolExecutor.AbortPolicy());
    // Only cancellation/state changes run on this thread, never network output.
    private final ScheduledExecutorService deadlines = new ScheduledThreadPoolExecutor(1);
    private final ThreadPoolExecutor deliveries = new ThreadPoolExecutor(2,2,0L,TimeUnit.MILLISECONDS,
            new ArrayBlockingQueue<>(64),new ThreadPoolExecutor.AbortPolicy());

    public TravelController(TravelService service,ObjectMapper mapper,ChatHistoryService history) {
        this.travelService=service; this.mapper=mapper; this.history=history;
    }
    @PostMapping("/recommend")
    public DeferredResult<ResponseEntity<Result<TravelRecommendVO>>> recommend(@Valid @RequestBody TravelRequestDTO request) {
        return submit(operation -> travelService.recommend(request,operation), "AI 服务暂时不可用，请重试");
    }
    @PostMapping("/routes")
    public DeferredResult<ResponseEntity<Result<JsonNode>>> routes(@Valid @RequestBody RouteRequest request) {
        return submit(operation -> travelService.routes(request,operation), "路线服务暂时不可用，请稍后重试");
    }
    @PostMapping("/budget")
    public DeferredResult<ResponseEntity<Result<JsonNode>>> budget(@Valid @RequestBody BudgetRequest request) {
        return submit(operation -> travelService.budget(request,operation), "费用估算暂时不可用，请稍后重试");
    }
    @FunctionalInterface private interface JsonWork<T> { T run(OperationContext operation) throws IOException; }
    private <T> DeferredResult<ResponseEntity<Result<T>>> submit(JsonWork<T> work, String failureMessage) {
        var result=new DeferredResult<ResponseEntity<Result<T>>>(timeoutMillis);
        var operation=new OperationContext();
        var finished=new AtomicBoolean();
        Runnable timeout=()->{
            if (finished.compareAndSet(false,true)) {
                operation.close(); executor.purge();
                result.setResult(ResponseEntity.status(504).body(Result.fail(504,"请求超时，请重试")));
            }
        };
        var deadline=deadlines.schedule(timeout,timeoutMillis,TimeUnit.MILLISECONDS);
        result.onTimeout(timeout);
        result.onError(error->{ if(finished.compareAndSet(false,true)) operation.close(); });
        result.onCompletion(()->{ deadline.cancel(false); operation.complete(); });
        try {
            Future<?> future=executor.submit(()->{
                try {
                    operation.checkActive();
                    var data=work.run(operation);
                    if (finished.compareAndSet(false,true)) {
                        operation.complete(); deadline.cancel(false);
                        result.setResult(ResponseEntity.ok(Result.ok(data)));
                    }
                } catch (Exception error) {
                    if (finished.compareAndSet(false,true)) {
                        operation.close(); deadline.cancel(false);
                        int status = error instanceof AgentException agent && "budget_insufficient".equals(agent.getCode()) ? 422 : 502;
                        String message = error instanceof AgentException agent ? agent.getMessage() : failureMessage;
                        result.setResult(ResponseEntity.status(status).body(Result.fail(status,message)));
                    }
                }
            });
            operation.attach(future);
        } catch (RejectedExecutionException busy) {
            finished.set(true); operation.close(); deadline.cancel(false);
            result.setResult(ResponseEntity.status(503).body(Result.fail(503,"服务繁忙，请稍后重试")));
        }
        return result;
    }
    @PostMapping(value="/recommend/stream",produces=MediaType.TEXT_EVENT_STREAM_VALUE)
    public SseEmitter recommendStream(@Valid @RequestBody TravelRequestDTO request) {
        var stream=new StreamRequest(new OperationContext(),()->{});
        stream.start(()->travelService.recommendStream(request,
            progress->{ var event=new StreamChunkVO(progress); event.setType("progress"); stream.sendUnchecked(event); },
            result->{
                if (!Boolean.TRUE.equals(result.getSuccess()))
                    throw new UncheckedIOException(new AgentException("INVALID_PLAN","行程校验失败"));
                stream.finishUnchecked(new StreamResultVO(result));
            },stream.operation));
        return stream.emitter;
    }
    @PostMapping(value="/chat",produces=MediaType.TEXT_EVENT_STREAM_VALUE)
    public SseEmitter chat(@Valid @RequestBody ChatRequestDTO request) {
        Long userId=ChatHistoryController.getCurrentUserId();
        OperationContext operation;
        try { operation=history.register(userId,request.getSessionId()); }
        catch (AgentException e) {
            var stream=new StreamRequest(new OperationContext(),()->{}); stream.fail(e); return stream.emitter;
        }
        var stream=new StreamRequest(operation,()->history.release(userId,request.getSessionId(),operation));
        stream.start(()->{
            var prior=history.recentHistory(userId,request.getSessionId());
            operation.checkActive();
            var answer=new StringBuilder();
            travelService.chat(request.getMessage(),request.getSessionId(),prior,chunk->{
                stream.sendUnchecked(new StreamChunkVO(chunk)); answer.append(chunk);
            },operation);
            // Completion claims the winner before the transaction, not afterwards.
            stream.beginCompletion();
            history.savePair(userId,request.getSessionId(),request.getMessage(),answer.toString(),operation);
            stream.finishClaimed(new StreamDoneVO());
        });
        return stream.emitter;
    }
    @FunctionalInterface private interface Work { void run() throws Exception; }

    private final class StreamRequest {
        final OperationContext operation;
        final SseEmitter emitter=new SseEmitter(timeoutMillis);
        // 0=open, 1=successful model claimed atomic completion, 2=terminal.
        final AtomicInteger phase=new AtomicInteger();
        final AtomicBoolean heartbeatPending=new AtomicBoolean();
        final Runnable cleanup;
        volatile ScheduledFuture<?> deadline;
        volatile ScheduledFuture<?> heartbeat;
        StreamRequest(OperationContext operation,Runnable cleanup) {
            this.operation=operation; this.cleanup=cleanup;
            emitter.onTimeout(()->abort(new AgentException("TIMEOUT","请求超时，请重试")));
            emitter.onError(error->cancel());
            emitter.onCompletion(this::cancel);
        }
        void start(Work work) {
            deadline=deadlines.schedule(()->abort(new AgentException("TIMEOUT","请求超时，请重试")),timeoutMillis,TimeUnit.MILLISECONDS);
            heartbeat=deadlines.scheduleAtFixedRate(()->{
                if (phase.get()!=0 || !heartbeatPending.compareAndSet(false,true)) return;
                deliver(()->{
                    try { if (phase.get()==0) emitter.send(SseEmitter.event().comment("keepalive")); }
                    catch (Exception disconnected) { cancel(); }
                    finally { heartbeatPending.set(false); }
                });
            },10,10,TimeUnit.SECONDS);
            try {
                Future<?> future=executor.submit(()->{
                    try { operation.checkActive(); work.run(); }
                    catch (Exception error) { fail(error); }
                });
                operation.attach(future);
            } catch (RejectedExecutionException e) { fail(new AgentException("BUSY","服务繁忙，请稍后重试")); }
        }
        void deliver(Runnable write) {
            try { deliveries.execute(write); }
            catch (RejectedExecutionException saturated) { heartbeatPending.set(false); }
        }
        void send(Object event) throws IOException {
            operation.checkActive();
            if (phase.get()!=0) throw new AgentException("CANCELLED","请求已结束");
            emitter.send(SseEmitter.event().name("message").data(mapper.writeValueAsString(event)));
        }
        void sendUnchecked(Object event) {
            try { send(event); } catch (IOException e) { throw new UncheckedIOException(e); }
        }
        void beginCompletion() throws IOException {
            operation.checkActive();
            if (!phase.compareAndSet(0,1)) throw new AgentException("CANCELLED","请求已结束");
        }
        void finishClaimed(Object event) throws IOException {
            if (!phase.compareAndSet(1,2)) throw new AgentException("CANCELLED","请求已结束");
            release(false);
            try {
                emitter.send(SseEmitter.event().name("message").data(mapper.writeValueAsString(event)));
                emitter.complete();
            } catch (IOException|IllegalStateException e) { emitter.completeWithError(e); throw e; }
        }
        void finishUnchecked(Object event) {
            try { beginCompletion(); finishClaimed(event); }
            catch (IOException e) { throw new UncheckedIOException(e); }
        }
        void writeError(Throwable error) {
            if (error instanceof UncheckedIOException wrapped) error=wrapped.getCause();
            String code="UPSTREAM_ERROR", message="AI 服务暂时不可用，请重试";
            if (error instanceof AgentException agent) { code=agent.getCode(); message=agent.getMessage(); }
            else if (error instanceof SocketTimeoutException || error instanceof InterruptedIOException) {
                code="TIMEOUT"; message="请求超时，请重试";
            }
            log.warn("AI request failed: {} ({})",code,error.getClass().getSimpleName());
            try {
                emitter.send(SseEmitter.event().name("message").data(mapper.writeValueAsString(new StreamErrorVO(code,message))));
                emitter.complete();
            } catch (Exception disconnected) { emitter.completeWithError(disconnected); }
        }
        // Only worker/initial submission failure may abort a claimed completion.
        void fail(Throwable error) {
            if (phase.getAndSet(2)==2) return;
            release(true);
            deliver(()->writeError(error));
        }
        void abort(Throwable error) {
            if (!phase.compareAndSet(0,2)) return;
            release(true);
            deliver(()->writeError(error));
        }
        void cancel() {
            if (!phase.compareAndSet(0,2)) return;
            release(true);
        }
        void release(boolean abort) {
            if(abort) operation.close(); else operation.complete();
            ScheduledFuture<?> task=deadline;
            if (task!=null) task.cancel(false);
            ScheduledFuture<?> pulse=heartbeat;
            if (pulse!=null) pulse.cancel(false);
            executor.purge(); cleanup.run();
        }
    }
    @PreDestroy public void destroy() {
        executor.shutdownNow(); deadlines.shutdownNow(); deliveries.shutdownNow();
    }
}
