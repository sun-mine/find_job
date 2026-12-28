package com.zhifan.web;

import static com.zhifan.web.Web.*;

import com.zhifan.client.RankClient;
import java.time.*;
import java.util.*;
import org.springframework.transaction.support.TransactionTemplate;
import org.springframework.web.bind.annotation.*;

@RestController
class Digests {
  final Store store;
  final RankClient algo;
  final TransactionTemplate tx;

  Digests(Store store, RankClient a, TransactionTemplate tx) {
    this.store = store;
    algo = a;
    this.tx = tx;
  }

  private boolean matches(Map<String, Object> prefs, Map<String, Object> row) {
    for (String key : List.of("cities", "keywords", "companies", "types")) {
      var choices = list(prefs.get(key));
      if (choices.isEmpty()) continue;
      String value =
          str(
              row.get(
                  switch (key) {
                    case "cities" -> "city";
                    case "keywords" -> "title";
                    case "companies" -> "company";
                    default -> "recruitment_type";
                  }));
      if (key.equals("cities") || key.equals("keywords")) {
        if (choices.stream()
            .noneMatch(
                x -> value.toLowerCase(Locale.ROOT).contains(str(x).toLowerCase(Locale.ROOT))))
          return false;
      } else if (!choices.contains(value)) return false;
    }
    return Arrays.asList(str(row.get("skill_tags")).split(","))
        .containsAll(list(prefs.get("skills")));
  }

  @PostMapping("/internal/v1/digests/refresh")
  synchronized Object refresh() {
    int count = 0;
    for (Long u :
        store.db.queryForList(
            "SELECT user_id FROM career_preferences WHERE"
                + " JSON_EXTRACT(settings,'$.subscribe')=true",
            Long.class)) {
      var prefs = store.prefs(u);
      var c = store.resume(u);
      var day = LocalDate.now(CN);
      int min = ((Number) prefs.getOrDefault("threshold", 0)).intValue();
      var rows =
          store.db.queryForList(
              """
              SELECT j.source,j.source_job_id,j.title,j.company,j.city_cn city,j.recruitment_type,j.closed_at,j.skill_tags,
                j.requirement_tags,j.requirements,j.responsibilities,j.search_deadline,t.id AS saved,
                (SELECT kind FROM search_events e WHERE e.source=j.source AND e.job=j.source_job_id AND stamp>=? ORDER BY seq DESC LIMIT 1) AS reason
              FROM recruitment_jobs j LEFT JOIN job_tracks t ON t.user_id=? AND t.source=j.source AND t.source_job_id=j.source_job_id
              WHERE j.job_category='技术' AND j.city_cn<>'' AND (j.first_seen_at>=CURRENT_DATE OR j.search_deadline IN (?,?)
                OR EXISTS(SELECT 1 FROM search_events e WHERE e.source=j.source AND e.job=j.source_job_id AND stamp>=?))
              ORDER BY j.source,j.source_job_id
              """,
              day.toString(),
              u,
              day.toString(),
              day.plusDays(3).toString(),
              day.toString());
      var candidates = new ArrayList<Map<String, Object>>();
      for (var row : rows) {
        String reason = str(row.get("reason")), deadline = str(row.get("search_deadline"));
        boolean closed = row.get("closed_at") != null;
        if (!closed && Set.of(day.toString(), day.plusDays(3).toString()).contains(deadline))
          reason += (reason.isEmpty() ? "截止提醒 " : " · 截止 ") + deadline;
        if ((reason.isEmpty() || row.get("saved") == null) && (closed || !matches(prefs, row)))
          continue;
        row.put("reason", reason.replace("职责变更", "岗位信息更新"));
        candidates.add(row);
      }
      List<Map<String, Object>> messages = new ArrayList<>();
      for (int i = 0; i < candidates.size(); i += 30) {
        var batch = candidates.subList(i, Math.min(i + 30, candidates.size()));
        List<Map<String, Object>> jobs =
            list(algo.call("compare", fields("profile", c.profile(), "jobs", batch)).get("jobs"));
        for (var row : jobs) {
          String reason = str(row.get("reason"));
          if ((row.get("saved") == null || reason.isEmpty())
              && (row.get("score") instanceof Number n ? n.intValue() : 0) < min) continue;
          row.keySet()
              .retainAll(
                  Set.of(
                      "company",
                      "title",
                      "city",
                      "source",
                      "source_job_id",
                      "recruitment_label",
                      "closed",
                      "score",
                      "reason"));
          messages.add(row);
        }
      }
      if (messages.isEmpty()) continue;
      count +=
          tx.execute(
              status -> {
                store.lock(u);
                if (!store.prefs(u).equals(prefs) || store.resume(u).revision() != c.revision())
                  return 0;
                store.db.update(
                    """
                    INSERT INTO career_digest(user_id,day,jobs) VALUES(?,?,?)
                    ON DUPLICATE KEY UPDATE is_read=IF(jobs=VALUES(jobs),is_read,0),jobs=VALUES(jobs)
                    """,
                    u,
                    day,
                    store.json.writeValueAsString(messages));
                return 1;
              });
    }
    return Map.of("processed", count);
  }
}
