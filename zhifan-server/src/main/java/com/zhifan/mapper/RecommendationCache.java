package com.zhifan.mapper;

import java.time.Duration;
import java.util.concurrent.ThreadLocalRandom;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.stereotype.Repository;

@Repository
public class RecommendationCache {
    private final StringRedisTemplate redis;
    private final String prefix;

    public RecommendationCache(StringRedisTemplate redis, @Value("${zhifan.namespace}") String database) {
        this.redis = redis;
        this.prefix = "zhifan:rec:v2:" + database + ":";
    }

    public String get(long user) { return redis.opsForValue().get(prefix + user); }

    public void put(long user, String raw) {
        long ttl = ThreadLocalRandom.current().nextInt(180,211);
        redis.opsForValue().set(prefix + user, raw, Duration.ofSeconds(ttl));
    }

    public void clear(long user) { redis.delete(prefix + user); }
    public void connect() { redis.hasKey(prefix + "health"); }
}
