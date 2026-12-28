package com.zhifan.web;

import jakarta.servlet.http.*;
import java.nio.charset.StandardCharsets;
import java.security.*;
import java.time.*;
import java.util.*;
import org.springframework.http.HttpStatus;
import org.springframework.web.server.ResponseStatusException;

final class Web {
  static final ZoneId CN = ZoneId.of("Asia/Shanghai");
  static final Map<String, String> STAGES = new LinkedHashMap<>();

  static {
    String[] names = {"已收藏", "待投递", "已投递", "笔试", "面试中", "已录用", "未通过", "已放弃"};
    int i = 0;
    for (String key : "saved ready applied exam interview offer rejected withdrawn".split(" "))
      STAGES.put(key, names[i++]);
  }

  static String str(Object o) {
    return o == null ? "" : o.toString();
  }

  static String param(HttpServletRequest r, String key) {
    return str(r.getParameter(key)).strip();
  }

  static List<String> values(HttpServletRequest r, String key) {
    String[] v = r.getParameterValues(key);
    return v == null ? List.of() : List.of(v);
  }

  static long number(HttpServletRequest r, String key, long otherwise) {
    String s = param(r, key);
    return s.matches("[0-9]{1,16}") ? Long.parseLong(s) : otherwise;
  }

  static long uid(HttpServletRequest r) {
    return (Long) r.getSession().getAttribute("uid");
  }

  static void check(boolean ok, int status, String message) {
    if (!ok) throw new ResponseStatusException(HttpStatus.valueOf(status), message);
  }

  static Map<String, Object> fields(Object... kv) {
    Map<String, Object> data = new LinkedHashMap<>();
    for (int i = 0; i < kv.length; i += 2) data.put(kv[i].toString(), kv[i + 1]);
    return data;
  }

  @SuppressWarnings("unchecked")
  static Map<String, Object> obj(Object o) {
    return o instanceof Map ? (Map<String, Object>) o : new LinkedHashMap<>();
  }

  @SuppressWarnings("unchecked")
  static <T> List<T> list(Object o) {
    return o instanceof List ? (List<T>) o : List.of();
  }

  static String id() {
    return UUID.randomUUID().toString().replace("-", "");
  }

  static String csrf(HttpSession s) {
    if (s.getAttribute("csrf") == null) s.setAttribute("csrf", id() + id());
    return (String) s.getAttribute("csrf");
  }

  static boolean equal(String a, String b) {
    return MessageDigest.isEqual(
        a.getBytes(StandardCharsets.UTF_8), b.getBytes(StandardCharsets.UTF_8));
  }

  static String cut(String s, int max) {
    return s.substring(0, Math.min(s.length(), max));
  }

  static String clean(String s, Map<String, Object> profile) {
    for (var k : List.of("name", "email", "phone", "location")) {
      var val = str(obj(profile.get("personal")).get(k));
      if (!val.isBlank()) s = s.replace(val, "[已隐藏]");
    }
    return s.replaceAll(
        "(?i)[\\w.+-]+@[\\w.-]+|(?<!\\d)(?:\\+?86[- ]?)?1\\d{2}[- ]?\\d{4}[-"
            + " ]?\\d{4}(?!\\d)|\\d{17}[0-9x]",
        "[已隐藏]");
  }
}
