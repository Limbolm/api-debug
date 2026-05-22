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
  "apis": [
    {
      "url": "http://localhost:8080/your/api/endpoint",
      "method": "POST",
      "headers": {
        "snc-token": "your-auth-token",
        "Content-Type": "application/json"
      },
      "body": {"key": "value"},
      "fileFields": {}
    }
  ],
  "debug": {
    "maxRetries": 10
  }
}
```

### 2. 在 Claude Code 中触发

```
调试接口
接口报错，帮我看看
帮我调试这个接口
```

### 3. 调试过程

Claude 自动执行:
1. 编译项目 → 启动项目
2. 调用你配置的接口
3. 捕获异常 → 定位代码文件和行号 → 给出 2-3 个修复方案
4. 你选方案 → Claude 改代码 → 重新编译启动调试
5. 循环到接口通过

### 4. 手动使用引擎

```bash
cd /path/to/project  # 切换到 .api-debug.json 所在目录

python ~/.claude/skills/api-debug/api_debug.py list
python ~/.claude/skills/api-debug/api_debug.py build
python ~/.claude/skills/api-debug/api_debug.py start
python ~/.claude/skills/api-debug/api_debug.py call
python ~/.claude/skills/api-debug/api_debug.py call --index 1
python ~/.claude/skills/api-debug/api_debug.py check
python ~/.claude/skills/api-debug/api_debug.py stop
```

## 配置字段说明

| 字段 | 说明 |
|------|------|
| `project.path` | 项目根目录绝对路径 |
| `project.buildCmd` | 编译命令（shell） |
| `project.startCmd` | 启动命令（stdout 输出用于监控） |
| `project.startupPattern` | stdout 中出现此字符串表示启动完成 |
| `apis` | 接口数组，每个元素包含 url / method / headers / body / fileFields |
| `apis[].url` | 接口完整 URL |
| `apis[].method` | GET/POST/PUT/DELETE |
| `apis[].headers` | 请求头（含认证 Token，如 snc-token） |
| `apis[].body` | 请求体（JSON 格式） |
| `apis[].fileFields` | 文件上传字段映射：`"字段名": "相对路径"` |
| `debug.maxRetries` | 最大调试循环轮次 |

## 清理

调试完成后项目目录下的临时文件可手动删除：
- `.api_debug_stack.log`
- `.api_debug_pid.txt`
