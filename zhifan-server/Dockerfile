FROM public.ecr.aws/docker/library/eclipse-temurin:21-jre-alpine
WORKDIR /srv
COPY target/zhifan-server-1.0.0.jar app.jar
RUN mkdir -p /srv/resumes && chown 10001:10001 /srv/resumes
USER 10001:10001
ENTRYPOINT ["java","-XX:MaxRAMPercentage=70","-jar","app.jar"]
