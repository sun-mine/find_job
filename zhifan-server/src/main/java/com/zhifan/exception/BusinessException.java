package com.zhifan.exception;

/** Domain failures carry no HTTP, SQL or model gateway details. */
public class BusinessException extends RuntimeException {
    public enum Code { BAD_REQUEST, FORBIDDEN, NOT_FOUND, CONFLICT, UNAVAILABLE }
    private final Code code;

    public BusinessException(Code code) {
        super(code.name());
        this.code = code;
    }

    public Code code() { return code; }

    public static void require(boolean condition, Code code) {
        if (!condition) throw new BusinessException(code);
    }
}
