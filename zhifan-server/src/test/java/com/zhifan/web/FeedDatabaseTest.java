package com.zhifan.web;

import static org.junit.jupiter.api.Assertions.*;

import com.zhifan.client.RankClient;
import java.net.*;
import java.net.http.HttpClient;
import java.util.*;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.datasource.*;
import org.springframework.transaction.support.TransactionTemplate;
import tools.jackson.databind.json.JsonMapper;

class FeedDatabaseTest {
  @Test
  @EnabledIfEnvironmentVariable(named = "ZHIFAN_TEST_FEED_PORT", matches = "[0-9]+")
  void upsertTwiceInRollbackTransaction() throws Exception {
    var env = System.getenv();
    assertEquals("zhifan_demo", env.get("MYSQL_DATABASE"));
    var ds =
        new DriverManagerDataSource(
            "jdbc:mysql://127.0.0.1:" + env.get("ZHIFAN_TEST_FEED_PORT") + "/zhifan_demo",
            env.get("MYSQL_USER"),
            env.get("MYSQL_PASSWORD"));
    var tx = new TransactionTemplate(new DataSourceTransactionManager(ds));
    var db = new JdbcTemplate(ds);
    var store = new Store(db, new JsonMapper());
    var uri = URI.create(env.get("RANK_URL"));
    assertEquals("127.0.0.1", uri.getHost());
    var f =
        new Feeds(
            store,
            tx,
            new RankClient(
                store.json, HttpClient.newHttpClient(), uri, env.get("ZHIFAN_TOKEN"), store));
    String key = Web.id();
    var job =
        new FeedSource.Posting(
            "demo",
            key,
            "模拟公司",
            "Java 后端实习",
            "北京",
            null,
            null,
            "https://example.org/",
            "服务开发",
            "Java Redis",
            "intern",
            "技术",
            "");
    tx.executeWithoutResult(
        status -> {
          status.setRollbackOnly();
          assertEquals(1, f.save("intern", List.of(job)));
          assertEquals(1, f.save("intern", List.of(job)));
          assertTrue(store.job("demo", key).get("skill_tags").toString().contains("Redis"));
        });
    assertEquals(
        0,
        db.queryForObject(
            "select count(*) from recruitment_jobs where source='demo' and source_job_id=?",
            Integer.class,
            key));
  }
}
