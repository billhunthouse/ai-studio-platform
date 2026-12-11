package com.aitp.demo;

public class DemoServiceImpl implements DemoService {
    @Override
    public String echo(String message) {
        return "echo: " + message;
    }

    @Override
    public String hello(String name, int age) {
        return "hello " + name + ", age=" + age;
    }
}
