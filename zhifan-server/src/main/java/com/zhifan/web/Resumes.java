package com.zhifan.web;

import static com.zhifan.web.Web.*;

import com.zhifan.client.RankClient;
import com.zhifan.service.RecommendationService;
import jakarta.servlet.http.HttpServletRequest;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.*;
import org.springframework.stereotype.Controller;
import org.springframework.transaction.support.*;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.multipart.MultipartFile;
import org.springframework.web.servlet.ModelAndView;

@Controller
class Resumes {
  private final Store store;
  private final Pages pages;
  private final Path base;
  private final TransactionTemplate tx;
  private final RankClient algo;
  private final RecommendationService cache;
  private final Map<String, Object> personal, sections;
  private static final String TOKEN = "[a-f0-9]{32}\\.(pdf|docx|txt)";
  private static final String FILE = "[\\p{L}\\p{N}_·-]{1,40}_" + TOKEN;

  Resumes(
      Store s,
      Pages pages,
      TransactionTemplate tx,
      RankClient a,
      RecommendationService cache,
      @Value("${RESUME_DIR:data/resumes}") String dir) {
    store = s;
    this.pages = pages;
    this.tx = tx;
    algo = a;
    this.cache = cache;
    base = Path.of(dir);
    personal = obj(s.dict.get("personal"));
    sections = obj(s.dict.get("sections"));
  }

  private Path dir(long u, boolean pending) {
    return base.resolve(pending ? "pending" : "saved").resolve("" + u);
  }

  private ModelAndView editor(
      HttpServletRequest r, Map<String, Object> data, long version, boolean preview, String token) {
    var notice = r.getSession().getAttribute("notice");
    r.getSession().removeAttribute("notice");
    var fields = new LinkedHashMap<>(data);
    if (data.containsKey("personal")) {
      fields.putAll(obj(data.get("personal")));
      obj(data.get("sections"))
          .forEach((key, values) -> fields.put(key, String.join("\n\n", Web.<String>list(values))));
    }
    return pages
        .page(r, "resume")
        .addAllObjects(
            fields(
                "fields",
                fields,
                "version",
                version,
                "personal_fields",
                personal,
                "section_fields",
                sections,
                "preview",
                preview,
                "versionPreview",
                r.getServletPath().startsWith("/resume/version/"),
                "getMethod",
                r.getMethod().equals("GET"),
                "messages",
                notice == null ? List.of() : List.of(notice),
                "upload_token",
                token,
                "attachment",
                str(data.get("attachment")),
                "max_text_chars",
                30000,
                "pasted",
                ""));
  }

  @GetMapping("/resume")
  ModelAndView resume(HttpServletRequest r) {
    var current = store.resume(uid(r));
    return editor(r, current.data(), current.revision(), false, "");
  }

  @GetMapping("/resume/version/{item}")
  ModelAndView preview(HttpServletRequest r, @PathVariable long item) {
    return editor(
        r,
        obj(store.record(uid(r), "version", item).get("payload")),
        store.resume(uid(r)).revision(),
        true,
        "");
  }

  static ResponseEntity<byte[]> download(String name, byte[] bytes, String type) {
    return ResponseEntity.ok()
        .contentType(MediaType.parseMediaType(type))
        .header(
            "Content-Disposition",
            ContentDisposition.attachment()
                .filename(name, StandardCharsets.UTF_8)
                .build()
                .toString())
        .body(bytes);
  }

  @GetMapping("/resume/attachment")
  ResponseEntity<byte[]> attachment(HttpServletRequest r) throws IOException {
    String name = str(store.resume(uid(r)).data().get("attachment"));
    check(name.matches(FILE), 404, "附件不存在。");
    Path path = dir(uid(r), false).resolve(name);
    check(Files.isRegularFile(path, LinkOption.NOFOLLOW_LINKS), 404, "附件不存在。");
    return download(name, Files.readAllBytes(path), "application/octet-stream");
  }

