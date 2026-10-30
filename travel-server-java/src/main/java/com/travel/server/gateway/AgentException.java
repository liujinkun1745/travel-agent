package com.travel.server.gateway;

import java.io.IOException;

/** Stable error classification without raw provider responses. */
public class AgentException extends IOException {
    private final String code;
    public AgentException(String code, String message) { super(message); this.code = code; }
    public String getCode() { return code; }
}
