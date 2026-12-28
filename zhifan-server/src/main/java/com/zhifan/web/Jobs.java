package com.zhifan.web;

import static com.zhifan.web.Web.*;

import jakarta.servlet.http.HttpServletRequest;
import java.net.URI;
import java.time.*;
import java.util.*;
import java.util.regex.Pattern;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/jobs")
class Jobs {
  private final Store store;

  Jobs(Store store) {
    this.store = store;
  }

  static String like(String value) {
    return "%" + value.replace("!", "!!").replace("%", "!%").replace("_", "!_") + "%";
  }

  static boolean safeUrl(String value) {
    try {
      var u = URI.create(value);
      return u.getHost() != null
          && u.getUserInfo() == null
          && Set.of("http", "https").contains(u.getScheme());
    } catch (Exception invalid) {
      return false;
    }
  }

  @GetMapping("/companies")
  Object companies() {
    return Map.of(
        "companies",
        store.db.queryForList(
            "SELECT DISTINCT company FROM recruitment_jobs WHERE "
                + Store.VISIBLE
                + " AND company<>'' ORDER BY company",
            String.class));
  }

  @GetMapping("/{source}/{key}")
  Object detail(@PathVariable String source, @PathVariable String key) {
    var job = store.job(source, key);
    if (!safeUrl(str(job.get("apply_url")))) job.put("apply_url", null);
    job.put("recruitment_label", store.label(job.get("recruitment_type")));
    return job;
  }

  @GetMapping
  Object page(HttpServletRequest r) {
    var today = LocalDate.now(CN);
    long page = number(r, "page", r.getParameter("page") == null ? 1 : 0);
    String q = param(r, "q"),
        company = param(r, "company"),
        city = param(r, "city"),
        type = param(r, "type"),
        cat = param(r, "category");
    check(
        page > 0
            && q.length() <= 80
            && city.length() <= 80
            && company.length() <= 100
            && values(r, "skill").size() <= 12,
        400,
        "查询条件无效。");
    check(
        (type.isBlank() || obj(store.dict.get("types")).containsKey(type))
            && (cat.isBlank() || list(store.dict.get("categories")).contains(cat)),
        400,
        "岗位类型无效。");
    var args = new ArrayList<Object>();
    String where = " FROM recruitment_jobs WHERE " + Store.VISIBLE;
    if (!param(r, "added").isEmpty()) {
      LocalDate added = LocalDate.parse(param(r, "added"));
      check(!added.isAfter(today) && added.getYear() >= 1970, 400, "请选择有效日期。");
      where += " AND first_seen_at>=? AND first_seen_at<DATE_ADD(?,INTERVAL 1 DAY)";
      args.add(added);
      args.add(added);
    }
    if (!company.isBlank()) {
      where += " AND company=?";
      args.add(company);
    }
    if (!city.isBlank()) {
      where += " AND city_cn LIKE ? ESCAPE '!'";
      args.add(
          like(str(obj(store.dict.get("places")).getOrDefault(city, city.replaceFirst("市$", "")))));
    }
    if (!type.isBlank()) {
      where += " AND recruitment_type=?";
      args.add(type);
    }
    if (!cat.isBlank()) {
      where += " AND job_category=?";
      args.add(cat);
    }
    var aliases = obj(store.dict.get("skills"));
    var skills = new TreeSet<String>();
    for (String v : values(r, "skill")) {
      String term = str(aliases.get(v.toLowerCase(Locale.ROOT)));
      check(!term.isEmpty(), 400, "技能无效。");
      skills.add(term);
    }
    for (String token :
        aliases.containsKey(q.toLowerCase(Locale.ROOT)) ? new String[] {q} : q.split("[,，\\s]+")) {
      if (token.isBlank()) continue;
      var skill = aliases.get(token.toLowerCase(Locale.ROOT));
      if (skill != null) {
        skills.add(str(skill));
        continue;
      }
      where +=
          " AND (title LIKE ? ESCAPE '!' OR company LIKE ? ESCAPE '!' OR requirements LIKE ? ESCAPE"
              + " '!' OR responsibilities LIKE ? ESCAPE '!')";
      args.addAll(Collections.nCopies(4, like(token)));
    }
    for (String skill : skills) {
      var names =
          aliases.entrySet().stream()
              .filter(e -> e.getValue().equals(skill))
              .map(e -> Pattern.quote(e.getKey()))
              .toList();
      where +=
          " AND (FIND_IN_SET(?,skill_tags) OR (skill_tags IS NULL AND LOWER(CONCAT_WS('"
              + " ',title,requirements,responsibilities)) REGEXP ?))";
      args.add(skill);
      args.add("(^|[^a-z0-9])(" + String.join("|", names) + ")([^a-z0-9]|$)");
    }
    long count = store.db.queryForObject("SELECT COUNT(*)" + where, Long.class, args.toArray());
    page = Math.min(page, Math.max(1, (count + 11) / 12));
    args.add((page - 1) * 12);
    var jobs =
        store.db.queryForList(
            """
            SELECT source,source_job_id,company,title,city_cn AS city,published_at,source_updated_at,
            recruitment_type,job_category,DATE(first_seen_at) AS added_on,skill_tags
            """
                + where
                + """
                 ORDER BY (first_seen_at>=CURRENT_DATE) IS TRUE DESC,(recruitment_type='intern') DESC,
                 COALESCE(published_at,source_updated_at) DESC,last_seen_at DESC,source,source_job_id LIMIT 12 OFFSET ?
                """,
            args.toArray());
    for (var job : jobs) {
      job.put("recruitment_label", store.label(job.get("recruitment_type")));
      job.put(
          "skills",
          Arrays.stream(str(job.remove("skill_tags")).split(","))
              .filter(s -> !s.isEmpty())
              .sorted(
                  Comparator.<String, Boolean>comparing(s -> !skills.contains(s))
                      .thenComparing(s -> s))
              .toList());
    }
    var totals = new HashMap<String, Object>();
    for (var row :
        store.db.queryForList(
            "SELECT DATE(first_seen_at) d,COUNT(*) n FROM recruitment_jobs WHERE "
                + Store.VISIBLE
                + " AND first_seen_at>=CURRENT_DATE-INTERVAL 6 DAY GROUP BY DATE(first_seen_at)"))
      totals.put(str(row.get("d")), row.get("n"));
    var daily = new ArrayList<Object>();
    for (int i = 6; i >= 0; i--) {
      String day = today.minusDays(i).toString();
      daily.add(fields("date", day, "total", totals.getOrDefault(day, 0)));
    }
    return fields("jobs", jobs, "total", count, "page", page, "page_size", 12, "daily", daily);
  }
}