  @PostMapping("/resume/cancel")
  ModelAndView cancel(HttpServletRequest r) throws IOException {
    String token = param(r, "upload_token");
    if (token.matches(TOKEN)) Files.deleteIfExists(dir(uid(r), true).resolve(token));
    return Pages.redirect("/resume" + Pages.matchQuery(r));
  }

  @PostMapping("/resume/parse")
  ModelAndView parse(
      HttpServletRequest r,
      @RequestParam(value = "resume_file", required = false) MultipartFile file)
      throws IOException {
    String text = param(r, "resume_text"), token = "";
    long v = number(r, "version", -1);
    boolean has = file != null && !file.isEmpty();
    check(has == text.isEmpty() && text.length() <= 30000, 400, "请上传文件或粘贴简历文字。");
    Map<String, Object> request = fields("text", text);
    byte[] bytes = null;
    if (has) {
      String name = str(file.getOriginalFilename()).toLowerCase(Locale.ROOT);
      check(
          name.matches(".*\\.(docx|pdf|txt)") && file.getSize() <= 5242880,
          400,
          "请上传 5 MB 以内的 PDF、DOCX 或 TXT 文件。");
      token = id() + name.substring(name.lastIndexOf('.'));
      bytes = file.getBytes();
      request = fields("name", token, "file", Base64.getEncoder().encodeToString(bytes));
    }
    var parsed = algo.call("parse", request);
    check(store.resume(uid(r)).revision() == v, 409, "简历已更新。");
    if (has) {
      Path folder = dir(uid(r), true);
      Files.createDirectories(folder);
      Files.write(folder.resolve(token), bytes, StandardOpenOption.CREATE_NEW);
      try (var files = Files.list(folder)) {
        for (Path path : files.filter(p -> p.getFileName().toString().matches(TOKEN)).toList())
          if (Files.getLastModifiedTime(path).toMillis() < System.currentTimeMillis() - 86400000L)
            Files.deleteIfExists(path);
      }
    }
    return editor(r, parsed, v, true, token);
  }

  static List<String> entries(String input) {
    return Arrays.stream(input.replace("\r\n", "\n").replace('\r', '\n').split("\\n\\s*\\n"))
        .map(String::strip)
        .filter(s -> !s.isEmpty())
        .toList();
  }

  static void remove(Path file) {
    try {
      Files.deleteIfExists(file);
    } catch (IOException ex) {
      org.slf4j.LoggerFactory.getLogger(Resumes.class).warn("Attachment cleanup failed");
    }
  }

