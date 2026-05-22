# API Debug Skill — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 创建通用 Java/Spring Boot 接口调试 skill，通过配置文件驱动：编译→启动→调接口→捕获异常→定位代码→修复方案→用户选择→循环到通过。

**Architecture:** Python 引擎（api_debug.py）提供 build/start/stop/call/check 子命令处理所有机械化工作；Skill（skill.md）定义 Claude 执行的错误分析和修复方案流程；`.api-debug.json` 在每个项目根目录配置。

**Tech Stack:** Python 3.8+ (subprocess, requests, re, argparse), Skill Markdown, Java/Maven (目标项目)

---

### Task 1: Python 引擎 — 配置加载 + CLI 骨架

**Files:**
- Create: `~/.claude/skills/api-debug/api_debug.py`

- [ ] **Step 1: 创建 CLI 骨架和配置加载**

```python
#!/usr/bin/env python3
"""
API Debug Engine — 编译、启动、调接口、捕获异常堆栈。
用法: python api_debug.py <command>
"""

import argparse
import json
import os
import sys
import signal
import subprocess
import time
import re
import requests

ENGINE_VERSION = "1.0.0"
PROCESS_PID_FILE = ".api_debug_pid.txt"
CONFIG_FILE = ".api-debug.json"


def load_config():
    """从当前工作目录加载 .api-debug.json"""
    if not os.path.exists(CONFIG_FILE):
        print(f"[ERROR] {CONFIG_FILE} not found in current directory")
        sys.exit(1)
    with open(CONFIG_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def main():
    parser = argparse.ArgumentParser(description="API Debug Engine")
    parser.add_argument("command", choices=["build", "start", "stop", "call", "check"])
    parser.add_argument("--config", default=CONFIG_FILE, help="Config file path")
    args = parser.parse_args()

    # 切换到配置文件所在目录
    config_dir = os.path.dirname(os.path.abspath(args.config))
    os.chdir(config_dir)

    config = load_config()

    if args.command == "build":
        cmd_build(config)
    elif args.command == "start":
        cmd_start(config)
    elif args.command == "stop":
        cmd_stop(config)
    elif args.command == "call":
        cmd_call(config)
    elif args.command == "check":
        cmd_check(config)


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: 验证能加载配置文件**

```bash
cd /path/to/project
python ~/.claude/skills/api-debug/api_debug.py build
```

预期: 报错 "cmd_build not defined"（骨架已通，函数待后续任务实现）

---

### Task 2: Python 引擎 — build 命令

**Files:**
- Modify: `~/.claude/skills/api-debug/api_debug.py`

- [ ] **Step 1: 实现 cmd_build**

```python
def cmd_build(config):
    """执行项目编译"""
    project_path = config["project"]["path"]
    build_cmd = config["project"]["buildCmd"]

    print(f"[BUILD] cd {project_path} && {build_cmd}")

    process = subprocess.run(
        build_cmd,
        shell=True,
        cwd=project_path,
        capture_output=True,
        text=True,
        timeout=300
    )

    output = process.stdout + "\n" + process.stderr

    if process.returncode != 0:
        print(f"[BUILD] FAILED (exit code {process.returncode})")
        for line in output.split("\n"):
            if re.search(r"\[ERROR\]|error:|cannot find symbol|package.*does not exist", line, re.IGNORECASE):
                print(f"  {line.strip()}")
        sys.exit(1)

    print("[BUILD] SUCCESS")
