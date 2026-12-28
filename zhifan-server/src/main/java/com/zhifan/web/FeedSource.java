package com.zhifan.web;

import static com.zhifan.web.Web.*;
import static java.nio.charset.StandardCharsets.UTF_8;

import java.io.*;
import java.net.*;
import java.net.http.*;
import java.time.*;
import java.time.format.DateTimeFormatter;
import java.util.*;
import java.util.function.Consumer;
import java.util.regex.Pattern;
import java.util.stream.Collectors;
import org.jsoup.Jsoup;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/** Each scan owns its browser cookies. Only the listed public job portals are contacted. */
final class FeedSource implements AutoCloseable {
  enum Portal {
    kuaishou("快手", "campus.kuaishou.cn", "id"),
    meituan("美团", "job.meituan.com", "jobUnionId"),
    jd("京东", "zhaopin.jd.com", "requirementId"),
    xiaohongshu("小红书", "job.xiaohongshu.com", "positionId"),
    didi("滴滴", "talent.didiglobal.com", "jdId"),
    netease("网易", "hr.163.com", "id"),
    bilibili("哔哩哔哩", "jobs.bilibili.com", "id"),
    baidu("百度", "talent.baidu.com", "postId"),
    bytedance("字节跳动", "jobs.bytedance.com", "id"),
    tencent("腾讯", "careers.tencent.com", "PostId");
    final String company, root, key;

    Portal(String company, String host, String key) {
      this.company = company;
      this.root = "https://" + host;
      this.key = key;
    }

    List<String> channels() {
      return switch (this) {
        case jd, didi, netease -> List.of("social");
        case kuaishou -> List.of("intern", "campus");
        default -> List.of("intern", "campus", "social");
      };
    }
  }

  final Portal portal;
  final JsonMapper json;
  final Map<String, String> headers = new HashMap<>();
  final HttpClient http =
      HttpClient.newBuilder()
          .connectTimeout(Duration.ofSeconds(8))
          .cookieHandler(new CookieManager())
          .build();
  final String user = id(),
      query = System.currentTimeMillis() + String.format("%08d", new Random().nextInt(100000000));
  final String root, kind, baidu;
  final boolean social;
  static final String QQ = "https://join.qq.com", MT = "https://zhaopin.meituan.com";
  static final Map<String, Object> JD =
      fields("workCityJson", "[]", "jobTypeJson", "[]", "depTypeJson", "[]", "jobSearch", "");

  FeedSource(Portal p, String channel, JsonMapper json) {
    this.json = json;
    portal = p;
    kind = channel;
    social = channel.equals("social");
    root = p.root;
    baidu = social ? "SOCIAL" : kind.equals("intern") ? "INTERN" : "GRADUATE";
  }

  public void close() {
    http.close();
  }

  static String encode(String s) {
    return URLEncoder.encode(s, UTF_8);
  }

  static String clean(String text) {
    if (text.contains("<") || text.contains("&"))
      text =
          Jsoup.parseBodyFragment(text.replaceAll("(?i)<(?:br\\s*/?|/p|/div|/li)>", "\n"))
              .body()
              .wholeText();
    return text.replace((char) 160, ' ')
        .replaceAll("[\\t ]+", " ")
        .replaceAll("\\s*\\R\\s*", "\n")
        .strip();
  }

  static String val(JsonNode n, String... names) {
    for (String key : names) {
      String text = clean(n.path(key).asString(""));
      if (!text.isEmpty()) return text;
    }
    return "";
  }

  static LocalDate date(String text) {
    try {
      if (text.matches("\\d+")) {
        long t = Long.parseLong(text);
        return (t >= 100000000000L ? Instant.ofEpochMilli(t) : Instant.ofEpochSecond(t))
            .atZone(CN)
            .toLocalDate();
      }
      var m = Pattern.compile("^\\d{4}-\\d{1,2}-\\d{1,2}").matcher(text.replaceAll("[年月/]", "-"));
      if (m.find())
        return LocalDate.parse(
            m.group(),
            DateTimeFormatter.ofPattern("uuuu-M-d")
                .withResolverStyle(java.time.format.ResolverStyle.STRICT));
    } catch (DateTimeException | NumberFormatException ignored) {
    }
    return null;
  }

