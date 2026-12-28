package com.zhifan.service.impl;

import com.zhifan.client.RankClient;
import com.zhifan.dto.RecommendationRequest;
import com.zhifan.exception.BusinessException;
import com.zhifan.mapper.RecommendationCache;
import com.zhifan.service.RecommendationService;
import java.util.concurrent.*;
import org.springframework.stereotype.Service;
import tools.jackson.databind.json.JsonMapper;
import tools.jackson.databind.node.ObjectNode;
import io.micrometer.core.instrument.MeterRegistry;
import org.springframework.boot.context.event.ApplicationReadyEvent;
import org.springframework.context.event.EventListener;

@Service
public class RecommendationServiceImpl implements RecommendationService {
    private final ConcurrentMap<RecommendationRequest,CompletableFuture<String>> running = new ConcurrentHashMap<>();
    private final Semaphore warmups = new Semaphore(2);
    private final RecommendationCache cache;
    private final JsonMapper json;
    private final RankClient client;
    private final MeterRegistry metrics;

    public RecommendationServiceImpl(RecommendationCache cache, JsonMapper json, RankClient client, MeterRegistry metrics) {
        this.cache = cache;
        this.json = json;
        this.client = client;
        this.metrics = metrics;
    }

    @EventListener(ApplicationReadyEvent.class)
    void connectCache() {
        // Initialize Lettuce outside the first user's request. Cache failure is non-fatal.
        try {
            cache.connect();
        } catch (RuntimeException ignored) {
            metrics.counter("zhifan.cache.connect.failures").increment();
        }
    }

    @Override
    public boolean warm(RecommendationRequest request) {
        if (!warmups.tryAcquire()) return false;
        Thread.startVirtualThread(() -> {
            try {
                recommend(request);
            } catch (InterruptedException ex) {
                Thread.currentThread().interrupt();
            } catch (RuntimeException unavailable) {
                metrics.counter("zhifan.warm.failures").increment();
            } finally {
                warmups.release();
            }
        });
        return true;
    }

    @Override
    public void clear(long user) { cache.clear(user); }

    private ObjectNode verified(String raw, RecommendationRequest request) {
        if (raw == null) return null;
        var data = json.readTree(raw);
        if (data instanceof ObjectNode node && data.path("user").asLong() == request.user()
                && request.version().equals(data.path("version").asString())
                && data.path("batch").path("rows").isArray()) return node;
        return null;
    }

    private ObjectNode respond(ObjectNode data, String mode) {
        metrics.counter("zhifan.recommend", "cache", mode).increment();
        return data.put("cache", mode);
    }

    @Override
    public ObjectNode recommend(RecommendationRequest request) throws InterruptedException {
        // Keep one versioned envelope per account, so erasure never requires scanning Redis.
        boolean available = true;
        try {
            var cached = verified(cache.get(request.user()), request);
            if (cached != null) return respond(cached,"hit");
        } catch (RuntimeException unavailable) {
            available = false;
        }
        var mine = new CompletableFuture<String>();
        var other = running.putIfAbsent(request, mine);
        try {
            if (other != null) return respond(verified(other.get(7,TimeUnit.SECONDS),request),"joined");
            String raw = client.compute(request);
            var data = verified(raw, request);
            if (data == null) throw new IllegalStateException("Stale batch");
            if (available && data.path("cacheable").asBoolean()) {
                try {
                    cache.put(request.user(),raw);
                } catch (RuntimeException unavailable) {
                    available = false;
                }
            }
            mine.complete(raw);
            return respond(data,available ? "miss" : "bypass");
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            throw e;
        } catch (Exception e) {
            throw new BusinessException(BusinessException.Code.UNAVAILABLE);
        } finally {
            if (other == null) {
                running.remove(request, mine);
                mine.cancel(false);
            }
        }
    }
}