```

---

### Task 3: Python 引擎 — start/stop/check 命令

**Files:**
- Modify: `~/.claude/skills/api-debug/api_debug.py`

- [ ] **Step 1: 实现 cmd_start — 后台启动项目并监控 stdout**

```python
def write_stack_line(line):
    """持续写入堆栈日志（start 命令每读一行调用一次）"""
    stack_log = ".api_debug_stack.log"
    try:
        with open(stack_log, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass
    # 限制文件大小，保留最后 100KB
    try:
        if os.path.getsize(stack_log) > 100 * 1024:
            with open(stack_log, "rb") as f:
                f.seek(-50 * 1024, os.SEEK_END)
                tail = f.read().decode("utf-8", errors="replace")
            with open(stack_log, "w", encoding="utf-8") as f:
                f.write(tail)
    except Exception:
        pass


def cmd_start(config):
    """启动项目进程，监控 stdout 直到出现 startupPattern 或超时"""
    project_path = config["project"]["path"]
    start_cmd = config["project"]["startCmd"]
    startup_pattern = config["project"]["startupPattern"]
    timeout_sec = 180

    # 如果已有进程在跑，先停掉
    if os.path.exists(PROCESS_PID_FILE):
        cmd_stop(config)

    # 清空旧堆栈日志
    with open(".api_debug_stack.log", "w") as f:
        pass

    print(f"[START] cd {project_path} && {start_cmd}")

    process = subprocess.Popen(
        start_cmd,
        shell=True,
        cwd=project_path,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
        preexec_fn=os.setsid if os.name != "nt" else None
    )

    # 保存 PID
    with open(PROCESS_PID_FILE, "w") as f:
        f.write(str(process.pid))

    # 监控 stdout，等待 startupPattern
    start_time = time.time()
    accumulated = []

    try:
        for line in iter(process.stdout.readline, ""):
            line = line.rstrip()
            accumulated.append(line)
            write_stack_line(line)

            # 滚动输出最近 200 行
            if len(accumulated) > 200:
                accumulated.pop(0)

            # 打印启动日志中的关键行
            if any(kw in line for kw in ["INFO", "ERROR", "WARN", "Started", "Exception", "Caused by"]):
                print(f"  {line[:200]}")

            if startup_pattern in line:
                elapsed = time.time() - start_time
                print(f"[START] Application ready (took {elapsed:.1f}s)")
                return

            if time.time() - start_time > timeout_sec:
                print(f"[START] TIMEOUT ({timeout_sec}s). Last 50 lines:")
                for l in accumulated[-50:]:
                    print(f"  {l}")
                cmd_stop(config)
                sys.exit(1)

    except KeyboardInterrupt:
        pass

    # 检查进程是否异常退出
    if process.poll() is not None:
        print(f"[START] Process exited unexpectedly (code {process.returncode})")
        print("Last 50 lines:")
        for l in accumulated[-50:]:
            print(f"  {l}")
        sys.exit(1)
```

- [ ] **Step 2: 实现 cmd_stop — 终止项目进程**

```python
def cmd_stop(config=None):
    """终止项目子进程"""
    if not os.path.exists(PROCESS_PID_FILE):
        print("[STOP] No running process")
        return

    with open(PROCESS_PID_FILE, "r") as f:
        pid = int(f.read().strip())

    print(f"[STOP] Killing process {pid}")

    try:
        if os.name == "nt":
            os.kill(pid, signal.SIGTERM)
        else:
            os.killpg(os.getpgid(pid), signal.SIGTERM)
    except (ProcessLookupError, OSError):
        pass

    os.remove(PROCESS_PID_FILE)
    print("[STOP] Done")
```

- [ ] **Step 3: 实现 cmd_check — 检查进程是否存活**

```python
def cmd_check(config=None):
    """检查项目进程是否存活"""
    if not os.path.exists(PROCESS_PID_FILE):
        print("[CHECK] No PID file — process not running")
        sys.exit(1)

    with open(PROCESS_PID_FILE, "r") as f:
        pid = int(f.read().strip())

    try:
        os.kill(pid, 0)
        print(f"[CHECK] Process {pid} is alive")
    except (ProcessLookupError, OSError):
        print(f"[CHECK] Process {pid} is dead")
        os.remove(PROCESS_PID_FILE)
        sys.exit(1)
```

---

### Task 4: Python 引擎 — call 命令 + 堆栈提取

**Files:**
- Modify: `~/.claude/skills/api-debug/api_debug.py`

- [ ] **Step 1: 实现 extract_stack_trace + cmd_call**

```python
def extract_stack_trace():
    """从临时日志文件提取最新 Java 异常堆栈"""
    stack_log = ".api_debug_stack.log"
    if not os.path.exists(stack_log):
        return ""

    with open(stack_log, "r", encoding="utf-8", errors="replace") as f:
        content = f.read()

    if not content:
        return ""

    # 匹配 Java 异常堆栈（Exception/Caused by + at 行）
    patterns = [
        r"((?:Exception|Error|Throwable)[^\n]*?(?:\n\s+at\s+[^\n]+)+)",
        r"(Caused by:[^\n]*?(?:\n\s+at\s+[^\n]+)+)",
        r"((?:Exception|Error)[^\n]*(?:\n\s+at\s+[^\n]+)*(?:\n\s+\.\.\.\s+\d+\s+more)?)",
    ]

    all_matches = []
    for pattern in patterns:
        matches = re.findall(pattern, content, re.MULTILINE)
        all_matches.extend(matches)

    if not all_matches:
        return ""

    return all_matches[-1].strip()


def cmd_call(config):
    """调用接口，返回 HTTP 响应 + 进程日志中的最新异常堆栈"""
    api = config["api"]
    url = api["url"]
    method = api.get("method", "POST").upper()
    headers = api.get("headers", {})
    body = api.get("body", {})
    file_fields = api.get("fileFields", {})

    # 检查进程是否存活
    if not os.path.exists(PROCESS_PID_FILE):
        print("[CALL] ERROR: Project process not running. Run 'start' first.")
        sys.exit(1)

    print(f"[CALL] {method} {url}")

    # 构建请求
    kwargs = {"headers": headers}
    opened_files = []

    if file_fields:
        files = {}
        data = {}
        for field_name, file_path in file_fields.items():
            abs_path = os.path.abspath(file_path)
            if not os.path.exists(abs_path):
                print(f"[CALL] ERROR: File not found: {abs_path}")
                sys.exit(1)
            f = open(abs_path, "rb")
            opened_files.append(f)
            files[field_name] = f
        for k, v in body.items():
            data[k] = str(v)
        kwargs["files"] = files
        kwargs["data"] = data
    elif body:
        content_type = headers.get("Content-Type", "")
        if "application/x-www-form-urlencoded" in content_type:
            kwargs["data"] = body
        else:
            kwargs["json"] = body

    try:
        resp = requests.request(method, url, timeout=60, **kwargs)
    except requests.exceptions.Timeout:
        print("[CALL] REQUEST TIMEOUT (60s)")
        sys.exit(1)
    except requests.exceptions.ConnectionError as e:
        print(f"[CALL] CONNECTION ERROR: {e}")
        sys.exit(1)
    finally:
        for f in opened_files:
            f.close()

    # 输出 HTTP 响应
    print(f"\n[RESPONSE] HTTP {resp.status_code}")
    try:
        resp_body = resp.text
        if len(resp_body) > 5000:
            resp_body = resp_body[:5000] + "\n... (truncated)"
        print(f"[RESPONSE BODY]\n{resp_body}")
    except Exception:
        print("[RESPONSE BODY] <binary/encoding error>")

    # 读取进程最近的异常堆栈
    print("\n[STACK TRACE] Checking for exceptions...")
    time.sleep(0.5)  # 等待日志落盘
    stack = extract_stack_trace()
    if stack:
        print(stack)
    else:
        print("[STACK TRACE] No exception found in process output")
```

---

### Task 5: Skill 定义（skill.md）

**Files:**
- Create: `~/.claude/skills/api-debug/skill.md`

- [ ] **Step 1: 编写完整的 Skill 工作流指令**

```markdown
---
name: api-debug
description: 接口调试闭环 — 启动项目、调用接口、捕获代码报错、定位原因、提供修复方案供用户选择、循环直到接口通过。
---

# API Debug Skill

## 概述

通用 Java/Spring Boot 接口调试 skill。通过 `.api-debug.json` 配置文件驱动，自动完成：编译 → 启动 → 调接口 → 捕获异常 → 定位代码 → 生成修复方案 → 用户选择 → 应用修复 → 重新调试，循环直到接口无代码报错。

## 触发条件

- 用户说"调试接口"、"接口报错帮我看看"、"帮我调试这个接口"
- 用户给出 `.api-debug.json` 配置文件路径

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
  "api": {
    "url": "http://localhost:8080/api/path",
    "method": "POST",
    "headers": {
      "snc-token": "xxx",
      "Content-Type": "application/json"
    },
    "body": {},
    "fileFields": {}
  },
  "debug": {
    "maxRetries": 10
  }
}
```

**字段说明:**

| 字段 | 说明 |
|------|------|
| `project.path` | 项目根目录绝对路径 |
| `project.buildCmd` | 编译命令（shell） |
| `project.startCmd` | 启动命令，通过 subprocess 执行，stdout 用于监控 |
| `project.startupPattern` | stdout 中出现此字符串表示启动成功 |
| `api.url` | 接口完整 URL |
| `api.method` | GET / POST / PUT / DELETE |
| `api.headers` | 请求头（含认证 Token） |
| `api.body` | 请求体（JSON 对象） |
| `api.fileFields` | 文件上传字段映射：`"字段名": "相对路径"` |
| `debug.maxRetries` | 最大调试轮次，默认 10 |

## 调试循环流程

引擎脚本路径: 从 skill 目录推断，即 `~/.claude/skills/api-debug/api_debug.py`。启动调试时：

1. 先确认当前工作目录是否存在 `.api-debug.json`，如果不在，询问用户配置文件路径
2. 执行 `python <skill_dir>/api_debug.py build`
3. 如果编译失败 → 展示错误输出给用户，询问是否手动修复后重试
4. 执行 `python <skill_dir>/api_debug.py start`
   - 引擎会阻塞直到匹配 `startupPattern` 或超时（180s）
   - 如果超时/失败 → 展示最后 50 行日志，询问用户处理
5. 执行 `python <skill_dir>/api_debug.py call`
   - 引擎输出三个部分：`[CALL]` 请求信息，`[RESPONSE]` HTTP 状态+body，`[STACK TRACE]` 异常堆栈

### 结果分析

根据 `call` 命令的输出判断结果:

**✅ 通过条件**: `[RESPONSE] HTTP 2xx` 且 `[STACK TRACE] No exception found`
- 告诉用户调试通过
- 询问是否需要 `stop` 清理

**❌ 需要修复**: `[STACK TRACE]` 有异常内容，或 `[RESPONSE] HTTP 4xx/5xx`
- 进入错误分析流程

**⚠️ 编译失败**: `[BUILD] FAILED`
- 展示编译错误，询问用户手动处理或自动修复

**⚠️ 连接超时**: `[CALL] CONNECTION ERROR` 或 `REQUEST TIMEOUT`
- 执行 `check` 检查进程是否存活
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
   - 读取上下文（出错行 ± 30 行，出错行在前后的中间位置）
   - 理解该方法的业务逻辑

3. 分析根因，生成 **2-3 个修复方案**。每个方案必须包含:
   - **标题**：一句话描述修复思路
   - **具体修改**：可用 Edit 工具直接执行的 old_string → new_string
   - **风险/副作用**：如有

4. 将修复方案展示给用户，格式:

```
##  错误定位

