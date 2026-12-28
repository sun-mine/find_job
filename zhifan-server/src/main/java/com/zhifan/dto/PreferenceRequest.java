package com.zhifan.dto;

import java.util.List;
import java.util.Map;
import java.util.Set;
import jakarta.validation.constraints.*;

public record PreferenceRequest(
    @Positive long user,
    @NotNull Map<String, @NotNull List<@NotNull String>> fields,
    @NotNull Set<String> skills,
    @Min(0) @Max(100) int threshold,
    boolean subscribe
) {}
