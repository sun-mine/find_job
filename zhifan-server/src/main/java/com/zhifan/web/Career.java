package com.zhifan.web;

import static com.zhifan.web.Web.*;

import com.zhifan.client.RankClient;
import com.zhifan.dto.ApplicationRequest.*;
import com.zhifan.dto.PreferenceRequest;
import com.zhifan.service.*;
import jakarta.servlet.http.HttpServletRequest;
import java.time.*;
import java.util.*;
import org.springframework.http.*;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/career")
class Career {
  private final Store store;
  private final Recommendations rec;
  private final ApplicationService applications;
  private final PreferenceService preferences;
  private final RankClient algo;

  Career(Store s, Recommendations rec, ApplicationService a, PreferenceService p, RankClient algo) {
    store = s;
    this.rec = rec;
    applications = a;
    preferences = p;
    this.algo = algo;
  }

  @GetMapping("/recommend")
  Object recommend(HttpServletRequest r) throws InterruptedException {
    return rec.recommend(uid(r));
  }

  @PostMapping("/discover")
  Object search(HttpServletRequest r) {
    return rec.search(uid(r), param(r, "q"), param(r, "ai").equals("1"));
  }

  @PostMapping("/feedback")
  ResponseEntity<Void> feedback(HttpServletRequest r) {
    rec.feedback(uid(r), param(r, "receipt"), param(r, "event"));
    return ResponseEntity.noContent().build();
  }

  @PostMapping("/assist")
  Object assist(HttpServletRequest r) {
    return rec.assist(
        uid(r),
        values(r, "receipt"),
        param(r, "question"),
        Objects.requireNonNullElse(r.getParameter("scope"), "public"));
  }

  @PostMapping("/preferences")
  Object prefs(HttpServletRequest r) {
    var data = new HashMap<String, List<String>>();
    for (var k : List.of("cities", "keywords", "companies", "types", "skills"))
      data.put(k, values(r, k));
    long threshold = number(r, "threshold", -1);
    check(threshold >= 0 && threshold <= 100, 400, "请核对匹配度。");
    preferences.save(
        new PreferenceRequest(
            uid(r), data, store.skills, (int) threshold, "1".equals(param(r, "subscribe"))));
    return Map.of("ok", true);
  }

  @PostMapping("/save")
  Object save(HttpServletRequest r) {
    applications.save(
        new Save(uid(r), param(r, "source"), param(r, "source_job_id"), param(r, "receipt")));
    return Map.of("ok", true);
  }

  @PostMapping("/track")
  Object track(HttpServletRequest r) {
    boolean remove = "remove".equals(param(r, "action"));
    String stage = param(r, "stage"),
        notes = param(r, "notes"),
        label = param(r, "resume_label"),
        day = param(r, "applied_on"),
        next = param(r, "next_at");
    check(
        remove || STAGES.containsKey(stage) && notes.length() <= 4000 && label.length() <= 100,
        400,
        "请核对进度与备注。");
    var applied = day.isBlank() ? null : LocalDate.parse(day);
    var when = next.isBlank() ? null : LocalDateTime.parse(next);
    check(
        (applied == null || applied.getYear() >= 1000 && applied.getYear() <= 9999)
            && (when == null || when.getYear() >= 1000 && when.getYear() <= 9999),
        400,
        "无效日期。");
    applications.change(
        new Change(
            uid(r),
            number(r, "id", 0),
            number(r, "revision", 0),
            remove,
            stage,
            notes,
            label,
            applied,
            when));
    return Map.of("ok", true);
  }

  private List<Map<String, Object>> tracks(long u, List<String> ids) {
    List<Object> args = new ArrayList<>();
    args.add(u);
    args.addAll(ids);
    var rows =
        store.db.queryForList(
            """
            SELECT source,source_job_id,title,company,city_cn city,recruitment_type,
              DATE(first_seen_at) added_on,closed_at,skill_tags,requirement_tags,
              t.id,t.stage,t.applied_on,DATE_FORMAT(t.next_at,'%Y-%m-%dT%H:%i') next_at,t.resume_label,t.notes,t.revision,
              DATE_FORMAT(t.created_at,'%Y-%m-%dT%H:%i') created_at
            """
                + (ids.isEmpty() ? "" : ",requirements,responsibilities")
                + " FROM job_tracks t JOIN recruitment_jobs j USING(source,source_job_id) WHERE"
                + " t.user_id=? "
                + (ids.isEmpty()
                    ? ""
                    : "AND t.id IN ("
                        + String.join(",", Collections.nCopies(ids.size(), "?"))
                        + ") ")
                + "ORDER BY t.updated_at DESC,t.id DESC",
            args.toArray());
    if (ids.isEmpty())
      for (var row : rows) {
        row.put("closed", row.remove("closed_at") != null);
        row.remove("requirement_tags");
        row.put(
            "skills",
            Arrays.stream(str(row.remove("skill_tags")).split(","))
                .filter(x -> !x.isBlank())
                .toList());
        row.put("recruitment_label", store.label(row.get("recruitment_type")));
      }
    return rows;
  }

