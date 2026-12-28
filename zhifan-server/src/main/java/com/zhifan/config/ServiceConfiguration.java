package com.zhifan.config;

import jakarta.servlet.*;
import jakarta.servlet.http.*;
import java.io.IOException;
import java.net.http.HttpClient;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.time.Duration;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.web.filter.OncePerRequestFilter;

@Configuration
public class ServiceConfiguration {
  @Bean
  HttpClient httpClient() {
    return HttpClient.newBuilder()
        .connectTimeout(Duration.ofSeconds(2))
        .version(HttpClient.Version.HTTP_1_1)
        .build();
  }

  @Bean
  OncePerRequestFilter serviceAccess(@Value("${zhifan.token}") String token) {
    if (token.length() < 24 || token.isBlank()) throw new IllegalStateException("Set ZHIFAN_TOKEN");
    var expected = ("Bearer " + token).getBytes(StandardCharsets.UTF_8);
    return new OncePerRequestFilter() {
      protected void doFilterInternal(
          HttpServletRequest req, HttpServletResponse res, FilterChain chain)
          throws IOException, ServletException {
        res.setHeader("Cache-Control", "no-store");
        if (!req.getServletPath().startsWith("/internal/")
            && !req.getRequestURI().startsWith("/internal/")) {
          chain.doFilter(req, res);
          return;
        }
        var auth = req.getHeader("Authorization");
        if (auth == null
            || !MessageDigest.isEqual(expected, auth.getBytes(StandardCharsets.UTF_8))) {
          res.setStatus(403);
          return;
        }
        if (req.getContentLengthLong() > 524288) {
          res.setStatus(413);
          return;
        }
        req.setAttribute("serviceAuthorized", Boolean.TRUE);
        chain.doFilter(req, res);
      }
    };
  }
}
