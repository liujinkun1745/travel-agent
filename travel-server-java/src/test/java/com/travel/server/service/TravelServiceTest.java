package com.travel.server.service;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.travel.server.gateway.AgentGateway;
import com.travel.server.vo.TravelRecommendVO;
import org.junit.jupiter.api.Test;
import org.springframework.test.util.ReflectionTestUtils;
import java.math.BigDecimal;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

class TravelServiceTest {
    @Test void decimalAmountsAreNotTruncated() throws Exception {
        TravelService service = new TravelService(mock(AgentGateway.class));
        var json = new ObjectMapper().readTree("""
            {"success":true,"city":"北京","days":1,"totalBudget":100.25,
             "dailyItinerary":[{"day":1}],"budgetBreakdown":{"accommodation":0,
             "food":35.09,"transportation":20.05,"tickets":25.06,"other":20.05}}
            """);
        TravelRecommendVO result = ReflectionTestUtils.invokeMethod(service, "parseAgentResponse", json);
        assertEquals(new BigDecimal("100.25"), result.getTotalBudget());
        assertEquals(new BigDecimal("35.09"), result.getBudgetBreakdown().getFood());
    }
}