  static String cities(JsonNode arr, String first) {
    var names = new LinkedHashSet<String>();
    names.add(first);
    for (var c : arr) names.add(c.isString() ? c.asString() : val(c, "name"));
    names.remove("");
    return String.join("、", names);
  }

  String fetch(String url, Object body) throws IOException, InterruptedException {
    var b =
        HttpRequest.newBuilder(URI.create(url))
            .timeout(Duration.ofSeconds(25))
            .header("User-Agent", "JobListingCollector/1.0");
    headers.forEach(b::header);
    if (body != null) {
      boolean form = portal == Portal.baidu || portal == Portal.jd;
      String value =
          form
              ? obj(body).entrySet().stream()
                  .map(e -> encode(e.getKey()) + "=" + encode(str(e.getValue())))
                  .collect(Collectors.joining("&"))
              : json.writeValueAsString(body);
      b.header("Content-Type", form ? "application/x-www-form-urlencoded" : "application/json")
          .POST(HttpRequest.BodyPublishers.ofString(value));
    }
    for (int attempt = 0; attempt < 2; attempt++) {
      Thread.sleep(attempt == 0 ? 500 : 2500);
      var response = http.send(b.build(), HttpResponse.BodyHandlers.ofInputStream());
      try (var input = response.body()) {
        int code = response.statusCode();
        if (code == 200) {
          var bytes = input.readNBytes(8388609);
          if (bytes.length > 8388608) throw new IOException("Oversized page");
          return new String(bytes, UTF_8).replaceFirst("^" + (char) 65279, "");
        }
        if (code == 404 || code == 410) throw new FileNotFoundException();
        if (code < 500) throw new IOException("Portal HTTP " + code);
      }
    }
    throw new IOException("Portal unavailable");
  }

  JsonNode read(String path, Object payload) throws IOException, InterruptedException {
    return json.readTree(fetch(path.startsWith("/") ? root + path : path, payload));
  }

  static JsonNode ok(JsonNode root, String path, String expected) throws IOException {
    if (!root.at(path).asString("").equals(expected))
      throw new IOException("Unexpected portal response");
    return root.path("data");
  }

  void csrf() throws IOException, InterruptedException {
    String token = val(read("/api/auth/v1/csrf/token", null), "data");
    if (token.isBlank()) throw new IOException("Missing portal token");
    headers.put("X-CSRF", token);
  }

  record Page(JsonNode rows, int total) {}

