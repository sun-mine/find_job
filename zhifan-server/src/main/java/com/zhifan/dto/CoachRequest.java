package com.zhifan.dto;

import jakarta.validation.constraints.*;

public record CoachRequest(@NotBlank @Size(max=4000) String instruction, @NotNull Object data) {}
