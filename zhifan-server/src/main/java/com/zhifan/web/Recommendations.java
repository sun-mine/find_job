package com.zhifan.web;

import static com.zhifan.web.Web.*;

import com.zhifan.client.RankClient;
import com.zhifan.dto.*;
import com.zhifan.service.*;
import java.util.*;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;

@Service
class Recommendations {
  private final Store store;
  private final RecommendationService cache;
  private final RankClient algorithm;
  private final AssistantService ai;
  private final TransactionTemplate tx;
  static final String RECEIPT = "[0-9a-f]{32}\\.(?:[1-9]|10)";

  Recommendations(
      Store store,
      RecommendationService cache,
      RankClient algorithm,
      AssistantService ai,
      TransactionTemplate tx) {
    this.store = store;
    this.cache = cache;
    this.algorithm = algorithm;
    this.ai = ai;
    this.tx = tx;
  }

  String version(long u) {
    return store.db.queryForObject(
        """
        SELECT SHA2(JSON_ARRAY('java-web-v1',
         (SELECT version FROM user_resumes WHERE user_id=?),
         (SELECT settings FROM career_preferences WHERE user_id=?),
         (SELECT MAX(id) FROM rec_actions WHERE user_id=?),
         (SELECT SUM(revision) FROM job_tracks WHERE user_id=?),
         (SELECT MAX(clicked_at) FROM rec_results WHERE user_id=?),
         (SELECT MAX(seq) FROM search_events),
         (SELECT MAX(id) FROM rec_models WHERE active=1)),256)
        """,
        String.class,
        u,
        u,
        u,
        u,
        u);
  }

  void warm(long u) {
    try {
      cache.warm(new RecommendationRequest(u, version(u)));
    } catch (RuntimeException ignored) {
      /* Login does not depend on the recommendation tables. */
    }
  }

  Map<String, Object> recommend(long u) throws InterruptedException {
    String v = version(u);
    var response = store.read(cache.recommend(new RecommendationRequest(u, v)).toString());
    check(v.equals(version(u)), 409, "偏好或简历已变更，请刷新。");
    try {
      return deliver(u, "recommend", response);
    } catch (org.springframework.web.server.ResponseStatusException stale) {
      cache.clear(u);
      throw stale;
    }
  }

  Map<String, Object> search(long u, String q, boolean useAi) {
    check(!q.isEmpty() && q.length() <= 240, 400, "请填写 1 至 240 字的求职需求。");
    var hints =
        useAi
            ? ai.coach(
                new CoachRequest(
                    "只提取原文中的求职关键词和排除词，返回 JSON {keywords:[],exclude:[],tools:[]}，tools 仅可选"
                        + " match、gaps、interview、compare。",
                    clean(q, Map.of())))
            : Map.of();
    var data = store.rankInput(new RecommendationRequest(u, version(u)));
    data.put("q", q);
    data.put("hints", hints);
    return deliver(u, "search", algorithm.call("search", data));
  }

  private Map<String, Object> deliver(long u, String scene, Map<String, Object> response) {
    var batch = obj(response.get("batch"));
    List<Map<String, Object>> rows = list(batch.get("rows"));
    check(rows.size() <= 10, 503, "推荐结果无效。");
    String request = id();
    var jobs = new ArrayList<Map<String, Object>>();
    tx.executeWithoutResult(
        status -> {
          int pos = 0;
          for (var row : rows) {
            var j = obj(row.get("detail"));
            int inserted =
                store.db.update(
                    """
                    INSERT INTO rec_results(request_id,pos,user_id,source,source_job_id,scene,model_id,features,context_tags,item_tags)
                    SELECT ?,?,?,source,source_job_id,?,?,?,?,? FROM recruitment_jobs WHERE source=? AND source_job_id=? AND
                    """
                        + Store.VISIBLE,
                    request,
                    ++pos,
                    u,
                    scene,
                    obj(batch.get("pipeline")).get("model_id"),
                    store.json.writeValueAsString(row.get("features")),
                    store.json.writeValueAsString(batch.get("context")),
                    store.json.writeValueAsString(row.get("tags")),
                    j.get("source"),
                    j.get("source_job_id"));
            check(inserted == 1, 409, "岗位已下线，请刷新。");
            j.put("receipt", request + "." + pos);
            jobs.add(j);
          }
        });
    var result = fields("jobs", jobs);
    for (var k : List.of("has_resume", "rerank", "pipeline")) result.put(k, batch.get(k));
    for (var k : List.of("cache", "filters", "gaps", "compare"))
      if (response.containsKey(k)) result.put(k, response.get(k));
    return result;
  }

