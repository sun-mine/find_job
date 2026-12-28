package com.zhifan.agent.tools;

import java.util.*;
import com.zhifan.dto.AssistRequest.Job;
import org.springframework.ai.chat.model.ToolContext;
import org.springframework.ai.tool.annotation.Tool;
import org.springframework.ai.tool.annotation.ToolParam;

public final class JobTools {
    private JobTools() {}

    @SuppressWarnings("unchecked")
    static Map<String,Job> jobs(ToolContext ctx) {
        return (Map<String,Job>)ctx.getContext().get("jobs");
    }

    public static class PublicTools {
        @Tool(description="列出所选岗位的编号、名称与技能，比较要求前调用")
        public List<?> compareJobs(ToolContext ctx) {
            return jobs(ctx).values().stream().map(j ->
                Map.of("ref",j.ref(),"title",j.title(),"skills",j.skills())).toList();
        }

        @Tool(description="核对指定编号的实习、学历等门槛。缺失时请核对原文")
        public List<String> checkRequirements(@ToolParam(description="岗位编号，如 J1") String ref, ToolContext ctx) {
            if (!jobs(ctx).containsKey(ref)) throw new IllegalArgumentException("Unknown job");
            return jobs(ctx).get(ref).gates();
        }
    }

    public static class MatchTools {
        @Tool(description="获取已授权的个人技能证据及每项待补技能对应的岗位编号")
        public Map<String,Object> summarizeGaps(ToolContext ctx) {
            var missing = new TreeMap<String,Set<String>>();
            var known = new TreeMap<String,List<String>>();
            for (var job : jobs(ctx).values()) {
                known.put(job.ref(),job.strengths());
                for (var skill : job.missing()) missing.computeIfAbsent(skill, x->new TreeSet<>()).add(job.ref());
            }
            return Map.of("missing",missing,"known",known);
        }
    }
}
