package com.travel.server.controller;

import com.travel.server.entity.ChatMessage;
import com.travel.server.repository.ChatMessageRepository;
import com.travel.server.vo.Result;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.web.bind.annotation.*;

import java.util.List;
import java.util.Map;
import com.travel.server.service.ChatHistoryService;
import org.springframework.data.domain.PageRequest;
import org.springframework.validation.annotation.Validated;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.Max;

@RestController
@RequestMapping("/api/chat")
@Validated
public class ChatHistoryController {

    private final ChatMessageRepository chatMessageRepository;
    private final ChatHistoryService history;

    public ChatHistoryController(ChatMessageRepository chatMessageRepository, ChatHistoryService history) {
        this.chatMessageRepository = chatMessageRepository;
        this.history = history;
    }

    /** 获取当前用户的对话会话列表 */
    @GetMapping("/sessions")
    public Result<?> getSessions(@RequestParam(defaultValue = "0") @Min(0) int page,
                                 @RequestParam(defaultValue = "20") @Min(1) @Max(100) int size) {
        Long userId = getCurrentUserId();
        var result = chatMessageRepository.findSessionSummaries(userId,PageRequest.of(page,size));
        return Result.ok(Map.of("content",result.getContent(),"number",result.getNumber(),
                "size",result.getSize(),"totalElements",result.getTotalElements(),
                "totalPages",result.getTotalPages(),"last",result.isLast()));
    }

    /** 获取某个会话的全部消息 */
    @GetMapping("/sessions/{sessionId}/messages")
    public Result<?> getMessages(@PathVariable String sessionId) {
        Long userId = getCurrentUserId();
        List<ChatMessage> messages = chatMessageRepository
                .findByUserIdAndSessionIdOrderByCreatedAtAsc(userId, sessionId);
        return Result.ok(messages);
    }

    /** 删除某个会话的全部消息 */
    @DeleteMapping("/sessions/{sessionId}")
    public Result<?> deleteSession(@PathVariable String sessionId) {
        Long userId = getCurrentUserId();
        history.delete(userId, sessionId);
        return Result.ok(Map.of("message", "已删除"));
    }

    /** 从 SecurityContext 获取当前用户 ID */
    static Long getCurrentUserId() {
        Object principal = SecurityContextHolder.getContext().getAuthentication().getPrincipal();
        if (principal instanceof Long) return (Long) principal;
        return Long.parseLong(principal.toString());
    }
}
