package com.travel.server.service;

import com.travel.server.entity.ChatMessage;
import com.travel.server.gateway.AgentException;
import com.travel.server.gateway.OperationContext;
import com.travel.server.repository.ChatMessageRepository;
import org.springframework.data.domain.PageRequest;
import org.springframework.stereotype.Service;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;
import java.util.*;
import java.util.concurrent.ConcurrentHashMap;

@Service
public class ChatHistoryService {
    private final ChatMessageRepository repository;
    private final TransactionTemplate transaction;
    private final ConcurrentHashMap<String, OperationContext> active = new ConcurrentHashMap<>();
    public ChatHistoryService(ChatMessageRepository repository, PlatformTransactionManager manager) {
        this.repository = repository; this.transaction = new TransactionTemplate(manager);
    }
    private String key(Long userId, String sessionId) { return userId + ":" + sessionId; }
    public OperationContext register(Long userId, String sessionId) throws AgentException {
        var operation = new OperationContext();
        if (active.putIfAbsent(key(userId,sessionId),operation) != null)
            throw new AgentException("BUSY", "当前会话正在生成，请稍后重试");
        return operation;
    }
    public void release(Long userId, String sessionId, OperationContext operation) {
        active.remove(key(userId,sessionId),operation);
    }
    public List<Map<String,String>> recentHistory(Long userId, String sessionId) {
        // New writes are complete pairs; skip legacy orphaned/unknown-role messages.
        var rows = new ArrayList<>(repository.findByUserIdAndSessionIdOrderByCreatedAtDescIdDesc(
                userId,sessionId,PageRequest.of(0,40)));
        Collections.reverse(rows);
        var pairs = new ArrayList<List<Map<String,String>>>();
        ChatMessage pending = null;
        for (var message : rows) {
            if ("user".equals(message.getRole())) pending = message;
            else if (("ai".equals(message.getRole()) || "assistant".equals(message.getRole())) && pending != null) {
                if (pending.getContent() != null && message.getContent() != null) pairs.add(List.of(
                    Map.of("role","user","content",pending.getContent()),
                    Map.of("role","assistant","content",message.getContent())));
                pending = null;
            }
        }
        return pairs.subList(Math.max(0,pairs.size()-10),pairs.size()).stream().flatMap(List::stream).toList();
    }
    public void savePair(Long userId, String sessionId, String question, String answer,
                         OperationContext operation) throws AgentException {
        if (answer == null || answer.isBlank()) throw new AgentException("EMPTY_RESPONSE","AI 返回了空回答");
        synchronized (operation) {
            operation.checkActive();
            transaction.executeWithoutResult(status -> repository.saveAllAndFlush(List.of(
                    message(userId,sessionId,"user",question), message(userId,sessionId,"ai",answer))));
        }
    }
    private ChatMessage message(Long userId,String sessionId,String role,String content) {
        var message = new ChatMessage();
        message.setUserId(userId); message.setSessionId(sessionId); message.setRole(role); message.setContent(content);
        return message;
    }
    public void delete(Long userId, String sessionId) {
        var operation = active.get(key(userId,sessionId));
        if (operation == null) repository.deleteByUserIdAndSessionId(userId,sessionId);
        else synchronized (operation) {
            operation.close();
            repository.deleteByUserIdAndSessionId(userId,sessionId);
        }
    }
}
