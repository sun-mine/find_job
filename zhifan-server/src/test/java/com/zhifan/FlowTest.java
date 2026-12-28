package com.zhifan;

import com.zhifan.agent.JobAgent;
import com.zhifan.client.MessagesGateway;
import com.zhifan.dto.AssistRequest;
import com.zhifan.service.impl.AssistantServiceImpl;

import static org.junit.jupiter.api.Assertions.*;
import java.net.*;
import java.net.http.HttpClient;
import java.util.*;
import java.util.concurrent.CopyOnWriteArrayList;
import com.sun.net.httpserver.HttpServer;
import org.junit.jupiter.api.Test;
import com.zhifan.dto.PreferenceRequest;
import com.zhifan.exception.BusinessException;
import com.zhifan.service.impl.PreferenceServiceImpl;
import tools.jackson.databind.json.JsonMapper;

class FlowTest {
    final AssistRequest.Job job = new AssistRequest.Job("J1","研发",List.of("Java"),List.of("在校学生"),
        List.of("Java"),List.of("Redis"));
    final JsonMapper json = new JsonMapper();

    @Test void normalizesAndRejectsTypes() {
        var input=new PreferenceRequest(1,Map.of("cities",List.of("北京， 上海、北京")),Set.of(),20,true);
        assertEquals(Set.of("北京","上海"),PreferenceServiceImpl.normalize(input).get("cities"));
        assertThrows(BusinessException.class,()->PreferenceServiceImpl.normalize(
            new PreferenceRequest(1,Map.of("types",List.of("bogus")),Set.of(),0,false)));
    }

    @Test void rejectsInventedSkillsAndRefs() {
        var jobs=Map.of("J1",job);
        assertThrows(IllegalArgumentException.class,()->JobAgent.validate(new com.zhifan.vo.Advice.Task[]{
            new com.zhifan.vo.Advice.Task(1,"J1","Rust","练习")},jobs));
        assertThrows(IllegalArgumentException.class,()->JobAgent.validate(new com.zhifan.vo.Advice.Task[]{
            new com.zhifan.vo.Advice.Task(1,"J9","Java","练习")},jobs));
    }

    @Test void toolRoundTripAndScope() throws Exception {
        var calls=new CopyOnWriteArrayList<String>();
        var server=HttpServer.create(new InetSocketAddress("127.0.0.1",0),0);
        server.createContext("/v1/messages",exchange->{
            var body=json.readTree(exchange.getRequestBody().readAllBytes());
            calls.add(body.toString());
            Object content;
            if (body.path("messages").size()==1) {
                var blocks=new ArrayList<Object>();
                for (var name : List.of("compareJobs","checkRequirements","summarizeGaps")) {
                    blocks.add(Map.of("type","tool_use","id","id_"+name,"name",name,
                        "input",name.equals("checkRequirements") ? Map.of("ref","J1") : Map.of()));
                }
                content=blocks;
            } else {
                var tasks=List.of(new com.zhifan.vo.Advice.Task(1,"J1","Java","编码"),
                    new com.zhifan.vo.Advice.Task(2,"J1","Java","测试"),new com.zhifan.vo.Advice.Task(3,"J1","Java","复盘"));
                content=List.of(Map.of("type","text","text",json.writeValueAsString(Map.of("tasks",tasks))));
            }
            byte[] data=json.writeValueAsBytes(Map.of("content",content));
            exchange.sendResponseHeaders(200,data.length);
            exchange.getResponseBody().write(data);
            exchange.close();
        });
        server.start();
        try {
            var gateway=new MessagesGateway(json,HttpClient.newHttpClient(),
                "http://127.0.0.1:"+server.getAddress().getPort(),"test","mock","","bearer");
            var agent=new AssistantServiceImpl(new JobAgent(gateway,json),gateway,json);
            var result=agent.assist(new AssistRequest("面试",true,List.of(job)));
            assertEquals("agent",result.mode());
            assertEquals(3,result.tasks().size());
            assertEquals(2,calls.size());
            assertFalse(calls.getFirst().contains("Redis"));
            assertTrue(calls.get(1).contains("id_summarizeGaps"));
            assertTrue(calls.get(1).contains("Redis"));
            assertTrue(calls.get(1).contains("在校学生"));
            assertEquals("rules",agent.assist(new AssistRequest("面试",false,List.of(job))).mode());
            assertFalse(calls.getLast().contains("summarizeGaps"));
            assertEquals(3,calls.size());
        } finally {
            server.stop(0);
        }
    }
}