  @GetMapping("/workspace")
  Object workspace(HttpServletRequest r) {
    long u = uid(r);
    return fields(
        "jobs",
        tracks(u, List.of()),
        "stages",
        STAGES,
        "preferences",
        store.prefs(u),
        "unread",
        store.db.queryForObject(
            "SELECT COUNT(*) FROM career_digest WHERE user_id=? AND is_read=0", Long.class, u),
        "today",
        LocalDate.now(CN),
        "skills",
        store.skills);
  }

  @PostMapping("/compare")
  Object compare(HttpServletRequest r) {
    var ids = values(r, "id");
    check(
        !ids.isEmpty() && ids.size() <= 20 && ids.stream().allMatch(s -> s.matches("[0-9]{1,16}")),
        400,
        "请选择 1 至 20 个岗位。");
    var jobs = tracks(uid(r), ids);
    check(jobs.size() == ids.size(), 404, "岗位已移除。");
    return algo.call("compare", fields("jobs", jobs, "profile", store.resume(uid(r)).profile()));
  }

  @GetMapping("/messages")
  Object messages(HttpServletRequest r) {
    var rows =
        store.db.queryForList(
            "SELECT day,jobs,is_read FROM career_digest WHERE user_id=? ORDER BY day DESC LIMIT 30",
            uid(r));
    rows.forEach(row -> row.put("jobs", store.json.readValue(str(row.get("jobs")), List.class)));
    return Map.of("messages", rows);
  }

  @PostMapping("/read")
  Object read(HttpServletRequest r) {
    store.db.update("UPDATE career_digest SET is_read=1 WHERE user_id=?", uid(r));
    return Map.of("ok", true);
  }

  @GetMapping("/history")
  Object history(HttpServletRequest r) {
    long u = uid(r);
    return fields(
        "practice",
        store.records(u, "practice", true, null),
        "notes",
        store.records(u, "note", true, null),
        "plans",
        store.records(u, "plan", true, null));
  }

  @PostMapping("/record")
  Object record(HttpServletRequest r) {
    String kind = param(r, "kind"), text = param(r, "text"), label = param(r, "label");
    check(
        Set.of("note", "plan").contains(kind)
            && !label.isBlank()
            && label.length() <= 140
            && !text.isBlank()
            && text.length() <= 5000,
        400,
        "请核对标题和内容。");
    return Map.of("id", store.insert(uid(r), kind, label, Map.of("text", text)));
  }

  @PostMapping("/delete")
  Object delete(HttpServletRequest r) {
    return Map.of(
        "ok",
        store.db.update(
                "DELETE FROM career_records WHERE user_id=? AND id=? AND kind IN"
                    + " ('note','plan','version','practice')",
                uid(r),
                number(r, "id", 0))
            > 0);
  }

  @GetMapping("/changes")
  Object changes(HttpServletRequest r) {
    return Map.of(
        "entries",
        store.db.queryForList(
            "SELECT stamp,kind,SUBSTR(body,1,5000) AS body FROM search_events WHERE source=? AND"
                + " job=? ORDER BY seq DESC LIMIT 5",
            param(r, "source"),
            param(r, "source_job_id")));
  }

  @GetMapping("/archive/{track}")
  Object archive(@PathVariable long track, HttpServletRequest r) {
    var row = store.record(uid(r), "jd:" + track, null);
    var payload = obj(row.get("payload"));
    var job = obj(payload.get("job"));
    var profile = obj(payload.get("resume"));
    var report = algo.call("match", fields("job", job, "profile", profile));
    job.put("skills", report.get("strengths"));
    job.put("missing", report.get("missing"));
    if (!Jobs.safeUrl(str(job.get("apply_url")))) job.put("apply_url", null);
    var practice =
        store.records(uid(r), "practice", true, null).stream()
            .map(p -> obj(p.get("payload")))
            .filter(
                v ->
                    Objects.equals(v.get("source"), job.get("source"))
                        && Objects.equals(v.get("source_job_id"), job.get("source_job_id")))
            .limit(10)
            .toList();
    return fields(
        "job",
        job,
        "label",
        row.get("label"),
        "created",
        row.get("created"),
        "version",
        payload.get("version_id"),
        "revision",
        payload.get("revision"),
        "plan",
        report.get("plan"),
        "has_resume",
        !profile.isEmpty(),
        "practice",
        practice);
  }
}
