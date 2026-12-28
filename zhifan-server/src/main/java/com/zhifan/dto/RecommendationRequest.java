package com.zhifan.dto;

import jakarta.validation.constraints.*;

public record RecommendationRequest(
    @Positive long user,
    @NotNull @Pattern(regexp="[a-f0-9]{64}") String version
) {}
