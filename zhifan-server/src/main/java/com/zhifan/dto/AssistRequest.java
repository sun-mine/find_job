package com.zhifan.dto;

import java.util.List;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;

public record AssistRequest(@NotBlank @Size(max=480) String question, boolean match,
                            @NotEmpty @Size(max=5) List<@NotNull @Valid Job> jobs) {
    public record Job(@Pattern(regexp="J[1-5]") @NotNull String ref, @NotBlank String title,
                      @NotNull List<String> skills, @NotNull List<String> gates,
                      List<String> strengths, List<String> missing) {}
}
