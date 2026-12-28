package com.zhifan.web;

import static com.zhifan.web.Web.*;

import com.zhifan.client.RankClient;
import com.zhifan.dto.*;
import com.zhifan.service.AssistantService;
import jakarta.servlet.http.HttpServletRequest;
import java.util.*;
import org.springframework.http.ResponseEntity;
import org.springframework.transaction.support.TransactionTemplate;
import org.springframework.web.bind.annotation.*;

@RestController
class Coach {
  final Store store;
  final RankClient algo;
  final AssistantService assistant;
  final TransactionTemplate tx;

  Coach(Store s, RankClient a, AssistantService ai, TransactionTemplate tx) {
    store = s;
    algo = a;
    assistant = ai;
    this.tx = tx;
  }

  Map<String, Object> ask(String prompt, Object data) {
    return obj(assistant.coach(new CoachRequest(prompt, data)));
  }

  private void enhance(Map<String, Object> result, Map<String, Object> p) {
    List<Map<String, Object>> items = list(result.get("suggestions"));
    var input = new ArrayList<Map<String, Object>>();
    for (var item : items) {
      var row = new LinkedHashMap<>(item);
      row.remove("draft");
      row.remove("question");
      row.put("id", input.size());
      row.replaceAll((k, v) -> v instanceof String ? clean(str(v), p) : v);
      input.add(row);
    }
    if (input.isEmpty()) return;
    var response =
        ask(
            "改写简历原句，保留原始职责、数字和技能，不编造事实。只对 rewrite 给出 draft，其他条目提问以补充证据。返回"
                + " {suggestions:[{id:0,draft:'',question:''}]}。",
            input);
    if (!(response.get("suggestions") instanceof List<?> choices)) return;
    var candidates = new ArrayList<Map<String, Object>>();
    for (Object o : choices) {
      var c = obj(o);
      if (!(c.get("id") instanceof Number n) || n.intValue() < 0 || n.intValue() >= items.size())
        continue;
      int i = n.intValue();
      var item = items.get(i);
      String question = str(c.get("question")).strip(), draft = str(c.get("draft")).strip();
      if (question.length() <= 180
          && question.matches(".*[?？]")
          && clean(question, p).equals(question)) {
        item.put("question", question);
        result.put("suggestion_source", "llm");
      }
      if ("rewrite".equals(item.get("kind"))
          && !draft.isBlank()
          && draft.length() <= 300
          && draft.equals(clean(draft, p)))
        candidates.add(
            fields("index", i, "draft", draft, "original", input.get(i).get("original")));
    }
    if (!candidates.isEmpty()) {
      var supported = algo.call("validate", Map.of("items", candidates));
      for (Object x : list(supported.get("valid"))) {
        var choice = candidates.get(((Number) x).intValue());
        items.get((int) choice.get("index")).put("draft", choice.get("draft"));
        result.put("suggestion_source", "llm");
      }
    }
  }

  @PostMapping("/api/jobs/{source}/{key}/match")
  ResponseEntity<?> match(
      HttpServletRequest r, @PathVariable String source, @PathVariable String key) {
    var p = store.resume(uid(r)).profile();
    var result = algo.call("match", fields("job", store.job(source, key), "profile", p));
    if (!Boolean.TRUE.equals(result.get("has_resume")))
      return ResponseEntity.status(422)
          .body(fields("code", "resume_required", "error", "请先填写简历信息。"));
    check(
        !list(result.get("criteria")).isEmpty() || !list(result.get("gates")).isEmpty(),
        422,
        "岗位描述缺少可分析的要求。");
    if (!param(r, "rules_only").equals("1")) enhance(result, p);
    return ResponseEntity.ok(result);
  }

  @PostMapping("/api/career/tailor")
  Object tailor(HttpServletRequest r) {
    var resume = store.resume(uid(r));
    var p = resume.profile();
    var job = store.job(r);
    var data = fields("job", job, "profile", p);
    var result = algo.call("match", data);
    check(Boolean.TRUE.equals(result.get("has_resume")), 400, "请先保存简历经历。");
    enhance(result, p);
    data.put("suggestions", result.get("suggestions"));
    var response = algo.call("tailor", data);
    response.put("revision", resume.revision());
    response.put("score", result.get("score"));
    response.put("source", result.get("suggestion_source"));
    return response;
  }

  @PostMapping("/api/career/interview")
  Object interview(HttpServletRequest r) {
    long u = uid(r);
    var job = store.job(r);
    var resume = store.resume(u);
    var p = resume.profile();
    check(resume.revision() == number(r, "revision", -1), 409, "简历已更新。");
    var points = list(algo.call("points", Map.of("profile", p)).get("points"));
    long index = number(r, "point", -1);
    check(!points.isEmpty() && index < points.size(), 400, "请核对简历经历。");
    String point = index < 0 ? "围绕岗位核心技能出题" : str(obj(points.get((int) index)).get("text"));
    String q = param(r, "question"), answer = param(r, "answer");
    check(
        q.length() <= 800 && answer.length() <= 3000 && q.isEmpty() == answer.isEmpty(),
        400,
        "请检查问题及回答。");
    var input =
        fields(
            "岗位",
            clean(str(job.get("title")), p),
            "要求",
            clean(cut(str(job.get("requirements")), 850), p),
            "简历",
            clean(point, p));
    if (answer.isEmpty()) {
      String generated =
          str(ask("结合简历和岗位提出一个具体技术面试问题，返回 {question:'...'}。", input).get("question"));
      boolean ok = generated.length() >= 6 && generated.length() <= 400;
      return fields(
          "ai",
          ok,
          "question",
          ok ? generated : "结合「" + cut(point, 90) + "」，你负责哪部分，为什么这样设计，如何验证效果？");
    }
    input.put("问题", clean(q, p));
    input.put("回答", clean(answer, p));
    var reply =
        ask(
            "就技术准确性、完整性、项目理解和表达逻辑打分，禁止编造经历，返回"
                + " {scores:[0,0,0,0],feedback:'建议',example:'思路',followup:'追问'}，每项 0 到 100 分。",
            input);
    var scores = list(reply.get("scores"));
    var keys = List.of("feedback", "example", "followup");
    boolean valid =
        scores.size() == 4
            && scores.stream().allMatch(x -> x instanceof Integer i && i >= 0 && i <= 100)
            && keys.stream().allMatch(k -> reply.get(k) instanceof String v && !v.isBlank());
    var data =
        fields(
            "ai",
            valid,
            "scores",
            List.of(),
            "score",
            null,
            "feedback",
            "AI 暂时不可用，本次未评分。",
            "example",
            "说明约束、方案对比和验证步骤。",
            "followup",
            "方案在什么情况下会失效？");
    if (valid) {
      data.put("scores", scores);
      data.put("score", Math.round(scores.stream().mapToInt(x -> (int) x).average().orElseThrow()));
      keys.forEach(k -> data.put(k, cut(str(reply.get(k)).replace("**", ""), 800)));
    }
    tx.executeWithoutResult(
        status -> {
          store.lock(u);
          check(store.resume(u).revision() == resume.revision(), 409, "简历已更新。");
          var history =
              fields(
                  "question",
                  q,
                  "answer",
                  answer,
                  "point",
                  point,
                  "revision",
                  resume.revision(),
                  "index",
                  index,
                  "source",
                  job.get("source"),
                  "source_job_id",
                  job.get("source_job_id"));
          history.putAll(data);
          store.insert(u, "practice", job.get("company") + " · " + job.get("title"), history);
        });
    return data;
  }
}