  Page page(int n, int jdCount) throws IOException, InterruptedException {
    JsonNode data;
    Object args = fields("pageNum", n, "pageSize", 50);
    String rows = "list", total = "total";
    switch (portal) {
      case kuaishou -> {
        var result = read("/recruit/campus/e/api/v1/open/positions/simple", args);
        ok(result, "/code", "0");
        data = result.path("result");
      }
      case meituan -> {
        var body =
            fields(
                "page",
                fields("pageSize", 50, "pageNo", n),
                "jobShareType",
                "1",
                "u_query_id",
                user,
                "r_query_id",
                query);
        boolean campus = kind.equals("campus");
        if (!social)
          body.putAll(
              fields(
                  "keywords",
                  "",
                  "cityList",
                  List.of(),
                  "department",
                  List.of(),
                  "jfJgList",
                  List.of(),
                  "specialCode",
                  List.of(),
                  "jobType",
                  List.of(
                      fields(
                          "code",
                          campus ? "1" : "2",
                          "subCode",
                          List.of("1", "3", campus ? "7" : "6")))));
        data =
            ok(
                read(
                    social
                        ? "/api/official/mobile/job/getJobList"
                        : MT + "/api/official/job/getJobList",
                    body),
                "/status",
                "1");
        return new Page(data.path("list"), data.at("/page/totalCount").asInt(-1));
      }
      case jd -> {
        var body = fields("pageIndex", n, "pageSize", 50);
        body.putAll(JD);
        return new Page(read("/web/job/job_list", body), jdCount);
      }
      case xiaohongshu ->
          data =
              ok(
                  read(
                      "/websiterecruit/position/pageQueryPosition",
                      fields(
                          "positionName", "", "pageNum", n, "pageSize", 50, "recruitType", kind)),
                  "/success",
                  "true");
      case didi -> {
        data =
            ok(
                read("/recruit-portal-service/api/job/front/list?page=" + n + "&size=50", null),
                "/meta/code",
                "0");
        rows = "items";
      }
      case netease ->
          data =
              ok(
                  read("/api/hr163/position/queryPage", fields("currentPage", n, "pageSize", 50)),
                  "/code",
                  "200");
      case bilibili -> {
        String path = "/api/" + (social ? "srs" : "campus") + "/position/positionList";
        var result = read(path, args);
        if (result.path("code").asInt(1) == -3) {
          csrf();
          result = read(path, args);
        }
        data = ok(result, "/code", "0");
      }
      case baidu ->
          data =
              ok(
                  read(
                      "/httservice/getPostListNew",
                      fields(
                          "recruitType",
                          baidu,
                          "curPage",
                          n,
                          "pageSize",
                          20,
                          "keyWord",
                          "",
                          "projectType",
                          "")),
                  "/status",
                  "ok");
      case tencent -> {
        if (social) {
          var res =
              read(
                  "/tencentcareer/api/post/Query?pageIndex="
                      + n
                      + "&pageSize=20&area=cn&attrId=1&language=zh-cn",
                  null);
          ok(res, "/Code", "200");
          data = res.path("Data");
          rows = "Posts";
          total = "Count";
        } else {
          data =
              ok(
                  read(
                      QQ + "/api/v1/position/searchPosition",
                      fields(
                          "pageIndex",
                          n,
                          "pageSize",
                          20,
                          "workCountryType",
                          0,
                          "projectMappingIdList",
                          kind.equals("intern") ? List.of(2, 12, 20) : List.of(1, 14, 16))),
                  "/status",
                  "0");
          rows = "positionList";
          total = "count";
        }
      }
      default -> throw new IOException("Unsupported listing");
    }
    return new Page(data.path(rows), data.path(total).asInt(-1));
  }

  record Posting(
      String source,
      String id,
      String company,
      String title,
      String city,
      LocalDate published,
      LocalDate updated,
      String url,
      String responsibilities,
      String requirements,
      String kind,
      String category,
      String label) {}

