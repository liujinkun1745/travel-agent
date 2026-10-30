package com.travel.server.service;

import com.travel.server.gateway.OperationContext;
import com.travel.server.repository.ChatMessageRepository;
import jakarta.persistence.EntityManagerFactory;
import org.hibernate.SessionFactory;
import org.junit.jupiter.api.*;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.data.domain.PageRequest;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;
import static org.junit.jupiter.api.Assertions.*;

@SpringBootTest(properties = {
    "spring.datasource.url=jdbc:h2:mem:quality-tests;DB_CLOSE_DELAY=-1",
    "spring.jpa.hibernate.ddl-auto=create-drop", "spring.jpa.properties.hibernate.generate_statistics=true",
    "jwt.secret=quality-tests-only-secret-at-least-64-characters-long-never-use-in-production",
    "agent.internal-token=test-internal-token", "logging.level.org.hibernate.stat=OFF"
})
class ChatHistoryServiceTest {
    @Autowired ChatHistoryService history;
    @Autowired ChatMessageRepository repository;
    @Autowired PlatformTransactionManager transactions;
    @Autowired EntityManagerFactory entityManagerFactory;
    @BeforeEach void clean() { repository.deleteAll(); }
    @Test void historyIsUserScopedAndContainsLastTenCompletePairs() throws Exception {
        for (int i = 0; i < 12; i++) history.savePair(1L, "shared", "q"+i, "a"+i, new OperationContext());
        history.savePair(2L, "shared", "private", "secret", new OperationContext());
        var recent = history.recentHistory(1L, "shared");
        assertEquals(20, recent.size());
        assertEquals("q2", recent.get(0).get("content"));
        assertEquals("assistant", recent.get(19).get("role"));
        assertEquals("a11", recent.get(19).get("content"));
        assertEquals(2, history.recentHistory(2L,"shared").size());
    }
    @Test void cancelledOperationDoesNotPersistAnyMessage() {
        var operation = new OperationContext(); operation.close();
        assertThrows(Exception.class, () -> history.savePair(1L,"cancelled","q","a",operation));
        assertEquals(0, repository.count());
    }
    @Test void pairParticipatesInOneTransactionAndRollsBackTogether() {
        new TransactionTemplate(transactions).executeWithoutResult(status -> {
            try { history.savePair(1L,"rollback","q","a",new OperationContext()); }
            catch (Exception e) { throw new RuntimeException(e); }
            assertEquals(2, repository.count());
            status.setRollbackOnly();
        });
        assertEquals(0, repository.count());
    }
    @Test void deletionCancelsInFlightOperationAndPreventsHistoryResurrection() throws Exception {
        var operation = history.register(1L,"deleted");
        history.savePair(1L,"deleted","old","answer",new OperationContext());
        history.delete(1L,"deleted");
        assertTrue(operation.isCancelled());
        assertThrows(Exception.class, () -> history.savePair(1L,"deleted","late","answer",operation));
        assertTrue(history.recentHistory(1L,"deleted").isEmpty());
        history.release(1L,"deleted",operation);
    }
    @Test void summariesUseBoundedQueriesAndPageSize() throws Exception {
        for (int i=0;i<25;i++) history.savePair(1L,"s"+i,"question","answer",new OperationContext());
        history.savePair(2L,"hidden","private","secret",new OperationContext());
        var stats=entityManagerFactory.unwrap(SessionFactory.class).getStatistics(); stats.clear();
        var page=repository.findSessionSummaries(1L,PageRequest.of(0,20));
        assertEquals(25,page.getTotalElements()); assertEquals(20,page.getContent().size());
        assertEquals("answer",page.getContent().get(0).getLastMessage());
        assertEquals(2,page.getContent().get(0).getMessageCount());
        assertTrue(stats.getPrepareStatementCount()<=2,"session list must not query every session");
    }
}
