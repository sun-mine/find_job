package com.zhifan.entity;

public record Track(long id, String source, String job, String stage, boolean dated, long revision) {}
