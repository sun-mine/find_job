package com.zhifan.controller;

import com.zhifan.dto.RecommendationRequest;
import com.zhifan.service.RecommendationService;
import com.zhifan.vo.OperationResult;
import jakarta.validation.Valid;
import jakarta.validation.constraints.Positive;
import java.util.Map;
import org.springframework.web.bind.annotation.*;
import tools.jackson.databind.node.ObjectNode;

@RestController
@RequestMapping("/internal/v1/recommendations")
public class RecommendationController {
    public record Clear(@Positive long user) {}
    private final RecommendationService service;

    public RecommendationController(RecommendationService service) { this.service = service; }

    @PostMapping
    public ObjectNode recommend(@RequestBody @Valid RecommendationRequest input) throws InterruptedException {
        return service.recommend(input);
    }

    @PostMapping("/clear")
    public OperationResult clear(@RequestBody @Valid Clear input) {
        service.clear(input.user());
        return OperationResult.OK;
    }

    @PostMapping("/warm")
    public Map<String,Boolean> warm(@RequestBody @Valid RecommendationRequest input) {
        return Map.of("accepted",service.warm(input));
    }
}
