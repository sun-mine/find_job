package com.zhifan.dto;

import java.time.LocalDate;
import java.time.LocalDateTime;
import jakarta.validation.constraints.*;
import jakarta.validation.constraints.AssertTrue;

public final class ApplicationRequest {
    private ApplicationRequest() {}

    public record Save(@Positive long user, @NotBlank String source, @NotBlank String job, String receipt) {}

    public record Change(@Positive long user, long id, long revision, boolean remove, String stage,
                         @Size(max=4000) String notes, @Size(max=100) String label,
                         LocalDate applied, LocalDateTime next) {
        @AssertTrue
        public boolean isComplete() {
            return remove || (stage != null && notes != null && label != null);
        }
    }

    public record Confirmation(@Positive long user, @NotBlank String source, @NotBlank String job,
                               long revision, @PositiveOrZero long version, long extra, @NotBlank String company,
                               @AssertTrue boolean confirmed) {}
}
