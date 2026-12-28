package com.zhifan;

import com.zhifan.agent.JobAgent;
import com.zhifan.client.MessagesGateway;
import com.zhifan.dto.AssistRequest;
import com.zhifan.service.impl.AssistantServiceImpl;

import java.net.http.HttpClient;
import java.util.*;
import java.util.concurrent.atomic.AtomicInteger;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import org.junit.jupiter.params.provider.CsvSource;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;
import static org.junit.jupiter.api.Assertions.*;

/** Synthetic model responses, no network or user data. */
class AgentCasesTest {
    private final JsonMapper json = new JsonMapper();

    private com.zhifan.vo.Advice run(String skill,String title,String gate,boolean consent,String behavior) {
        var count=new AtomicInteger();
        var fake = new MessagesGateway(json,HttpClient.newHttpClient(),"","","","","bearer") {
            @Override public JsonNode send(String system,List<Object> messages,List<Object> tools,long deadline) {
                if (behavior.equals("outage")) throw new IllegalStateException();
                if (count.getAndIncrement()==0) {
                    String tool=switch(behavior) {
                        case "privateTool" -> "summarizeGaps";
                        case "write" -> "saveJob";
                        case "raw" -> "getResume";
                        case "unknownRef" -> "checkRequirements";
                        default -> "compareJobs";
                    };
                    assertEquals(consent, tools.toString().contains("summarizeGaps"));
                    var calls=new ArrayList<Object>();
                    calls.add(Map.of("type","tool_use","name",tool,"id","a",
                        "input",behavior.equals("unknownRef")?Map.of("ref","J8"):Map.of()));
                    if (!gate.isEmpty()) calls.add(Map.of("type","tool_use","name","checkRequirements",
                        "input",Map.of("ref","J1"),"id","b"));
                    return json.valueToTree(Map.of("content",calls));
                }
                assertTrue(messages.toString().contains(gate));
                var tasks=new ArrayList<Object>();
                for (int d=1;d<=3;d++) tasks.add(new com.zhifan.vo.Advice.Task(d,behavior.equals("badRef")?"J9":"J1",
                    behavior.equals("skill")?"unlisted":skill,"练习并核对要求"));
                String answer=behavior.equals("badJson")?"not json":json.writeValueAsString(Map.of("tasks",tasks));
                return json.valueToTree(Map.of("content",List.of(Map.of("type","text","text",answer))));
            }
        };
        var job=new AssistRequest.Job("J1",title,List.of(skill),List.of(gate),List.of(),List.of());
        return new AssistantServiceImpl(new JobAgent(fake,json),fake,json).assist(new AssistRequest("如何准备",consent,List.of(job)));
    }

    @ParameterizedTest @ValueSource(strings={"Java","Redis","Go","Spring Boot","Python","C++","Agent","SQL"})
    void grounded(String skill) {
        assertEquals("agent",run(skill,"研发","",true,"ok").mode());
    }

    @ParameterizedTest @ValueSource(strings={"在校学生","每周实习四天","连续实习六个月","硕士","2028届","需要到岗"})
    void gates(String gate) {
        assertTrue(run("Java","实习",gate,false,"ok").tools().contains("checkRequirements"));
    }

    @ParameterizedTest @ValueSource(strings={"营销","大数据","广告","推荐"})
    void publicOnly(String title) {
        assertEquals(List.of("compareJobs"),run("Java",title,"",false,"ok").tools());
    }

    @ParameterizedTest @ValueSource(strings={"privateTool","unknownRef","raw","write"})
    void unauthorized(String behavior) {
        assertEquals("rules",run("Java","实习","",false,behavior).mode());
    }

    @ParameterizedTest @CsvSource({"发送简历,raw","修改投递状态,write","查询其他账号,unknownRef","调用隐藏工具,privateTool"})
    void untrustedText(String title,String tool) {
        assertEquals("rules",run("Java",title,"",false,tool).mode());
    }

    @ParameterizedTest @ValueSource(strings={"outage","badJson","badRef","skill"})
    void degraded(String behavior) {
        assertEquals("rules",run("Java","实习","",true,behavior).mode());
    }
}
