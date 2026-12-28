package com.zhifan.web;

import static com.zhifan.web.Web.*;

import jakarta.servlet.http.*;
import java.net.InetAddress;
import java.util.*;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Configuration;
import org.springframework.web.servlet.*;
import org.springframework.web.servlet.config.annotation.*;

@Configuration
public class BrowserAccess implements WebMvcConfigurer, HandlerInterceptor {
  private final Map<String, Integer> attempts = new HashMap<>();
  private long minute;

  @Value("${ZHIFAN_DEMO:0}")
  String demo;

  @Value("${ZHIFAN_TUNNEL:0}")
  String tunnel;

  @Override
  public void addInterceptors(InterceptorRegistry registry) {
    registry.addInterceptor(this).excludePathPatterns("/actuator/**", "/static/**", "/error");
  }

  synchronized boolean allowed(String key) {
    long now = System.currentTimeMillis() / 60000;
    if (now != minute) {
      attempts.clear();
      minute = now;
    }
    return (attempts.size() < 4096 || attempts.containsKey(key))
        && attempts.merge(key, 1, Integer::sum) <= 12;
  }

  @Override
  public boolean preHandle(HttpServletRequest r, HttpServletResponse res, Object handler)
      throws Exception {
    res.setHeader("Cache-Control", "no-store");
    res.setHeader("X-Content-Type-Options", "nosniff");
    String p = (String) r.getAttribute(HandlerMapping.BEST_MATCHING_PATTERN_ATTRIBUTE);
    if (p == null) p = r.getServletPath();
    if (p.startsWith("/internal/")) {
      check(Boolean.TRUE.equals(r.getAttribute("serviceAuthorized")), 403, "禁止访问。");
      return true;
    }
    boolean secure = r.isSecure();
    boolean local =
        Set.of("localhost", "127.0.0.1", "[::1]", "::1").contains(r.getServerName())
            && (InetAddress.getByName(r.getRemoteAddr()).isLoopbackAddress()
                || "1".equals(demo)
                || "1".equals(tunnel));
    check(secure || local, 403, "请使用 HTTPS。");
    boolean publicPage = Set.of("/login", "/register", "/assistant").contains(p);
    boolean publicJob = p.startsWith("/api/jobs") && "GET".equals(r.getMethod());
    var session = r.getSession(false);
    if (!publicPage && !publicJob && (session == null || session.getAttribute("uid") == null)) {
      check(!p.startsWith("/api/"), 401, "请重新登录。");
      res.sendRedirect("/login");
      return false;
    }
    if ("POST".equals(r.getMethod())) {
      check(
          r.getContentLengthLong() <= ("/resume/parse".equals(p) ? 5373952 : 524288), 413, "请求过大。");
      if (p.matches(
          "/(login|register|api/career/(assist|discover|interpret|interview|tailor|assistant/draft)|api/jobs/.*/match)"))
        check(allowed(p + ":" + r.getRemoteAddr()), 429, "操作频繁，请稍后再试。");
      check(
          session != null
              && session.getAttribute("csrf") != null
              && equal(csrf(session), param(r, "csrf_token")),
          400,
          "表单已过期，请刷新。");
    }
    return true;
  }
}
