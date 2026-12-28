package com.zhifan.vo;

public record OperationResult(boolean ok) {
    public static final OperationResult OK = new OperationResult(true);
}