  private void persist(long u, long version, Map<String, Object> data, String token) {
    tx.executeWithoutResult(
        status -> {
          store.lock(u);
          var old = store.resume(u);
          check(old.revision() == version, 409, "简历已在其他页面更新，请刷新。");
          var cleanup = new ArrayList<Path>();
          var saved = dir(u, false);
          var pending = dir(u, true);
          var previous = str(old.data().get("attachment"));
          try {
            if (data.isEmpty()) {
              for (Path folder : List.of(saved, pending))
                if (Files.isDirectory(folder))
                  try (var paths = Files.list(folder)) {
                    paths
                        .filter(
                            path ->
                                path.getFileName()
                                    .toString()
                                    .matches(folder.equals(saved) ? FILE : TOKEN))
                        .forEach(cleanup::add);
                  }
              store.db.update(
                  "DELETE FROM career_records WHERE user_id=? AND (kind IN"
                      + " ('version','practice','plan','autofill') OR kind LIKE 'jd:%')",
                  u);
              store.db.update("DELETE FROM career_digest WHERE user_id=?", u);
            } else if (!token.isEmpty()) {
              check(token.matches(TOKEN), 400, "附件无效。");
              Path file = pending.resolve(token);
              check(
                  Files.isRegularFile(file, LinkOption.NOFOLLOW_LINKS)
                      && System.currentTimeMillis() - Files.getLastModifiedTime(file).toMillis()
                          < 86400000L,
                  409,
                  "附件已失效。");
              String name =
                  cut(
                      str(obj(data.get("personal")).get("name"))
                          .replaceAll("[^\\p{L}\\p{N}·-]+", "_"),
                      40);
              check(name.matches(".*[\\p{L}\\p{N}].*"), 400, "请填写姓名。");
              Files.createDirectories(saved);
              Path target = saved.resolve(name + "_" + token);
              Files.createLink(target, file);
              data.put("attachment", target.getFileName().toString());
              TransactionSynchronizationManager.registerSynchronization(
                  new TransactionSynchronization() {
                    public void afterCompletion(int outcome) {
                      if (outcome == STATUS_ROLLED_BACK) remove(target);
                    }
                  });
              cleanup.add(file);
              if (previous.matches(FILE)) cleanup.add(saved.resolve(previous));
            } else if (previous.matches(FILE)) data.put("attachment", previous);
          } catch (IOException e) {
            throw new UncheckedIOException(e);
          }
          String value = store.json.writeValueAsString(data);
          if (version == 0)
            store.db.update("INSERT INTO user_resumes(user_id,profile) VALUES(?,?)", u, value);
          else
            check(
                store.db.update(
                        "UPDATE user_resumes SET version=version+1,profile=? WHERE user_id=? AND"
                            + " version=?",
                        value,
                        u,
                        version)
                    == 1,
                409,
                "简历版本已过期。");
          TransactionSynchronizationManager.registerSynchronization(
              new TransactionSynchronization() {
                public void afterCommit() {
                  cleanup.forEach(Resumes::remove);
                }
              });
        });
    try {
      cache.clear(u);
    } catch (RuntimeException ignored) {
      /* Version changed. */
    }
  }

  @PostMapping("/resume/clear")
  ModelAndView clear(HttpServletRequest r) {
    check("clear".equals(param(r, "confirm")), 400, "请先确认清空。");
    persist(uid(r), number(r, "version", -1), fields(), "");
    r.getSession().removeAttribute("resumeMatch");
    r.getSession().setAttribute("notice", "已清空简历和附件。");
    return Pages.redirect("/resume" + Pages.matchQuery(r));
  }

  @PostMapping("/resume/save")
  ModelAndView save(HttpServletRequest r) {
    var p = fields();
    var s = fields();
    int length = 0;
    for (String k : personal.keySet()) {
      String v = param(r, k);
      check(v.length() <= 255, 400, "个人信息过长。");
      length += v.length();
      if (!v.isEmpty()) p.put(k, v);
    }
    for (String k : sections.keySet()) {
      String v = param(r, k);
      length += v.length();
      if (!v.isEmpty()) s.put(k, entries(v));
    }
    String match = Pages.matchQuery(r);
    check(length > 0 && length <= 30000 && (match.isEmpty() || !s.isEmpty()), 400, "请核对简历内容及长度。");
    persist(
        uid(r),
        number(r, "version", -1),
        fields("personal", p, "sections", s),
        param(r, "upload_token"));
    if (!match.isEmpty()) {
      r.getSession().setAttribute("resumeMatch", match);
      return Pages.redirect("/" + match);
    }
    r.getSession().setAttribute("notice", "简历已保存。");
    return Pages.redirect("/resume");
  }

  @GetMapping("/api/career/versions")
  @ResponseBody
  Object versions(HttpServletRequest r) {
    var c = store.resume(uid(r));
    var p = c.profile();
    return fields(
        "profile",
        p,
        "revision",
        c.revision(),
        "labels",
        sections,
        "history",
        store.records(uid(r), "version", false, null),
        "points",
        algo.call("points", Map.of("profile", p)).get("points"));
  }

  @GetMapping("/api/career/version/{item}")
  @ResponseBody
  ResponseEntity<?> version(HttpServletRequest r, @PathVariable long item) throws IOException {
    var p =
        item == 0
            ? store.resume(uid(r)).profile()
            : obj(store.record(uid(r), "version", item).get("payload"));
    check(!p.isEmpty(), 404, "请先保存简历。");
    if ("docx".equals(param(r, "format")))
      return download(
          "个人简历.docx",
          word(p),
          "application/vnd.openxmlformats-officedocument.wordprocessingml.document");
    return ResponseEntity.ok(p);
  }

