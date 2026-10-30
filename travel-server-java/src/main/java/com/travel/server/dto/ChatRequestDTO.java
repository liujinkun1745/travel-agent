package com.travel.server.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;
import jakarta.validation.constraints.Pattern;

/**
 * AI 对话请求
 */
public class ChatRequestDTO {

    @NotBlank(message = "消息不能为空")
    @Size(max = 16000, message = "消息过长")
    private String message;

    @NotBlank(message = "会话ID不能为空")
    @Size(max = 100, message = "会话ID过长")
    @Pattern(regexp = "[A-Za-z0-9_-]+", message = "会话ID格式无效")
    private String sessionId;

    public ChatRequestDTO() {}

    public ChatRequestDTO(String message) {
        this.message = message;
    }

    public String getMessage() { return message; }
    public void setMessage(String message) { this.message = message; }
    public String getSessionId() { return sessionId; }
    public void setSessionId(String sessionId) { this.sessionId = sessionId; }
}
