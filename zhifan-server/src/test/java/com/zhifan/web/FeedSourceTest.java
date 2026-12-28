package com.zhifan.web;

import static com.zhifan.web.FeedSource.*;
import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.Test;
import tools.jackson.databind.json.JsonMapper;

class FeedSourceTest {
  final JsonMapper mapper = new JsonMapper();

  @Test
  void convertsCampusJob() throws Exception {
    try (var source = new FeedSource(Portal.kuaishou, "intern", mapper)) {
      var job =
          source.convert(
              mapper.readTree(
                  """
                  {"positionNatureCode":"intern","name":"Java 实习","description":"<div>研发</div>","positionDemand":"Redis",
                    "workLocationDicts":[{"name":"北京"},{"name":"上海"}],"releaseTime":"2026年5月4日"}
                  """),
              "18");
      assertEquals("campus-18", job.id());
      assertEquals("北京、上海", job.city());
      assertEquals("研发", job.responsibilities());
      assertEquals("2026-05-04", job.published().toString());
      assertNull(source.convert(mapper.readTree("{\"positionNatureCode\":\"fulltime\"}"), "19"));
    }
  }

  @Test
  void separatesDescriptionAndRequirements() throws Exception {
    try (var source = new FeedSource(Portal.bilibili, "social", mapper)) {
      var job =
          source.convert(
              mapper.readTree(
                  """
                  {"positionName":"Java","positionDescription":"工作职责：开发<br>岗位要求：MySQL","workLocation":"北京"}
                  """),
              "x");
      assertEquals("开发", job.responsibilities());
      assertEquals("MySQL", job.requirements());
    }
  }

  @Test
  void partialScansNeverCloseJobs() {
    assertFalse(Feeds.complete(100, 59));
    assertFalse(Feeds.complete(0, 0));
    assertTrue(Feeds.complete(100, 60));
  }

  @Test
  void checksResponseCodesAndDates() throws Exception {
    assertThrows(java.io.IOException.class, () -> ok(mapper.readTree("{}"), "/code", "0"));
    assertEquals(3, ok(mapper.readTree("{\"code\":0,\"data\":3}"), "/code", "0").asInt());
    assertEquals(date("1700000000000"), date("1700000000"));
    assertNull(date("2026-02-30"));
  }
}
