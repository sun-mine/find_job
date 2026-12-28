package com.zhifan.service.impl;

import com.zhifan.dto.PreferenceRequest;
import com.zhifan.mapper.PreferenceMapper;
import com.zhifan.service.PreferenceService;
import com.zhifan.exception.BusinessException;
import java.util.*;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import tools.jackson.databind.json.JsonMapper;

@Service
public class PreferenceServiceImpl implements PreferenceService {
    private final PreferenceMapper mapper;
    private final JsonMapper json;

    public PreferenceServiceImpl(PreferenceMapper mapper, JsonMapper json) {
        this.mapper = mapper;
        this.json = json;
    }

    public static Map<String,Object> normalize(PreferenceRequest input) {
        var result = new LinkedHashMap<String,Object>();
        for (String key : List.of("keywords", "cities", "companies", "types", "skills")) {
            List<String> items = input.fields().getOrDefault(key, List.of());
            if (key.equals("keywords") || key.equals("cities")) {
                items = items.stream().flatMap(s -> Arrays.stream(s.split("[,，、\\n]")))
                    .map(String::strip).filter(s -> !s.isEmpty()).toList();
            }
            if (items.size()>30 || items.stream().anyMatch(s -> s.codePointCount(0,s.length()) > 80)
                    || key.equals("types") && !Set.of("intern","campus","social").containsAll(items)
                    || key.equals("skills") && !input.skills().containsAll(items)) {
                throw new BusinessException(BusinessException.Code.BAD_REQUEST);
            }
            result.put(key, new LinkedHashSet<>(items));
        }
        result.put("threshold",input.threshold());
        result.put("subscribe",input.subscribe());
        return result;
    }

    @Override
    @Transactional
    public void save(PreferenceRequest input) {
        mapper.save(input.user(), json.writeValueAsString(normalize(input)));
    }
}
