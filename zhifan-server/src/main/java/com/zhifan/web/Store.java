package com.zhifan.web;

import static com.zhifan.web.Web.*;

import java.io.IOException;
import java.util.*;
import org.springframework.core.io.ClassPathResource;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;
import tools.jackson.databind.json.JsonMapper;

@Component
public class Store {
  final JdbcTemplate db;
  final JsonMapper json;
  final Map<String, Object> dict;
  final Set<String> skills = new TreeSet<>();

  Store(JdbcTemplate db, JsonMapper json) throws IOException {
    this.db = db;
    this.json = json;
    dict =
        obj(
            json.readValue(
                new ClassPathResource("dictionary.json").getContentAsByteArray(), Map.class));
    obj(dict.get("skills")).values().forEach(x -> skills.add(str(x)));
  }

  Map<String, Object> read(Object data) {
    return data == null ? fields() : obj(json.readValue(str(data), Map.class));
  }

  Map<String, Object> first(String sql, Object... args) {
    var rows = db.queryForList(sql, args);
    return rows.isEmpty() ? fields() : rows.getFirst();
  }

  void lock(long u) {
    check(!first("SELECT id FROM users WHERE id=? FOR UPDATE", u).isEmpty(), 401, "用户不存在。");
  }

  record Resume(Map<String, Object> data, long revision) {
    Map<String, Object> profile() {
      var result = new LinkedHashMap<>(data);
      result.remove("attachment");
      return result;
    }
  }

  Resume resume(long u) {
    var r = first("SELECT version,profile FROM user_resumes WHERE user_id=?", u);
    return new Resume(read(r.get("profile")), ((Number) r.getOrDefault("version", 0)).longValue());
  }

  Map<String, Object> prefs(long u) {
    return read(
        first("SELECT settings FROM career_preferences WHERE user_id=?", u).get("settings"));
  }

  static final String VISIBLE = "closed_at IS NULL AND city_cn<>'' AND job_category='技术'";

  Map<String, Object> job(String source, String key) {
    var j =
        first(
            """
            SELECT source,source_job_id,company,title,city_cn AS city,published_at,source_updated_at,
            responsibilities,requirements,apply_url,recruitment_type,job_category,skill_tags,requirement_tags,
            DATE(first_seen_at) AS added_on, closed_at FROM recruitment_jobs WHERE source=? AND source_job_id=? AND
            """
                + VISIBLE,
            source,
            key);
    check(!j.isEmpty(), 404, "岗位不存在或已下线。");
    return j;
  }

  Map<String, Object> job(jakarta.servlet.http.HttpServletRequest r) {
    return job(param(r, "source"), param(r, "source_job_id"));
  }

  List<Map<String, Object>> records(long uid, String kind, boolean detail, Long id) {
    var rows =
        db.queryForList(
            "SELECT id,label,DATE_FORMAT(created_at,'%Y-%m-%d %H:%i') AS created"
                + (detail ? ",payload" : "")
                + " FROM career_records WHERE user_id=? AND kind=? "
                + (id == null ? "" : "AND id=? ")
                + "ORDER BY id DESC",
            id == null ? new Object[] {uid, kind} : new Object[] {uid, kind, id});
    if (detail) rows.forEach(row -> row.put("payload", read(row.get("payload"))));
    return rows;
  }

  Map<String, Object> record(long u, String kind, Long id) {
    var rows = records(u, kind, true, id);
    check(!rows.isEmpty(), 404, "记录不存在。");
    return rows.getFirst();
  }

  public long insert(long u, String kind, String label, Object payload) {
    var key = new org.springframework.jdbc.support.GeneratedKeyHolder();
    db.update(
        conn -> {
          var stmt =
              conn.prepareStatement(
                  "INSERT INTO career_records(user_id,kind,label,payload) VALUES(?,?,?,?)",
                  java.sql.Statement.RETURN_GENERATED_KEYS);
          stmt.setLong(1, u);
          stmt.setString(2, kind);
          stmt.setString(3, cut(label, 160));
          stmt.setString(4, json.writeValueAsString(payload));
          return stmt;
        },
        key);
    return key.getKey().longValue();
  }

  String label(Object type) {
    return str(obj(dict.get("types")).getOrDefault(str(type), "待确认"));
  }

  public Map<String, Object> rankInput(com.zhifan.dto.RecommendationRequest req) {
    var profile = resume(req.user()).profile();
    var role = str(obj(profile.get("personal")).get("target_role"));
    profile.put("personal", Map.of("target_role", role));
    return fields(
        "user",
        req.user(),
        "version",
        req.version(),
        "profile",
        profile,
        "preferences",
        prefs(req.user()));
  }
}
