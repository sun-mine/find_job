package com.zhifan.vo;

import java.util.List;

public record Advice(String mode, List<Task> tasks, List<String> tools, int tokens) {
    public record Task(int day, String ref, String skill, String action) {}
}