**文件**: `path/to/File.java:行号`
**异常**: 异常类型 — 异常消息

**出错代码上下文**:
```java
...（出错的代码片段，含行号标记）
```

##  修复方案

**方案 1**: [标题]
- 修改: [简述改什么]
- 风险: [有/无，说明]

**方案 2**: [标题]
- 修改: [简述改什么]
- 风险: [有/无，说明]
```

5. 使用 AskUserQuestion 让用户选择方案（选项标签用方案标题，description 用风险说明）

6. 用户选择后:
   - 用 Edit 工具应用修改
   - 执行 `python <skill_dir>/api_debug.py stop`
   - 回到步骤 2（build → start → call）

### 循环终止条件

- ✅ 接口 HTTP 2xx 且无异常堆栈 → **调试通过**
-  达到 `maxRetries` → 提示用户已完成 N 轮，建议检查是否有更深层问题
-  用户要求停止

### 卡住检测

如果连续 3 轮修复同一文件的同一方法均失败:
- 暂停并向用户说明："已连续 3 次修复 `File.java:行号`，但异常仍然存在。可能根因不在这个位置，建议扩大排查范围"
- 让用户决定继续还是换思路

## 注意事项

- 每次修改代码后必须先 `stop` 再 `start`（不依赖 Spring Boot DevTools 热加载）
- 临时文件 `.api_debug_stack.log` 和 `.api_debug_pid.txt` 生成在项目目录，调试完成后用 `stop` 清理 PID 文件
- 禁止修改 `.api-debug.json`、测试文件及其他与报错无关的代码
- 如果 `[STACK TRACE]` 中无项目内代码行（全是框架层），说明报错在框架配置层面，提示用户检查 application.yml 等配置文件
```

