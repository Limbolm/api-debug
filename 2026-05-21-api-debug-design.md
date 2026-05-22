# API Debug Skill — Design Spec

## 概述

通用 Java/Spring Boot 接口调试 skill，通过配置文件驱动，自动启动项目、调用接口、捕获代码报错、定位错误位置、生成修复方案供用户选择，形成"调试 → 修复 → 调试"闭环，直到接口无代码报错。

项目无关，适用于任意 Maven + Spring Boot 项目。

## 架构

```
┌──────────────────────────────────────────────────┐
│                  Skill（Claude）                   │
│  分析错误 → 生成修复方案 → 展示选项 → 执行用户选择  │
└──────────────────────┬───────────────────────────┘
                       │ 调用子命令
┌──────────────────────▼───────────────────────────┐
│               Python 引擎（api_debug.py）          │
│                                                    │
│  build → start → call → stop                      │
│                                                    │
│  机械化工作：构建/启动/HTTP请求/日志捕获/堆栈提取    │
└──────────────────────────────────────────────────┘
```

**职责划分：**

- Python 引擎：执行编译、启动/停止进程、发送 HTTP 请求、捕获 stdout/stderr、提取堆栈片段
- Skill（Claude）：解析堆栈、读取源码上下文、分析根因、生成修复方案、展示选项、应用修复

## Python 引擎子命令

| 命令 | 功能 |
|------|------|
| `python api_debug.py build` | 执行 buildCmd，返回编译输出 |
| `python api_debug.py start` | 启动项目进程，实时读取 stdout 直到匹配 startupPattern 或超时退出 |
| `python api_debug.py call` | 发送 HTTP 请求（支持 multipart），返回 HTTP 响应 + 进程 stdout/stderr 中最新堆栈 |
| `python api_debug.py stop` | 终止项目子进程 |
| `python api_debug.py check` | 检查项目进程是否存活 |

引擎作为后台进程管理项目生命周期，不依赖日志文件，全部通过 stdout/stderr 捕获异常信息。

## 配置文件 `.api-debug.json`

```json
{
  "project": {
    "path": "/path/to/project",
    "buildCmd": "mvn clean compile -pl snc-aiops -am -DskipTests",
    "startCmd": "mvn spring-boot:run -pl snc-aiops",
    "startupPattern": "Started Run in"
  },
  "api": {
    "url": "http://localhost:10311/snc-aiops/bench/shift/getPage",
    "method": "POST",
    "headers": {
      "snc-token": "your-token-value",
      "Content-Type": "application/json"
    },
    "body": {},
    "fileFields": {
      "fieldName": "./path/to/file.xlsx"
    }
  },
  "debug": {
    "maxRetries": 10
  }
}
```

- `project.path`：项目根目录路径
- `project.buildCmd`：编译命令
- `project.startCmd`：启动命令（通过 subprocess 执行）
- `project.startupPattern`：stdout 中出现此模式即认为启动成功
- `api.url/method/headers/body`：接口定义，body 支持 JSON 和 form-data
- `api.fileFields`：可选，需要上传文件的字段到文件路径映射
- `debug.maxRetries`：最大调试轮次

## 调试循环流程

```
开始
  ↓
① build ──→ 编译失败？ → 展示错误 → 用户手动修复 → 回到 build
  ↓ 成功
② start ──→ 启动超时/失败？ → 展示 stdout 尾部 → 用户判断
  ↓ 启动成功
③ call ──→ 返回 HTTP 响应 + 进程 stdout/stderr 堆栈
  ↓
④ 判断：
  ├─ HTTP 200 + 无异常堆栈 → ✅ 通过，结束
  ├─ HTTP 200/500 + 有堆栈 → 进入分析
  └─ HTTP 超时/无响应 → 检查进程存活
  ↓
⑤ Skill 分析错误：
  - 解析堆栈：异常类型、异常消息、项目内文件路径 + 行号
  - 过滤掉 JDK/框架层调用链
  - 读取源码上下文（出错行 ± 30 行）
  - 生成 2-3 个修复方案
  ↓
⑥ 用户选择修复方案 → Skill 修改代码 → 回到 ①
  ↓
达到 maxRetries → 提示用户
```

## 错误分类

| 错误来源 | 典型场景 | 处理方式 |
|----------|---------|---------|
| 编译错误 | `mvn compile` 返回非零 | 展示 Maven 错误输出，定位问题 |
| 启动失败 | stdout 无 startupPattern 进程退出 | 展示 stdout 最后 50 行 |
| 运行时异常 | stdout 出现 Exception/Caused by 堆栈 | 提取堆栈定位代码 |
| HTTP 4xx/5xx | 响应状态码异常 | 展示响应体 |
| 进程崩溃 | 调用接口时进程已退出 | 提示进程状态，建议重启 |

## 堆栈解析规则（Java）

1. 从 stdout 中匹配多行异常模式，从 `Exception` / `Caused by` 开始
2. 提取 `at com.xxx.ClassName.method(FileName.java:123)` 行
3. 过滤：只保留项目内的调用链（非 JDK、非框架包）
4. 输出：异常类型、异常消息、项目内出错文件列表（去重去框架层）

## 修复方案格式

每个方案包含：
- **标题**（一句话描述修复思路）
- **修改内容**（精确到行号的 diff）
- **风险提示**（如果有）

## 文件结构

```
~/.claude/skills/api-debug/
├── skill.md              # Skill 指令
├── api_debug.py          # Python 核心引擎
├── README.md             # 使用说明
└── 2026-05-21-api-debug-design.md  # 本设计文档

项目根目录/
└── .api-debug.json       # 接口调试配置
```

## 依赖

- Python 3.8+
- requests 库
- Maven + JDK（目标项目所需）
