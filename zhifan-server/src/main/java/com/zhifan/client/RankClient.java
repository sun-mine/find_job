package com.zhifan.client;

import com.zhifan.dto.RecommendationRequest;
import java.net.URI;
import java.net.http.*;
import java.time.Duration;
import java.io.IOException;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;
import tools.jackson.databind.json.JsonMapper;

@Component
public class RankClient {
    private final JsonMapper json;
    private final HttpClient http;
    private final String token;
    private final URI rank;

    public RankClient(JsonMapper json, HttpClient http, @Value("${zhifan.rank}") URI rank,
                      @Value("${zhifan.token}") String token) {
        this.json = json;
        this.http = http;
        this.rank = rank;
        this.token = token;
    }

    public String compute(RecommendationRequest request) throws IOException, InterruptedException {
        var req = HttpRequest.newBuilder(rank).timeout(Duration.ofSeconds(7))
            .header("Authorization","Bearer " + token).header("Content-Type","application/json")
            .POST(HttpRequest.BodyPublishers.ofString(json.writeValueAsString(request))).build();
        var reply = http.send(req, HttpResponse.BodyHandlers.ofString());
        if (reply.statusCode() != 200) throw new IOException("Ranking service returned " + reply.statusCode());
        return reply.body();
    }
}
