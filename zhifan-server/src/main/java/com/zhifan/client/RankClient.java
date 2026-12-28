package com.zhifan.client;

import com.zhifan.dto.RecommendationRequest;
import com.zhifan.web.Store;
import java.io.IOException;
import java.net.URI;
import java.net.http.*;
import java.time.Duration;
import java.util.Map;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Component;
import org.springframework.web.server.ResponseStatusException;
import tools.jackson.databind.json.JsonMapper;

/** Only Java has browser sessions, business writes and model gateway credentials. */
@Component
public class RankClient {
  private final JsonMapper json;
  private final HttpClient http;
  private final String token;
  private final URI rank;
  private final Store store;

  public RankClient(
      JsonMapper json,
      HttpClient http,
      @Value("${zhifan.rank}") URI rank,
      @Value("${zhifan.token}") String token,
      Store store) {
    this.json = json;
    this.http = http;
    this.rank = rank;
    this.token = token;
    this.store = store;
  }

  public String compute(RecommendationRequest request) {
    return send("rank", store.rankInput(request));
  }

  @SuppressWarnings("unchecked")
  public Map<String, Object> call(String operation, Object data) {
    return json.readValue(send(operation, data), Map.class);
  }

  private String send(String op, Object data) {
    var req =
        HttpRequest.newBuilder(rank.resolve(op))
            .timeout(Duration.ofSeconds(op.equals("rank") ? 7 : 15))
            .header("Authorization", "Bearer " + token)
            .header("Content-Type", "application/json")
            .POST(HttpRequest.BodyPublishers.ofString(json.writeValueAsString(data)))
            .build();
    try {
      var reply = http.send(req, HttpResponse.BodyHandlers.ofString());
      if (reply.statusCode() == 200) return reply.body();
      if (reply.statusCode() == 400)
        throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "请检查输入或文件格式。");
    } catch (InterruptedException ex) {
      Thread.currentThread().interrupt();
    } catch (IOException ignored) {
    }
    throw new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE, "算法服务暂不可用。");
  }
}
