package com.travel.server.repository;

import com.travel.server.entity.SavedPlan;
import org.springframework.data.domain.Pageable;
import org.springframework.data.domain.Slice;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.transaction.annotation.Transactional;
import java.math.BigDecimal;
import java.time.LocalDateTime;
import java.util.Optional;

public interface SavedPlanRepository extends JpaRepository<SavedPlan, Long> {
    interface Summary {
        Long getId();
        String getCity();
        int getDays();
        BigDecimal getTotalBudget();
        LocalDateTime getUpdatedAt();
    }

    Slice<Summary> findByUserIdOrderByUpdatedAtDescIdDesc(Long userId, Pageable pageable);

    Optional<SavedPlan> findByUserIdAndId(Long userId, Long id);

    @Transactional
    int deleteByUserIdAndId(Long userId, Long id);
}
