package com.zhifan.web;

import static com.zhifan.web.Web.*;

import com.zhifan.dto.ApplicationRequest.Confirmation;
import com.zhifan.service.ApplicationService;
import jakarta.servlet.http.HttpServletRequest;
import java.util.*;
import org.springframework.transaction.support.TransactionTemplate;
import org.springframework.web.bind.annotation.*;

@RestController
class Extension {
  private final Store store;
  private final Coach coach;
  private final TransactionTemplate tx;
  private final ApplicationService apps;

  Extension(Store store, Coach coach, TransactionTemplate tx, ApplicationService apps) {
    this.store = store;
    this.coach = coach;
    this.tx = tx;
    this.apps = apps;
  }

  private static final Set<String> EXTRA =
      Set.of(
          ("gender birthday school major degree enroll graduate gpa language awards internCompany"
                  + " internRole internStart internEnd company role workStart workEnd project"
                  + " projectRole projectStart projectEnd")
              .split(" "));

  @PostMapping("/api/career/assistant/{action}")
  Object action(HttpServletRequest r, @PathVariable String action) {
    check(
        Set.of("profile", "check", "supplement", "applied", "draft").contains(action),
        404,
        "未知操作。");
    if (action.equals("supplement"))
      return tx.execute(
          status -> {
            store.lock(uid(r));
            return execute(r, action);
          });
    return execute(r, action);
  }

  private Object execute(HttpServletRequest r, String action) {
    long u = uid(r), v = number(r, "version", -1);
    String user = str(r.getSession().getAttribute("username"));
    var c = store.resume(u);
    var extra =
        store.first(
            "SELECT id,payload FROM career_records WHERE user_id=? AND kind='autofill' ORDER BY id"
                + " DESC LIMIT 1",
            u);
    long eid = ((Number) extra.getOrDefault("id", 0)).longValue();
    boolean read = action.equals("profile");
    check(
        read
            || user.equals(param(r, "account"))
                && number(r, "revision", -1) == c.revision()
                && number(r, "extra_id", -1) == eid,
        409,
        "账号或简历已更新。");
    check(v >= 0, 409, "请重新选择简历版本。");
    var p = v == 0 ? c.profile() : obj(store.record(u, "version", v).get("payload"));
    if (action.equals("check")) return Map.of("ok", true);
    if (action.equals("supplement")) {
      Map<String, Object> values;
      try {
        values = store.read(param(r, "extra"));
      } catch (RuntimeException e) {
        throw new IllegalArgumentException();
      }
      check(
          EXTRA.containsAll(values.keySet())
              && values.values().stream().allMatch(x -> x instanceof String s && s.length() <= 350),
          400,
          "无效补充资料。");
      store.db.update("DELETE FROM career_records WHERE user_id=? AND kind='autofill'", u);
      if (!values.isEmpty()) store.insert(u, "autofill", "网申补充资料", values);
      return Map.of("ok", true);
    }
    var job = read && param(r, "source").isEmpty() ? null : store.job(r);
    if (job != null) check(job.get("company").equals(param(r, "company")), 400, "岗位公司不一致。");
    if (read) {
      Object info = null;
      if (job != null) {
        var row =
            store.first(
                "SELECT stage,applied_on FROM job_tracks WHERE user_id=? AND source=? AND"
                    + " source_job_id=?",
                u,
                job.get("source"),
                job.get("source_job_id"));
        String stage = str(row.get("stage"));
        info =
            fields(
                "title",
                job.get("title"),
                "stage",
                STAGES.get(stage),
                "applied",
                row.get("applied_on") != null || !Set.of("", "ready", "saved").contains(stage));
      }
      return fields(
          "username",
          user,
          "personal",
          obj(p.get("personal")),
          "sections",
          obj(p.get("sections")),
          "attachment",
          v == 0 ? c.data().get("attachment") : null,
          "version",
          v,
          "versions",
          store.records(u, "version", false, null),
          "revision",
          c.revision(),
          "extra",
          store.read(extra.get("payload")),
          "extra_id",
          eid,
          "job",
          info);
    }
    if (action.equals("applied")) {
      check("yes".equals(param(r, "confirmed")), 400, "请先确认已在官网提交。");
      return Map.of(
          "changed",
          apps.confirm(
              new Confirmation(
                  u,
                  param(r, "source"),
                  param(r, "source_job_id"),
                  c.revision(),
                  v,
                  eid,
                  param(r, "company"),
                  true)));
    }
    var q = param(r, "question");
    var sections = obj(p.get("sections"));
    check(!q.isBlank() && q.length() <= 250 && !sections.isEmpty(), 400, "请核对问题及简历。");
    var evidence = fields();
    for (String k : List.of("work", "projects", "internships", "skills", "strengths"))
      if (sections.containsKey(k))
        evidence.put(k, clean(cut(String.join("\n", Web.<String>list(sections.get(k))), 700), p));
    var reply =
        coach.ask(
            "根据简历事实回答网申问题，不编造经历和数字，信息不够则留空。返回 {draft:'...'}，中文不超过250字。",
            fields(
                "问题",
                clean(q, p),
                "要求",
                clean(cut(str(job.get("requirements")), 650), p),
                "岗位",
                job.get("title"),
                "经历",
                evidence));
    String draft = str(reply.get("draft")).strip();
    check(!draft.isEmpty(), 503, "生成失败，请手动填写。");
    return Map.of("draft", cut(draft, 600));
  }
}