---

### Task 6: README 使用说明

**Files:**
- Create: `~/.claude/skills/api-debug/README.md`

- [ ] **Step 1: 编写用户使用说明**

```markdown
# API Debug Skill

通用 Java/Spring Boot 接口调试工具 — 调接口、抓报错、定位代码、修复建议、循环到通过。

## 安装

### 前置条件

```bash
python3 --version    # Python 3.8+
pip install requests # HTTP 请求库
```

Java + Maven 需已安装。

### Skill 加载

Skill 位于 `~/.claude/skills/api-debug/`，Claude Code 自动发现并加载。

## 使用方式

### 1. 在项目根目录创建 `.api-debug.json`

```json
{
  "project": {
    "path": "/absolute/path/to/your/project",
    "buildCmd": "mvn clean compile -pl your-module -am -DskipTests",
    "startCmd": "mvn spring-boot:run -pl your-module",
    "startupPattern": "Started Run in"
  },
  "api": {
    "url": "http://localhost:8080/your/api/endpoint",
    "method": "POST",
    "headers": {
      "snc-token": "your-auth-token",
      "Content-Type": "application/json"
    },
    "body": {"key": "value"},
    "fileFields": {}
  },
  "debug": {
    "maxRetries": 10
  }
}
```

### 2. 在 Claude Code 中触发

```
调试接口
接口报错，帮我看看
```

### 3. 调试过程

Claude 自动执行:
1. 编译项目 → 启动项目
2. 调用你配置的接口
3. 捕获异常 → 定位代码文件和行号 → 给出修复方案
4. 你选方案 → Claude 改代码 → 重新编译启动调试
5. 循环到接口通过

### 4. 手动使用引擎

```bash
cd /path/to/project  # 切换到 .api-debug.json 所在目录

