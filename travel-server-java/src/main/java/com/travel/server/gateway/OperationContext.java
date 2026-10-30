package com.travel.server.gateway;

import okhttp3.Call;
import java.util.concurrent.Future;
import java.util.concurrent.atomic.AtomicBoolean;

/** Cancellation never waits on a transaction or a client output lock. */
public final class OperationContext implements AutoCloseable {
    private final AtomicBoolean cancelled = new AtomicBoolean();
    private volatile Call call;
    private volatile Future<?> future;
    public void checkActive() throws AgentException {
        if (cancelled.get() || Thread.currentThread().isInterrupted())
            throw new AgentException("CANCELLED", "请求已取消");
    }
    public void attach(Call value) throws AgentException {
        call = value;
        if (cancelled.get()) value.cancel();
        checkActive();
    }
    public void attach(Future<?> value) {
        future = value;
        if (cancelled.get()) value.cancel(true);
    }
    public boolean isCancelled() { return cancelled.get(); }
    public void complete() {
        Call current = call;
        if (current != null) current.cancel();
    }
    @Override public void close() {
        cancelled.set(true);
        complete();
        Future<?> task = future;
        if (task != null) task.cancel(true);
    }
}
