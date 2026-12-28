package com.zhifan.web;

import static com.zhifan.web.FeedSource.*;
import static com.zhifan.web.Web.*;

import com.zhifan.client.RankClient;
import java.io.IOException;
import java.util.*;
import java.util.concurrent.ConcurrentHashMap;
import org.springframework.transaction.support.TransactionTemplate;
import org.springframework.web.bind.annotation.*;

@RestController
class Feeds {
  final Store store;
  final TransactionTemplate tx;
  final RankClient algorithm;
  final Set<Portal> running = ConcurrentHashMap.newKeySet();

  Feeds(Store store, TransactionTemplate tx, RankClient algorithm) {
    this.store = store;
    this.tx = tx;
    this.algorithm = algorithm;
  }

  @PostMapping("/internal/v1/feed/{portal}")
  Object run(@PathVariable Portal portal) throws InterruptedException {
    check(running.add(portal), 409, "采集正在进行。");
    try {
      var start =
          store.db.queryForObject("SELECT CURRENT_TIMESTAMP", java.time.LocalDateTime.class);
      var interns = new HashSet<String>();
      var counts = new TreeMap<String, Integer>();
      boolean failed = false;
      for (String channel : portal.channels()) {
        var batch = new ArrayList<Posting>();
        int[] count = {0};
        try (var source = new FeedSource(portal, channel, store.json)) {
          source.scan(
              interns,
              p -> {
                batch.add(p);
                if (batch.size() >= 20) {
                  count[0] += save(channel, batch);
                  batch.clear();
                }
              });
        } catch (IOException | tools.jackson.core.JacksonException invalid) {
          org.slf4j.LoggerFactory.getLogger(getClass())
              .warn(
                  "Feed {} {} incomplete: {}", portal, channel, invalid.getClass().getSimpleName());
          failed = true;
        }
        counts.put(channel, count[0] + save(channel, batch));
      }
      check(!failed, 503, "招聘来源采集不完整。");
      if (portal != Portal.bytedance && !counts.containsValue(0)) {
        var row =
            store.first(
                "SELECT COUNT(*) n,COALESCE(SUM(last_seen_at>=?),0) seen FROM recruitment_jobs"
                    + " WHERE source=? AND job_category='技术' AND closed_at IS NULL",
                start,
                portal.name());
        if (complete(((Number) row.get("n")).longValue(), ((Number) row.get("seen")).longValue()))
          store.db.update(
              """
              UPDATE recruitment_jobs SET closed_at=IF(missing_since<CURRENT_DATE,CURRENT_TIMESTAMP,NULL),
               missing_since=COALESCE(missing_since,CURRENT_DATE)
               WHERE source=? AND job_category='技术' AND last_seen_at<? AND closed_at IS NULL
              """,
              portal.name(),
              start);
      }
      return counts;
    } finally {
      running.remove(portal);
    }
  }

  static boolean complete(long total, long seen) {
    return seen > 0 && seen >= total * 0.6;
  }

  static final String UPSERT =
      """
      INSERT INTO recruitment_jobs(source,source_job_id,company,title,city,published_at,source_updated_at,apply_url,
       responsibilities,requirements,recruitment_type,job_category,city_cn,skill_tags,requirement_tags)
      VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
      ON DUPLICATE KEY UPDATE missing_since=NULL,closed_at=NULL,
      company=VALUES(company),title=VALUES(title),city=VALUES(city),
      published_at=COALESCE(VALUES(published_at),published_at),
      source_updated_at=COALESCE(VALUES(source_updated_at),source_updated_at),
      apply_url=VALUES(apply_url),
      responsibilities=COALESCE(NULLIF(VALUES(responsibilities),''),responsibilities),
      requirements=COALESCE(NULLIF(VALUES(requirements),''),requirements),
      recruitment_type=VALUES(recruitment_type),job_category=VALUES(job_category),city_cn=VALUES(city_cn),
      skill_tags=IF(responsibilities=VALUES(responsibilities) AND requirements=VALUES(requirements),VALUES(skill_tags),NULL),
      requirement_tags=IF(requirements=VALUES(requirements),VALUES(requirement_tags),NULL),
      last_seen_at=CURRENT_TIMESTAMP
      """;

  List<Map<String, Object>> tags(List<?> rows) {
    List<Map<String, Object>> tags = list(algorithm.call("tags", Map.of("jobs", rows)).get("rows"));
    check(tags.size() == rows.size(), 503, "岗位分类结果不完整。");
    return tags;
  }

  static String join(Map<String, Object> row, String k) {
    return String.join(",", Web.<String>list(row.get(k)));
  }

  int save(String channel, List<Posting> rows) {
    if (rows.isEmpty()) return 0;
    var labels = tags(rows);
    var args = new ArrayList<Object[]>();
    for (int i = 0; i < rows.size(); i++) {
      var p = rows.get(i);
      var tag = labels.get(i);
      boolean byteDance = p.source().equals("bytedance");
      String mode = byteDance ? p.kind() : str(tag.get("kind"));
      if (str(tag.get("city")).isEmpty() || (!byteDance && !"技术".equals(tag.get("category"))))
        continue;
      if ((!channel.equals("social") || p.source().equals("bilibili")) && !channel.equals(mode))
        continue;
      args.add(
          new Object[] {
            p.source(),
            p.id(),
            p.company(),
            p.title(),
            p.city(),
            p.published(),
            p.updated(),
            p.url(),
            p.responsibilities(),
            p.requirements(),
            mode,
            "技术",
            tag.get("city"),
            join(tag, "skills"),
            join(tag, "required")
          });
    }
    if (!args.isEmpty()) tx.executeWithoutResult(status -> store.db.batchUpdate(UPSERT, args));
    return args.size();
  }

  @PostMapping("/internal/v1/skills/refresh")
  synchronized Object refresh() {
    int count = 0;
    while (true) {
      var jobs =
          store.db.queryForList(
              "SELECT source,source_job_id,title,requirements,responsibilities,city,last_seen_at"
                  + " FROM recruitment_jobs WHERE "
                  + Store.VISIBLE
                  + " AND skill_tags IS NULL LIMIT 30");
      if (jobs.isEmpty()) return Map.of("updated", count);
      var labels = tags(jobs);
      var args = new ArrayList<Object[]>();
      for (int i = 0; i < jobs.size(); i++) {
        var row = jobs.get(i);
        var label = labels.get(i);
        args.add(
            new Object[] {
              join(label, "skills"),
              join(label, "required"),
              row.get("source"),
              row.get("source_job_id"),
              row.get("last_seen_at")
            });
      }
      store.db.batchUpdate(
          "UPDATE recruitment_jobs SET skill_tags=?,requirement_tags=? WHERE source=? AND"
              + " source_job_id=? AND last_seen_at=? AND skill_tags IS NULL",
          args);
      count += jobs.size();
    }
  }
}
