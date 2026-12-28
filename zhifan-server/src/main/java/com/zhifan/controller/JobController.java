package com.zhifan.controller;

import com.zhifan.service.JobService;
import com.zhifan.vo.JobSummary;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/internal/v1/jobs")
public class JobController {
    private final JobService service;

    public JobController(JobService service) { this.service = service; }

    @GetMapping("/summary")
    public JobSummary summary() { return service.summary(); }
}
