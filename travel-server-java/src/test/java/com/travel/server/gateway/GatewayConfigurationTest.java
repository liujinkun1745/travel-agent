package com.travel.server.gateway;

import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Test;
import org.springframework.boot.test.context.runner.ApplicationContextRunner;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.context.annotation.Import;
import org.springframework.core.env.SystemEnvironmentPropertySource;
import org.springframework.test.util.ReflectionTestUtils;
import java.util.Map;
import static org.junit.jupiter.api.Assertions.*;

class GatewayConfigurationTest {
    @Configuration(proxyBeanMethods=false)
    @Import(AgentGateway.class)
    static class GatewayConfig {
        @Bean ObjectMapper mapper() { return new ObjectMapper(); }
    }

    @Test void pythonProviderEnvironmentCannotOverrideJavaAgentDestination() {
        new ApplicationContextRunner().withUserConfiguration(GatewayConfig.class)
            .withPropertyValues(
                "agent.internal-token=test-internal-token",
                "agent.base-url=${AGENT_SERVICE_URL:http://127.0.0.1:5000}",
                "agent.service-url=${AGENT_SERVICE_URL:http://127.0.0.1:5000}")
            .withInitializer(context -> context.getEnvironment().getPropertySources().addFirst(
                new SystemEnvironmentPropertySource("sharedShellEnvironment", Map.of(
                    "AGENT_SERVICE_URL","http://127.0.0.1:15000",
                    "AGENT_BASE_URL","http://127.0.0.1:15001/v1"))))
            .run(context -> {
                assertNull(context.getStartupFailure());
                assertEquals("http://127.0.0.1:15000",
                    ReflectionTestUtils.getField(context.getBean(AgentGateway.class),"baseUrl"));
            });
    }
}
