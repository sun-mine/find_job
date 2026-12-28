package com.zhifan.controller;

import com.zhifan.dto.PreferenceRequest;
import com.zhifan.service.PreferenceService;
import com.zhifan.vo.OperationResult;
import jakarta.validation.Valid;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/internal/v1/preferences")
public class PreferenceController {
    private final PreferenceService service;

    public PreferenceController(PreferenceService service) { this.service = service; }

    @PostMapping
    public OperationResult save(@Valid @RequestBody PreferenceRequest input) {
        service.save(input);
        return OperationResult.OK;
    }
}
