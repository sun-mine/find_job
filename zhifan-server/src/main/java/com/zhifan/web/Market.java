package com.zhifan.web;

import static com.zhifan.web.Web.*;

import com.zhifan.dto.CoachRequest;
import com.zhifan.service.AssistantService;
import jakarta.servlet.http.HttpServletRequest;
import java.time.*;
import java.util.*;
import java.util.regex.*;
import org.springframework.jdbc.core.RowCallbackHandler;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/career")
class Market {
  final Store store;
  final AssistantService coach;

  Market(Store s, AssistantService coach) {
    store = s;
    this.coach = coach;
  }

  static final Pattern DEGREE = Pattern.compile("大专|专科|本科|学士|硕士|博士");
  static final Pattern EXP = Pattern.compile("([1-9]\\d?)\\s*年(?:及?以上)?(?:相关|开发|工作|行业|项目)?经验");
  static final String[] LABELS = {"大模型 / AI", "算法", "后端", "前端", "客户端", "数据", "测试", "运维 / 安全"};
  static final List<Pattern> ROLES =
      List.of(
              "大模型|LLM|AIGC|Agent|生成式",
              "算法|机器学习|深度学习|推荐系统",
              "后端|服务端|后台开发|Java",
              "前端|前台开发",
              "客户端|iOS|Android",
              "数据|数仓",
              "测试|质量保障",
              "运维|SRE|安全")
          .stream()
          .map(x -> Pattern.compile(x, Pattern.CASE_INSENSITIVE))
          .toList();

  static String role(String title) {
    for (int i = 0; i < ROLES.size(); i++) if (ROLES.get(i).matcher(title).find()) return LABELS[i];
    return "其他技术";
  }

  private Map<String, Object> stats(int days) {
    var trend = new TreeMap<String, int[]>();
    var today = LocalDate.now(CN);
    for (int i = 0; i < days; i++) trend.put(today.minusDays(i).toString(), new int[2]);
    Map<String, Map<String, Integer>> counts = new TreeMap<>();
    for (String k : "companies cities skills types roles degrees experience".split(" "))
      counts.put(k, new TreeMap<>());
    int[] total = {0};
    store.db.query(
        """
        SELECT company,title,city_cn,recruitment_type,requirement_tags,LEFT(requirements,800) AS requirements,
        DATE(first_seen_at) AS added,DATE(closed_at) AS closed FROM recruitment_jobs
        WHERE city_cn<>'' AND job_category='技术'
        """,
        (RowCallbackHandler)
            rs -> {
              String added = str(rs.getString("added")), closed = str(rs.getString("closed"));
              if (trend.containsKey(added)) trend.get(added)[0]++;
              if (!closed.isEmpty()) {
                if (trend.containsKey(closed)) trend.get(closed)[1]++;
                return;
              }
              total[0]++;
              counts.get("companies").merge(rs.getString("company"), 1, Integer::sum);
              counts
                  .get("types")
                  .merge(store.label(rs.getString("recruitment_type")), 1, Integer::sum);
              counts.get("roles").merge(role(rs.getString("title")), 1, Integer::sum);
              for (String city : new HashSet<>(Arrays.asList(rs.getString("city_cn").split("、"))))
                counts.get("cities").merge(city, 1, Integer::sum);
              for (String tag : str(rs.getString("requirement_tags")).split(","))
                if (!tag.isEmpty()) counts.get("skills").merge(tag, 1, Integer::sum);
              var d = DEGREE.matcher(rs.getString("requirements"));
              var e = EXP.matcher(rs.getString("requirements"));
              counts.get("degrees").merge(d.find() ? d.group() : "未识别", 1, Integer::sum);
              counts.get("experience").merge(e.find() ? e.group(1) + " 年" : "未识别", 1, Integer::sum);
            });
    var data =
        fields("trend", trend, "total", total[0], "company_count", counts.get("companies").size());
    counts.forEach(
        (k, v) ->
            data.put(
                k,
                v.entrySet().stream()
                    .sorted(Map.Entry.<String, Integer>comparingByValue().reversed())
                    .limit(15)
                    .map(e -> List.of(e.getKey(), e.getValue()))
                    .toList()));
    return data;
  }

  @GetMapping("/market")
  Object market(HttpServletRequest r) {
    return stats(number(r, "days", 7) == 30 ? 30 : 7);
  }

  @GetMapping("/weekly")
  Object weekly(HttpServletRequest r) {
    var personal =
        store.first(
            """
            SELECT COUNT(IF(created_at>=CURRENT_DATE-INTERVAL 6 DAY,1,NULL)) collected,
            COUNT(IF(applied_on BETWEEN CURRENT_DATE-INTERVAL 6 DAY AND CURRENT_DATE,1,NULL)) applied,
            COUNT(IF(stage='interview',1,NULL)) interviews, COUNT(IF(stage='offer',1,NULL)) offers,
            (SELECT COUNT(*) FROM career_records WHERE user_id=? AND kind='practice' AND created_at>=CURRENT_DATE-INTERVAL 6 DAY) practice
            FROM job_tracks WHERE user_id=?
            """,
            uid(r),
            uid(r));
    return fields("market", stats(7), "personal", personal);
  }

  @PostMapping("/interpret")
  Object interpret() {
    var result =
        obj(
            coach.coach(
                new CoachRequest(
                    "根据七天岗位统计用中文写150字内求职周报，包含趋势、技能和行动建议。不能推断招聘人数。输出 {summary:'...'}。", stats(7))));
    String text = str(result.get("summary"));
    check(!text.isBlank(), 503, "暂时无法生成 AI 解读。");
    return Map.of("summary", cut(text, 600));
  }
}
