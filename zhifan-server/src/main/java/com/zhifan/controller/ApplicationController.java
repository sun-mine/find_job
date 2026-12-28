package com.zhifan.controller;

import com.zhifan.dto.ApplicationRequest.*;
import com.zhifan.service.ApplicationService;
import com.zhifan.vo.OperationResult;
import java.util.Map;
import jakarta.validation.Valid;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/internal/v1/applications")
public class ApplicationController {
    private final ApplicationService service;

    public ApplicationController(ApplicationService service) { this.service = service; }

    @PostMapping("/save")
    public OperationResult save(@Valid @RequestBody Save input) {
        service.save(input);
        return OperationResult.OK;
    }

    @PostMapping("/track")
    public OperationResult change(@Valid @RequestBody Change input) {
        service.change(input);
        return OperationResult.OK;
    }

    @PostMapping("/confirm")
    public Map<String,Boolean> confirm(@Valid @RequestBody Confirmation input) {
        return Map.of("changed",service.confirm(input));
    }
}
