package com.zhifan.service.impl;

import com.zhifan.mapper.JobMapper;
import com.zhifan.service.JobService;
import com.zhifan.vo.JobSummary;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
public class JobServiceImpl implements JobService {
    private final JobMapper mapper;

    public JobServiceImpl(JobMapper mapper) { this.mapper = mapper; }

    @Override
    @Transactional(readOnly = true)
    public JobSummary summary() { return mapper.summary(); }
}