  void feedback(long u, String receipt, String event) {
    check(receipt.matches(RECEIPT) && Set.of("seen", "click").contains(event), 400, "无效反馈。");
    store.db.update(
        """
        UPDATE rec_results SET seen_at=COALESCE(seen_at,NOW(6)),
        clicked_at=IF(?,COALESCE(clicked_at,NOW(6)),clicked_at)
        WHERE request_id=? AND pos=? AND user_id=? AND sent_at>=NOW()-INTERVAL 24 HOUR
        """,
        event.equals("click"),
        receipt.substring(0, 32),
        Integer.parseInt(receipt.substring(33)),
        u);
  }

  Map<String, Object> assist(long u, List<String> receipts, String question, String scope) {
    check(
        !question.isEmpty()
            && question.length() <= 240
            && Set.of("match", "public").contains(scope),
        400,
        "请核对问题及授权。");
    check(
        !receipts.isEmpty()
            && receipts.size() <= 5
            && new HashSet<>(receipts).size() == receipts.size(),
        400,
        "请选择 1 至 5 个岗位。");
    String batch = receipts.getFirst().split("\\.")[0];
    List<Map<String, Object>> rows = new ArrayList<>();
    for (String receipt : receipts) {
      check(receipt.matches(RECEIPT) && receipt.startsWith(batch + "."), 400, "请选择同一批次。");
      var ref =
          store.first(
              """
              SELECT source,source_job_id FROM rec_results WHERE user_id=? AND request_id=? AND pos=?
              AND scene IN ('recommend','search') AND sent_at>=NOW()-INTERVAL 24 HOUR
              """,
              u,
              batch,
              Integer.parseInt(receipt.substring(33)));
      check(!ref.isEmpty(), 400, "岗位选择已过期。");
      var j = store.job(str(ref.get("source")), str(ref.get("source_job_id")));
      j.put("ref", "J" + (rows.size() + 1));
      rows.add(j);
    }
    var resume = scope.equals("match") ? store.resume(u) : new Store.Resume(Map.of(), 0);
    var profile = resume.profile();
    var result = algorithm.call("compare", fields("jobs", rows, "profile", profile));
    boolean match = Boolean.TRUE.equals(result.get("has_resume"));
    var input = new ArrayList<AssistRequest.Job>();
    var facts = new ArrayList<Object>();
    var fallback = new ArrayList<Object>();
    List<Map<String, Object>> sorted = list(result.get("jobs"));
    sorted.sort(Comparator.comparing(r -> str(r.get("ref"))));
    for (var row : sorted) {
      String ref = str(row.get("ref"));
      List<String> skills = Web.<String>list(row.get("skills")).stream().limit(30).toList();
      var gates = Web.<String>list(row.get("gates")).stream().map(g -> clean(g, profile)).toList();
      var job =
          new AssistRequest.Job(
              ref,
              cut(clean(str(row.get("title")), profile), 160),
              skills,
              gates,
              match ? list(row.get("strengths")) : null,
              match ? list(row.get("missing")) : null);
      input.add(job);
      var fact = store.read(store.json.writeValueAsString(job));
      fact.put("score", row.get("score"));
      facts.add(fact);
      fallback.add(fields("ref", ref, "steps", list(row.get("plan")).stream().skip(1).toList()));
    }
    var advice = ai.assist(new AssistRequest(clean(question, profile), match, input));
    if (match) check(store.resume(u).revision() == resume.revision(), 409, "简历已更新。");
    return fields(
        "mode",
        advice.mode(),
        "tasks",
        advice.tasks(),
        "tools",
        advice.tools(),
        "tokens",
        advice.tokens(),
        "facts",
        facts,
        "match",
        match,
        "traceId",
        id(),
        "fallback",
        "agent".equals(advice.mode()) ? List.of() : fallback);
  }
}