  Posting convert(JsonNode p, String key) throws IOException, InterruptedException {
    String encoded = encode(key),
        t = "",
        city = "",
        pub = "",
        updated = "",
        url = "",
        work = "",
        req = "",
        category = "",
        mode = kind,
        label = "";
    switch (portal) {
      case kuaishou -> {
        if (!val(p, "positionNatureCode").equals(kind.equals("intern") ? "intern" : "fulltime")
            || !p.path("ifShowRecruitWebsite").asBoolean(true)) return null;
        key = "campus-" + key;
        t = val(p, "name");
        city = cities(p.path("workLocationDicts"), "");
        pub = val(p, "releaseTime");
        updated = val(p, "updateTime");
        url = root + "/#/campus/job-info/" + encoded;
        work = val(p, "description");
        req = val(p, "positionDemand");
      }
      case meituan -> {
        t = val(p, "name");
        city = cities(p.path("cityList"), "");
        pub = val(p, "firstPostTime");
        updated = val(p, "refreshTime");
        mode =
            Map.of("1", "campus", "2", "intern", "3", "social")
                .getOrDefault(val(p, "jobType"), kind);
        url =
            MT
                + "/web/position/detail?jobUnionId="
                + encoded
                + "&highlightType="
                + (mode.equals("social") ? "social" : "campus");
        work = val(p, "jobDuty");
        req = val(p, "jobRequirement");
        category = val(p, "jobFamily");
      }
      case jd -> {
        t = val(p, "positionNameOpen", "positionName");
        city = val(p, "workCity");
        pub = val(p, "publishTime");
        url = root + "/web/job-info-detail?requementId=" + encoded;
        work = val(p, "workContent");
        req = val(p, "qualification");
        category = val(p, "jobType");
      }
      case xiaohongshu -> {
        t = val(p, "positionName");
        city = val(p, "workplace");
        pub = val(p, "publishTime");
        url =
            root
                + (social ? "/social" : kind.equals("campus") ? "/campus" : "/campus/intern")
                + "/position/"
                + encoded;
        work = val(p, "duty");
        req = val(p, "qualification");
        category = val(p, "directionName", "jobType");
      }
      case didi -> {
        t = val(p, "jobName");
        city = val(p, "workArea");
        updated = val(p, "refreshTime");
        url = root + "/social/jobDetail?jdId=" + encoded;
        work = val(p, "jobDuty");
        req = val(p, "jobQualification");
        category = val(p, "jobTypeName");
      }
      case netease -> {
        t = val(p, "name");
        city = cities(p.path("workPlaceNameList"), "");
        updated = val(p, "updateTime");
        url = root + "/job-detail.html?id=" + encoded;
        work = val(p, "description");
        req = val(p, "requirement");
        category = val(p, "firstPostTypeName");
      }
      case bilibili -> {
        t = val(p, "positionName");
        city = val(p, "workLocation");
        pub = val(p, "pushTime");
        url = root + (social ? "/social" : "/campus") + "/positions/" + encoded;
        label = val(p, "positionTypeName");
        mode = social ? "social" : "campus";
        category = val(p, "postCodeName");
        var parts =
            val(p, "positionDescription")
                .split(
                    "(?im)^[ \\t【\\[]*(?:任职要求|任职资格|职位要求|岗位要求|工作要求|岗位资格|招聘要求|Requirements|Qualifications)[】\\] \\t]*(?:[：:]|(?=\\n|$))",
                    2);
        work = parts[0].replaceFirst("^(工作职责|岗位职责|职位职责|职位描述)[：:]", "").strip();
        if (parts.length > 1) req = parts[1].strip();
      }
      case baidu -> {
        t = val(p, "name");
        city = val(p, "workPlace");
        pub = val(p, "publishDate");
        updated = val(p, "updateDate");
        url = root + "/jobs/detail/" + baidu + "/" + encoded;
        work = val(p, "workContent");
        req = val(p, "serviceCondition");
        category = val(p, "postType");
      }
      case tencent -> {
        if (social) {
          var res =
              read("/tencentcareer/api/post/ByPostId?postId=" + encoded + "&language=zh-cn", null);
          ok(res, "/Code", "200");
          var d = res.path("Data");
          t = val(d, "RecruitPostName");
          if (t.isBlank()) t = val(p, "RecruitPostName");
          city = val(d, "LocationName");
          if (city.isBlank()) city = val(p, "LocationName");
          updated = val(d, "LastUpdateTime");
          if (updated.isBlank()) updated = val(p, "LastUpdateTime");
          url = root + "/jobdesc.html?postId=" + encoded;
          work = val(d, "Responsibility");
          req = val(d, "Requirement");
          category = val(d, "CategoryName");
          if (category.isBlank()) category = val(p, "CategoryName");
        } else {
          var d =
              read(QQ + "/api/v1/jobDetails/getJobDetailsByPostId?postId=" + encoded, null)
                  .path("data");
          t = val(p, "positionTitle");
          city = val(p, "workCities").replace("总部", "").strip().replaceAll("\\s+", "、");
          url = QQ + "/post_detail.html?postid=" + encoded;
          work = val(d, "desc", "topicDetail");
          req = val(d, "request", "topicRequirement");
          category =
              Map.of("2", "技术", "3", "产品", "4", "设计", "5", "市场", "6", "职能", "7", "技术")
                  .getOrDefault(val(p, "positionFamily"), "");
        }
      }
      case bytedance -> {
        mode =
            Map.of("101", "social", "201", "campus", "202", "intern", "301", "intern")
                .get(val(p.path("recruit_type"), "id"));
        if (!kind.equals(mode) || p.path("channel_online_status").asInt(0) != 1 || !beijing(p))
          return null;
        city = byteCities(p);
        t = val(p, "title");
        pub = val(p, "publish_time");
        url = root + (social ? "/experienced" : "/campus") + "/position/" + encoded + "/detail";
        work = val(p, "description");
        req = val(p, "requirement");
        category = "技术";
      }
    }
    if (t.isEmpty() || city.isEmpty() || work.isEmpty() && req.isEmpty()) return null;
    return new Posting(
        portal.name(),
        key,
        portal.company,
        t,
        city,
        date(pub),
        date(updated),
        url,
        work,
        req,
        mode,
        category,
        label);
  }