  @PostMapping("/api/career/version")
  @ResponseBody
  Object snapshot(HttpServletRequest r) {
    var current = store.resume(uid(r));
    var p = current.profile();
    String label = param(r, "label");
    check(!p.isEmpty() && current.revision() == number(r, "revision", -1), 409, "简历已更新。");
    check(!label.isEmpty() && label.length() <= 100, 400, "请输入版本名。");
    var values = obj(p.get("sections"));
    for (var key : sections.keySet())
      if (r.getParameter(key) != null) {
        var lines = entries(param(r, key));
        if (lines.isEmpty()) values.remove(key);
        else values.put(key, lines);
      }
    check(
        values.values().stream().flatMap(x -> list(x).stream()).mapToInt(o -> str(o).length()).sum()
            <= 30000,
        400,
        "简历过长。");
    Object score =
        param(r, "source").isEmpty()
            ? null
            : algo.call("match", fields("job", store.job(r), "profile", p)).get("score");
    return tx.execute(
        status -> {
          store.lock(uid(r));
          check(store.resume(uid(r)).revision() == current.revision(), 409, "请刷新。");
          return fields("id", store.insert(uid(r), "version", label, p), "score", score);
        });
  }

  private static void part(ZipOutputStream zip, String path, String xml) throws IOException {
    zip.putNextEntry(new ZipEntry(path));
    zip.write(xml.getBytes(StandardCharsets.UTF_8));
    zip.closeEntry();
  }

  private static String paragraph(String text, int size) {
    return "<w:p><w:r><w:rPr><w:rFonts w:eastAsia=\"微软雅黑\"/><w:sz w:val=\""
        + size
        + "\"/>"
        + (size > 21 ? "<w:b/><w:color w:val=\"163D77\"/>" : "")
        + "</w:rPr><w:t xml:space=\"preserve\">"
        + text.replaceAll("[\\x00-\\x08\\x0b-\\x1f]", "")
            .replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
        + "</w:t></w:r></w:p>";
  }

  private byte[] word(Map<String, Object> p) throws IOException {
    var out = new ByteArrayOutputStream();
    try (var z = new ZipOutputStream(out)) {
      part(
          z,
          "[Content_Types].xml",
          "<Types xmlns=\"http://schemas.openxmlformats.org/package/2006/content-types\"><Default"
              + " Extension=\"rels\""
              + " ContentType=\"application/vnd.openxmlformats-package.relationships+xml\"/><Override"
              + " PartName=\"/word/document.xml\""
              + " ContentType=\"application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml\"/></Types>");
      part(
          z,
          "_rels/.rels",
          "<Relationships"
              + " xmlns=\"http://schemas.openxmlformats.org/package/2006/relationships\"><Relationship"
              + " Id=\"rId1\""
              + " Type=\"http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument\""
              + " Target=\"word/document.xml\"/></Relationships>");
      var bio = obj(p.get("personal"));
      var content = obj(p.get("sections"));
      var xml =
          new StringBuilder(
              "<w:document"
                  + " xmlns:w=\"http://schemas.openxmlformats.org/wordprocessingml/2006/main\"><w:body>");
      xml.append(paragraph(str(bio.getOrDefault("name", "个人简历")), 36));
      xml.append(
          paragraph(
              String.join(
                  "    ",
                  personal.keySet().stream()
                      .filter(k -> !k.equals("name") && bio.containsKey(k))
                      .map(k -> str(bio.get(k)))
                      .toList()),
              21));
      for (var k : sections.keySet())
        if (content.containsKey(k)) {
          xml.append(paragraph(str(sections.get(k)), 26));
          for (var line : list(content.get(k)))
            str(line).lines().forEach(v -> xml.append(paragraph(v, 21)));
        }
      part(z, "word/document.xml", xml.append("</w:body></w:document>").toString());
    }
    return out.toByteArray();
  }
}
