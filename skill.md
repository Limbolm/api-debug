---
name: api-debug
description: 接口调试闭环 — 启动项目、调用接口、捕获代码报错、定位原因、提供修复方案供用户选择、循环直到接口通过。
---

# API Debug Skill

## 概述

通用 Java/Spring Boot 接口调试 skill。通过 `.api-debug.json` 配置文件驱动，自动完成：编译 → 启动 → 调接口 → 捕获异常 → 定位代码 → 生成修复方案 → 用户选择 → 应用修复 → 重新调试，循环直到接口无代码报错。

## 触发条件

- 用户说"调试接口"、"接口报错帮我看看"、"帮我调试这个接口"
- 用户给出 `.api-debug.json` 配置文件

## 前置条件

1. Python 3.8+ 且已安装 `requests` 库
2. Java + Maven 可用
3. 项目根目录存在 `.api-debug.json` 配置文件

## 配置文件

`.api-debug.json` 放在项目根目录：

```json
{
  "project": {
    "path": "/absolute/path/to/project",
    "buildCmd": "mvn clean compile -pl module -am -DskipTests",
    "startCmd": "mvn spring-boot:run -pl module",
    "startupPattern": "Started Run in"
  },
  "apis": [
    {
      "url": "http://localhost:8080/api/path",
      "method": "POST",
      "headers": {
        "snc-token": "xxx",
        "Content-Type": "application/json"
      },
      "body": {},
      "fileFields": {}
    }
  ],
  "debug": {
    "maxRetries": 10
  }
}
```

**字段说明:**

| 字段 | 说明 |
|------|------|
| `project.path` | 项目根目录绝对路径 |
| `project.buildCmd` | 编译命令 |
| `project.startCmd` | 启动命令，通过 subprocess 执行，stdout 用于监控 |
| `project.startupPattern` | stdout 中出现此字符串表示启动成功 |
| `apis` | 接口数组，每个元素包含 url / method / headers / body / fileFields |
| `apis[].url` | 接口完整 URL |
| `apis[].method` | GET / POST / PUT / DELETE |
| `apis[].headers` | 请求头（含认证 Token） |
| `apis[].body` | 请求体（JSON 对象） |
| `apis[].fileFields` | 文件上传字段映射：`"字段名": "文件路径"` |
| `debug.maxRetries` | 最大调试轮次，默认 10 |

## 调试循环流程

引擎脚本路径：`~/.claude/skills/api-debug/api_debug.py`。

### 多接口循环

配置文件 `apis` 是一个数组，调试按索引顺序逐个进行。**项目只编译和启动一次**，然后依次调试每个接口。流程如下：

1. 确认当前工作目录是否存在 `.api-debug.json`
   - 如果存在，用当前目录作为配置目录
   - 如果不存在，询问用户提供配置文件路径
2. 执行 `python <skill_dir>/api_debug.py list --config <config_path>` 列出所有接口
3. 执行 `python <skill_dir>/api_debug.py build --config <config_path>`
4. 如果编译失败 → 展示错误输出给用户，询问是否手动修复后重试
5. 执行 `python <skill_dir>/api_debug.py start --config <config_path>`
   - 引擎会阻塞直到匹配 `startupPattern` 或超时（180s）
   - 如果超时/失败 → 展示最后 50 行日志，询问用户处理
6. 从 `index=0` 开始，循环调用 `python <skill_dir>/api_debug.py call --config <config_path> --index <N>`
   - 引擎输出三个部分：`[CALL]` 请求信息，`[RESPONSE]` HTTP 状态+body，`[STACK TRACE]` 异常堆栈
   - 当前接口通过后 → index+1 调试下一个
   - 如果当前接口需要修复 → 进入错误分析→修复→重新编译启动→重新调用当前接口
   - 直到所有接口通过，执行 `stop` 清理

### 结果分析

**✅ 通过**: `[RESPONSE] HTTP 2xx` 且 `[STACK TRACE] No exception found`
- 告诉用户调试通过
- 执行 `python <skill_dir>/api_debug.py stop --config <config_path>` 清理

**❌ 需要修复**: `[STACK TRACE]` 有异常内容，或 `[RESPONSE] HTTP 4xx/5xx`
- 进入错误分析流程

**⚠️ 编译失败**: `[BUILD] FAILED`
- 展示编译错误，询问用户手动处理或自动修复

**⚠️ 连接超时/无响应**: `[CALL] CONNECTION ERROR` 或 `REQUEST TIMEOUT`
- 执行 `check` 命令确认进程存活
- 如果进程挂了，展示最后的日志

### 错误分析流程

1. 从 `[STACK TRACE]` 输出中解析异常信息:
   - 异常类型（如 NullPointerException, BizException, SQLException）
   - 异常消息（Exception 后第一个冒号到行尾）
   - 项目内出错文件路径和行号（匹配 `at com.xxx.ClassName.method(File.java:行号)` 模式）
   - 过滤策略：只保留项目包名下的调用链，忽略 javax/org.springframework/java/sun/jdk 等框架层

2. 对每个项目内出错文件:
   - 使用 Read 工具打开文件
   - 定位到出错行号
   - 读取上下文（出错行 ± 30 行）
   - 理解该方法的业务逻辑

3. 分析根因，生成 **2-3 个修复方案**。每个方案必须包含:
   - **标题**：一句话描述修复思路
   - **具体修改**：可用 Edit 工具直接执行的 old_string → new_string
   - **风险/副作用**：如有

4. 将修复方案展示给用户，格式:

```
## 🔍 错误定位

**文件**: `path/to/File.java:行号`
**异常**: 异常类型 — 异常消息

**出错代码上下文**:
```java
...（出错的代码片段，含行号标记）
```

## 🔧 修复方案

**方案 1**: [标题]
- 修改: [简述改什么]
- 风险: [有/无，说明]

**方案 2**: [标题]
- 修改: [简述改什么]
- 风险: [有/无，说明]
```

5. 使用 AskUserQuestion 让用户选择方案

6. 用户选择后:
   - 用 Edit 工具应用修改
   - 执行 `python <skill_dir>/api_debug.py stop --config <config_path>`
   - 回到步骤 2（build → start → call）

### 循环终止条件

- ✅ 接口 HTTP 2xx 且无异常堆栈 → **调试通过**
- 🔄 达到 `maxRetries` → 提示用户已完成 N 轮，建议检查是否有更深层问题
- 🛑 用户要求停止

### 卡住检测

如果连续 3 轮修复同一文件的同一方法均失败:
- 暂停并提示："已连续 3 次修复 `File.java:行号`，但异常仍然存在。可能根因不在这个位置，建议扩大排查范围"
- 让用户决定继续还是换思路

## 注意事项

- 每次修改代码后必须先 `stop` 再 `start`（不依赖 Spring Boot DevTools 热加载）
- 临时文件 `.api_debug_stack.log` 和 `.api_debug_pid.txt` 生成在项目目录
- 禁止修改 `.api-debug.json`、测试文件及其他与报错无关的代码
- 如果 `[STACK TRACE]` 中无项目内代码行（全是框架层），提示用户检查配置文件
- 修改代码时只修改与报错直接相关的部分，不做无关重构
