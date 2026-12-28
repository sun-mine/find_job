package com.zhifan.exception;

import java.util.Map;
import org.springframework.dao.DataAccessException;
import org.springframework.http.ResponseEntity;
import org.springframework.http.converter.HttpMessageNotReadableException;
import org.springframework.web.bind.MethodArgumentNotValidException;
import org.springframework.web.bind.annotation.*;

@RestControllerAdvice
public class GlobalExceptionHandler {
  @ExceptionHandler(org.springframework.web.server.ResponseStatusException.class)
  public ResponseEntity<?> status(org.springframework.web.server.ResponseStatusException ex) {
    return ResponseEntity.status(ex.getStatusCode())
        .body(Map.of("error", java.util.Objects.requireNonNullElse(ex.getReason(), "请求失败。")));
  }

  @ExceptionHandler({IllegalArgumentException.class, java.time.DateTimeException.class})
  public ResponseEntity<?> invalidParameter() {
    return ResponseEntity.badRequest().body(Map.of("error", "请检查输入参数。"));
  }

  @ExceptionHandler(BusinessException.class)
  public ResponseEntity<?> business(BusinessException failure) {
    int status =
        switch (failure.code()) {
          case BAD_REQUEST -> 400;
          case FORBIDDEN -> 403;
          case NOT_FOUND -> 404;
          case CONFLICT -> 409;
          case UNAVAILABLE -> 503;
        };
    return ResponseEntity.status(status)
        .body(
            Map.of(
                "code",
                failure.code().name(),
                "error",
                switch (status) {
                  case 409 -> "内容已更新，请刷新。";
                  case 404 -> "记录不存在。";
                  case 503 -> "服务暂不可用。";
                  default -> "请求无效。";
                }));
  }

  @ExceptionHandler({MethodArgumentNotValidException.class, HttpMessageNotReadableException.class})
  public ResponseEntity<?> invalidInput() {
    return ResponseEntity.badRequest().body(Map.of("code", "BAD_REQUEST"));
  }

  @ExceptionHandler(DataAccessException.class)
  public ResponseEntity<?> databaseFailure(DataAccessException error) {
    org.slf4j.LoggerFactory.getLogger(getClass())
        .error("Database failure: {}", error.getClass().getSimpleName());
    return ResponseEntity.status(503).body(Map.of("code", "DATABASE_UNAVAILABLE"));
  }
}
