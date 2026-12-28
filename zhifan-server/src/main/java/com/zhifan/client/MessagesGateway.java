package com.zhifan.client;

import java.net.URI;
import java.net.http.*;
import java.time.Duration;
import java.util.*;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/** Preserve the project's Messages + Bearer contract, including provider-specific options. */
@Component
public class MessagesGateway {
    private final JsonMapper json;
    private final HttpClient http;
    private final String url, key, model;
    private final boolean enabled;

    public MessagesGateway(JsonMapper json, HttpClient http, @Value("${zhifan.ai.url}") String base,
                    @Value("${zhifan.ai.key}") String key, @Value("${zhifan.ai.model}") String model,
                    @Value("${zhifan.ai.allow}") String allowed, @Value("${zhifan.ai.auth}") String auth) {
        this.json = json;
        this.http = http;
        this.key = key;
        this.model = model;
        base = base.replaceAll("/+$","");
        this.url = base + (base.endsWith("/v1/messages") ? "" : base.endsWith("/v1") ? "/messages" : "/v1/messages");
        this.enabled = !base.isBlank() && !key.isBlank() && !model.isBlank() && auth.equals("bearer")
            && (allowed.isBlank() || Arrays.stream(allowed.split(",")).map(String::strip).anyMatch(model::equals));
    }

    public JsonNode send(String system, List<Object> messages, List<Object> tools, long deadline) throws Exception {
        if (!enabled) throw new IllegalStateException("No model");
        var uri = URI.create(url);
        if (!("https".equals(uri.getScheme()) || "127.0.0.1".equals(uri.getHost()))
            || uri.getRawUserInfo()!=null || uri.getRawQuery()!=null || uri.getRawFragment()!=null)
            throw new IllegalArgumentException("Model URL");
        var body = new HashMap<String,Object>();
        body.put("model",model);
        body.put("system",system);
        body.put("messages",messages);
        body.put("max_tokens",1200);
        body.put("thinking",Map.of("type","disabled"));
        if (!tools.isEmpty()) body.put("tools",tools);
        var req = HttpRequest.newBuilder(uri)
            .timeout(Duration.ofNanos(deadline - System.nanoTime()))
            .header("Authorization","Bearer "+key).header("anthropic-version","2023-06-01")
            .header("Content-Type","application/json")
            .POST(HttpRequest.BodyPublishers.ofString(json.writeValueAsString(body))).build();
        var response = http.send(req, HttpResponse.BodyHandlers.ofByteArray());
        if (response.statusCode()!=200 || response.body().length>262144)
            throw new IllegalStateException("Model rejected request");
        var reply = json.readTree(response.body());
        if (!reply.path("content").isArray() || "max_tokens".equals(reply.path("stop_reason").asString("")))
            throw new IllegalArgumentException("Incomplete reply");
        return reply;
    }

    public JsonNode output(JsonNode reply) {
        for (var block : reply.path("content")) {
            if ("text".equals(block.path("type").asString(""))) {
                var value = block.path("text").asString().strip();
                return json.readTree(value.replaceFirst("^```(json)?","").replaceFirst("```$",""));
            }
        }
        throw new IllegalArgumentException("Missing output");
    }
}