python ~/.claude/skills/api-debug/api_debug.py build
python ~/.claude/skills/api-debug/api_debug.py start
python ~/.claude/skills/api-debug/api_debug.py call
python ~/.claude/skills/api-debug/api_debug.py check
python ~/.claude/skills/api-debug/api_debug.py stop
```
```

---

### Task 7: 集成验证

- [ ] **Step 1: 准备测试配置文件**

在项目根目录创建 `.api-debug.json`，填写正确的项目路径和接口信息。

- [ ] **Step 2: 验证 build 子命令**

```bash
cd /path/to/project
python ~/.claude/skills/api-debug/api_debug.py build
```
预期: [BUILD] SUCCESS

- [ ] **Step 3: 验证 start 子命令**

```bash
python ~/.claude/skills/api-debug/api_debug.py start
```
预期: 监控输出，最终显示 [START] Application ready

- [ ] **Step 4: 验证 call 子命令**

```bash
python ~/.claude/skills/api-debug/api_debug.py call
```
预期: 输出 HTTP 响应 + 堆栈状态

- [ ] **Step 5: 验证 stop 子命令**

```bash
python ~/.claude/skills/api-debug/api_debug.py stop
```
预期: [STOP] Done，进程终止

- [ ] **Step 6: 端到端校验**

在 Claude Code 中说"调试接口"，确保完整流程走通：
配置加载 → 编译 → 启动 → 调接口 → 错误分析展示 → 方案选择 → 修复 → 成功
