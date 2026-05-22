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


def load_config(config_path=CONFIG_FILE):
    """从指定路径加载配置文件，兼容旧版 api → apis 格式"""
    if not os.path.exists(config_path):
        print(f"[ERROR] {config_path} not found")
        sys.exit(1)
    with open(config_path, "r", encoding="utf-8") as f:
        config = json.load(f)
    # 向后兼容：旧版 api → apis
    if "api" in config and "apis" not in config:
        config["apis"] = [config["api"]]
    return config


def write_stack_line(line):
    """持续写入堆栈日志（start 命令每读一行调用一次）"""
    stack_log = ".api_debug_stack.log"
    try:
        with open(stack_log, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception as e:
        print(f"[WARN] write_stack_line: {e}", file=sys.stderr)
    # 限制文件大小，保留最后 50KB
    try:
        if os.path.getsize(stack_log) > 100 * 1024:
            with open(stack_log, "rb") as f:
                f.seek(-50 * 1024, os.SEEK_END)
                tail = f.read().decode("utf-8", errors="replace")
            with open(stack_log, "w", encoding="utf-8") as f:
                f.write(tail)
    except Exception as e:
        print(f"[WARN] write_stack_line trim: {e}", file=sys.stderr)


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

    if process.returncode != 0:
        print(f"[BUILD] FAILED (exit code {process.returncode})")
        output = process.stdout + "\n" + process.stderr
        for line in output.split("\n"):
            if re.search(r"\[ERROR\]|error:|cannot find symbol|package.*does not exist", line, re.IGNORECASE):
                print(f"  {line.strip()}")
        sys.exit(1)

    print("[BUILD] SUCCESS")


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
            # Windows 使用 taskkill 更可靠，/T 终止子进程树，/F 强制
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"],
                           capture_output=True, timeout=10)
        else:
            os.killpg(os.getpgid(pid), signal.SIGTERM)
    except (ProcessLookupError, OSError, subprocess.TimeoutExpired) as e:
        print(f"[STOP] Warning: Failed to kill process: {e}")
        # 验证进程是否还活着
        if is_process_alive(pid):
            return  # 进程还活着，保留 PID 文件
        # 进程已死，继续删除 PID 文件

    try:
        os.remove(PROCESS_PID_FILE)
    except OSError:
        pass
    print("[STOP] Done")


def is_process_alive(pid):
    """跨平台检查进程是否存活"""
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except (OSError, SystemError):
        # Windows 上 os.kill(pid, 0) 可能对运行中的进程也报错
        if os.name == "nt":
            try:
                result = subprocess.run(
                    ["tasklist", "/FI", f"PID eq {pid}", "/NH"],
                    capture_output=True, text=True, timeout=5
                )
                return str(pid) in result.stdout
            except Exception:
                return False
        return False


def cmd_check(config=None):
    """检查项目进程是否存活"""
    if not os.path.exists(PROCESS_PID_FILE):
        print("[CHECK] No PID file — process not running")
        sys.exit(1)

    with open(PROCESS_PID_FILE, "r") as f:
        pid = int(f.read().strip())

    if is_process_alive(pid):
        print(f"[CHECK] Process {pid} is alive")
    else:
        print(f"[CHECK] Process {pid} is dead")
        os.remove(PROCESS_PID_FILE)
        sys.exit(1)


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

    # 取最后一个异常（最内层/最新）
    return all_matches[-1].strip()


def cmd_list_apis(config):
    """列出所有配置的接口"""
    apis = config.get("apis", [])
    if not apis:
        print("[LIST] No APIs configured")
        return
    print(f"[LIST] {len(apis)} API(s) configured:\n")
    for i, api in enumerate(apis):
        print(f"  [{i}] {api.get('method', 'POST').upper()} {api['url']}")


def cmd_call(config, api_index=0):
    """调用接口，返回 HTTP 响应 + 进程日志中的最新异常堆栈"""
    apis = config.get("apis", [])
    if not apis or api_index >= len(apis):
        print(f"[CALL] ERROR: API index {api_index} out of range (total {len(apis)} APIs)")
        sys.exit(1)
    api = apis[api_index]
    url = api["url"]
    method = api.get("method", "POST").upper()
    headers = api.get("headers", {})
    body = api.get("body", {})
    file_fields = api.get("fileFields", {})

    # 检查进程是否存活
    if not os.path.exists(PROCESS_PID_FILE):
        print("[CALL] ERROR: Project process not running. Run 'start' first.")
        sys.exit(1)

    with open(PROCESS_PID_FILE, "r") as f:
        pid = int(f.read().strip())
    if not is_process_alive(pid):
        print("[CALL] ERROR: PID file exists but process is dead. Run 'start' first.")
        os.remove(PROCESS_PID_FILE)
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
                # 关闭已打开的文件
                for f in opened_files:
                    f.close()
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
            if not f.closed:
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


def main():
    parser = argparse.ArgumentParser(description="API Debug Engine")
    parser.add_argument("command", choices=["build", "start", "stop", "call", "check", "list"])
    parser.add_argument("--config", default=CONFIG_FILE, help="Config file path")
    parser.add_argument("--index", type=int, default=0, help="API index for 'call' command")
    args = parser.parse_args()

    # 切换到配置文件所在目录
    config_dir = os.path.dirname(os.path.abspath(args.config))
    os.chdir(config_dir)

    config = load_config(args.config)

    if args.command == "build":
        cmd_build(config)
    elif args.command == "start":
        cmd_start(config)
    elif args.command == "stop":
        cmd_stop(config)
    elif args.command == "call":
        cmd_call(config, args.index)
    elif args.command == "check":
        cmd_check(config)
    elif args.command == "list":
        cmd_list_apis(config)


if __name__ == "__main__":
    main()
