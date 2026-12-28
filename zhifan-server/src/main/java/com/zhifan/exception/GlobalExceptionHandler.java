package com.zhifan.exception;

import java.util.Map;
import org.springframework.http.ResponseEntity;
import org.springframework.dao.DataAccessException;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.bind.MethodArgumentNotValidException;
import org.springframework.http.converter.HttpMessageNotReadableException;

@RestControllerAdvice
public class GlobalExceptionHandler {
    @ExceptionHandler(BusinessException.class)
    public ResponseEntity<?> business(BusinessException failure) {
        int status = switch (failure.code()) {
            case BAD_REQUEST -> 400;
            case FORBIDDEN -> 403;
            case NOT_FOUND -> 404;
            case CONFLICT -> 409;
            case UNAVAILABLE -> 503;
        };
        return ResponseEntity.status(status).body(Map.of("code", failure.code().name()));
    }

    @ExceptionHandler({MethodArgumentNotValidException.class, HttpMessageNotReadableException.class})
    public ResponseEntity<?> invalidInput() {
        return ResponseEntity.badRequest().body(Map.of("code","BAD_REQUEST"));
    }

    @ExceptionHandler(DataAccessException.class)
    public ResponseEntity<?> databaseFailure(DataAccessException error) {
        org.slf4j.LoggerFactory.getLogger(getClass()).error("Database failure: {}", error.getClass().getSimpleName());
        return ResponseEntity.status(503).body(Map.of("code", "DATABASE_UNAVAILABLE"));
    }
}
