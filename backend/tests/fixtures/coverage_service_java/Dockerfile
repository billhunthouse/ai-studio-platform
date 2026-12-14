FROM eclipse-temurin:21-jdk AS build
WORKDIR /app
COPY src /app/src
RUN mkdir -p /app/classes && javac -g -d /app/classes /app/src/CoverageFixture.java

FROM eclipse-temurin:21-jdk
WORKDIR /app
COPY --from=build /app/classes /app/classes
CMD ["java", "-cp", "/app/classes", "CoverageFixture"]
