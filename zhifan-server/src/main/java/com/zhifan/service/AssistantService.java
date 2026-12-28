package com.zhifan.service;

import com.zhifan.dto.AssistRequest;
import com.zhifan.dto.CoachRequest;
import com.zhifan.vo.Advice;

public interface AssistantService {
    Advice assist(AssistRequest input);
    Object coach(CoachRequest input);
}