  static String byteCities(JsonNode p) {
    return cities(p.path("city_list"), val(p.path("city_info"), "name"));
  }

  static boolean beijing(JsonNode p) {
    var c = p.path("job_category");
    String cat = val(c.path("parent"), "id");
    return (cat.isEmpty() ? val(c, "id") : cat).equals("6704215862603155720")
        && byteCities(p).contains("北京");
  }

  void related(Consumer<Posting> emit) throws IOException, InterruptedException {
    String channel = social ? "society" : "campus";
    headers.putAll(
        Map.of(
            "Portal-Channel",
            channel,
            "Portal-Platform",
            "pc",
            "Accept-Language",
            "zh-CN",
            "website-path",
            channel,
            "Referer",
            root + (social ? "/experienced" : "/campus") + "/position"));
    Set<String> seen = new LinkedHashSet<>();
    if (social) {
      var m =
          Pattern.compile(
                  "href=\"https?://(?:jobs\\.bytedance\\.com|job\\.toutiao\\.com)/(?:experienced/position/|society/position/detail/)(\\d+)")
              .matcher(fetch("https://seed.bytedance.com/zh/career", null));
      while (m.find()) seen.add(m.group(1));
      if (seen.isEmpty()) throw new IOException("Missing job links");
    } else
      seen.addAll(
          List.of(
              "7622248278591359285",
              "7628600470865348869",
              "7694628352997689653",
              "7694631292499593525",
              "7708593744442886453",
              "7707538824640858421",
              "7708646033999497477",
              "7709426690371864885",
              "7709427746365753605",
              "7706381878681782581"));
    var pending = new ArrayDeque<>(seen);
    for (int i = 0; i < 180 && !pending.isEmpty(); i++) {
      String key = pending.remove();
      JsonNode d;
      try {
        d =
            ok(
                read(
                    "/api/v1/job/posts/"
                        + key
                        + "?portal_type="
                        + (social ? 2 : 3)
                        + "&with_recommend=true",
                    null),
                "/code",
                "0");
      } catch (FileNotFoundException gone) {
        continue;
      }
      for (var rel : d.path("recommend_job_post_List")) {
        String id = val(rel, "id");
        if (id.matches("\\d{1,30}") && beijing(rel) && seen.add(id)) pending.add(id);
      }
      var job = convert(d.path("job_post_detail"), key);
      if (job != null) emit.accept(job);
    }
  }

  void scan(Set<String> interns, Consumer<Posting> emit) throws IOException, InterruptedException {
    int count = 0;
    switch (portal) {
      case bytedance -> {
        related(emit);
        return;
      }
      case baidu -> {
        String page = root + "/jobs/" + (social ? "social-list" : "list");
        headers.putAll(Map.of("Origin", root, "Referer", page));
        fetch(page, null);
      }
      case bilibili -> {
        headers.putAll(Map.of("X-AppKey", "ops.ehr-api.auth", "X-UserType", "2"));
        csrf();
      }
      case jd -> {
        headers.put("X-Requested-With", "XMLHttpRequest");
        count = Integer.parseInt(fetch(root + "/web/job/job_count", JD).strip());
      }
      default -> {}
    }
    var seen = new HashSet<String>();
    for (int n = 1; n <= 2000; n++) {
      Page data = page(n, count);
      int before = seen.size();
      if (!data.rows.isArray() || data.total < 0) throw new IOException("Invalid page");
      for (var p : data.rows) {
        String key = val(p, portal == Portal.tencent && !social ? "postId" : portal.key);
        if (key.isEmpty()) throw new IOException("Missing job ID");
        if (!seen.add(key)) continue;
        if (portal == Portal.xiaohongshu) {
          if (kind.equals("intern")) interns.add(key);
          if (kind.equals("campus") && interns.contains(key)) continue;
        }
        try {
          var job = convert(p, key);
          if (job != null) emit.accept(job);
        } catch (FileNotFoundException gone) {
          if (portal != Portal.tencent) throw gone;
        }
      }
      if (seen.size() >= data.total) return;
      if (before == seen.size()) throw new IOException("Incomplete pagination");
    }
    throw new IOException("Page limit exceeded");
  }
}
