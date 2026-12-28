package com.zhifan.web;

import static com.zhifan.web.Web.*;

import jakarta.servlet.http.*;
import java.util.*;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Controller;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.servlet.ModelAndView;
import org.springframework.web.util.UriComponentsBuilder;

@Controller
public class Pages {
  private final Store store;
  private final Recommendations rec;

  @Value("${ZHIFAN_DEMO:0}")
  String demo;

  @Value("${ZHIFAN_TUNNEL:0}")
  String tunnel;

  @Value("${zhifan.ai.key}")
  String ai;

  Pages(Store store, Recommendations rec) {
    this.store = store;
    this.rec = rec;
  }

  boolean admin(long u) {
    try {
      return !store.first("SELECT user_id FROM user_superadmins WHERE user_id=?", u).isEmpty();
    } catch (org.springframework.jdbc.BadSqlGrammarException e) {
      return false;
    }
  }

  static String matchQuery(HttpServletRequest r) {
    String src = param(r, "match_source"), key = param(r, "match_job_id");
    if (!src.matches("[a-zA-Z0-9_-]{1,24}") || !key.matches("[a-zA-Z0-9_.:-]{1,80}")) return "";
    return UriComponentsBuilder.newInstance()
        .queryParam("match_source", src)
        .queryParam("match_job_id", key)
        .build()
        .encode()
        .toUriString();
  }

  static ModelAndView redirect(String path) {
    return new ModelAndView("redirect:" + path, HttpStatus.SEE_OTHER);
  }

  ModelAndView page(HttpServletRequest r, String name) {
    var s = r.getSession();
    String user = str(s.getAttribute("username")), q = matchQuery(r);
    return new ModelAndView(
        name,
        fields(
            "username",
            user,
            "avatar",
            cut(user, 1).toUpperCase(),
            "csrf_token",
            csrf(s),
            "error",
            "",
            "aiEnabled",
            !ai.isBlank(),
            "demo",
            demo.equals("1"),
            "tunnel",
            tunnel.equals("1"),
            "matching",
            !q.isEmpty(),
            "matchQuery",
            q,
            "matchSource",
            param(r, "match_source"),
            "matchId",
            param(r, "match_job_id")));
  }

  @GetMapping("/")
  ModelAndView index(HttpServletRequest r) {
    var s = r.getSession();
    boolean resume = matchQuery(r).equals(s.getAttribute("resumeMatch"));
    s.removeAttribute("resumeMatch");
    return page(r, "index")
        .addObject("superadmin", admin(uid(r)))
        .addObject("resume_match", resume)
        .addObject("recruitment_types", store.dict.get("types"))
        .addObject("popular_cities", store.dict.get("cities"));
  }

  @GetMapping("/assistant")
  String assistant() {
    return "assistant";
  }

  @PostMapping("/logout")
  ModelAndView logout(HttpServletRequest r) {
    r.getSession().invalidate();
    return redirect("/login");
  }

  @RequestMapping(
      value = {"/login", "/register", "/admin"},
      method = {RequestMethod.GET, RequestMethod.POST})
  ModelAndView auth(HttpServletRequest r) {
    boolean login = r.getServletPath().equals("/login"),
        register = r.getServletPath().equals("/register");
    if (!login && !register) check(admin(uid(r)), 403, "仅管理员可访问。");
    else if (r.getSession().getAttribute("uid") != null) return redirect("/");
    var page =
        page(r, login ? "login" : "admin")
            .addObject("username_limit", 50)
            .addObject("registering", register)
            .addObject("created", param(r, "created").equals("1"));
    if (!r.getMethod().equals("POST")) return page;
    String name = param(r, "username"), password = str(r.getParameter("password"));
    page.addObject("username", cut(name, 50));
    page.setStatus(HttpStatus.BAD_REQUEST);
    if (name.isEmpty() || name.length() > 50 || password.isEmpty() || password.length() > 4096)
      return page.addObject("error", "请输入有效的用户名和密码。");
    if (!login) {
      if (!password.equals(r.getParameter("password_confirmation")))
        return page.addObject("error", "两次输入密码不一致。");
      try {
        store.db.update(
            "INSERT INTO users(username,password_hs) VALUES(?,?)",
            name,
            Passwords.encode(password));
      } catch (DuplicateKeyException e) {
        page.setStatus(HttpStatus.CONFLICT);
        return page.addObject("error", "该用户名已存在。");
      }
      if (!register) return redirect("/admin?created=1");
    }
    var row = store.first("SELECT id,username,password_hs FROM users WHERE username=?", name);
    if (login
        && !Passwords.verify(
            password, str(row.getOrDefault("password_hs", "scrypt:32768:8:1$missing$0")))) {
      page.setStatus(HttpStatus.UNAUTHORIZED);
      return page.addObject("error", "用户名或密码不正确。");
    }
    long user = ((Number) row.get("id")).longValue();
    r.getSession().invalidate();
    var session = r.getSession(true);
    session.setAttribute("uid", user);
    session.setAttribute("username", row.get("username"));
    csrf(session);
    rec.warm(user);
    return redirect("/");
  }
}
