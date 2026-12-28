package com.zhifan.service;

import com.zhifan.dto.RecommendationRequest;
import tools.jackson.databind.node.ObjectNode;

public interface RecommendationService {
    ObjectNode recommend(RecommendationRequest input) throws InterruptedException;
    boolean warm(RecommendationRequest input);
    void clear(long user);
}
