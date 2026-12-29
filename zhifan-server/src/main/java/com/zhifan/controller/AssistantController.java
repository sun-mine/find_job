package com.zhifan.controller;

import com.zhifan.dto.AssistRequest;
import com.zhifan.dto.CoachRequest;
import com.zhifan.service.AssistantService;
import com.zhifan.vo.Advice;
import jakarta.validation.Valid;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/internal/v1")
public class AssistantController {
    private final AssistantService service;

    public AssistantController(AssistantService service) { this.service = service; }

    @PostMapping("/assist")
    public Advice assist(@Valid @RequestBody AssistRequest input) { return service.assist(input); }

    @PostMapping("/coach")
    public Object coach(@Valid @RequestBody CoachRequest input) { return service.coach(input); }
}
0