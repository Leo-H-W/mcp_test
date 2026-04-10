# Linux MCP Server - AI 代理开发指南

## 项目概述

Linux MCP Server 是一个基于 [Model Context Protocol (MCP)](https://modelcontextprotocol.io) 的安全 Linux 命令执行服务器。它允许 AI 客户端通过标准化的 MCP 接口安全地执行预授权的 Linux 命令。

### 核心特性

- **一次性 API Key 认证**：每个 API Key 只能使用一次，确保安全性
- **MD5 加密存储**：API Key 以 MD5 Hash 形式存储，明文只显示一次
- **有效期支持**：支持 30 分钟至永久的有效期设置（默认永久）
- **本地 Key 管理**：申请 Key 只能在服务器本机执行，无法远程申请
- **命令白名单机制**：仅允许执行预定义的安全命令
- **执行超时控制**：防止长时间运行的命令
- **输出大小限制**：限制输出大小防止资源耗尽
- **多种部署方式**：支持 Docker、Systemd、直接部署

## 技术栈

| 组件 | 版本/说明 |
|------|----------|
| Python | 3.9+ (推荐 3.11) |
| MCP SDK | FastMCP (>=1.0.0) |
| 数据验证 | Pydantic v2 (>=2.0.0) |
| 环境配置 | python-dotenv (>=1.0.0) |
| 可选存储 | Redis (用于分布式 API Key 存储) |

## 项目结构

```
linux_mcp_server/
├── server.py           # MCP 服务器主入口，定义工具和接口
├── config.py           # 配置管理，环境变量和常量定义
├── auth.py             # API Key 认证模块（MD5 哈希 + 有效期）
├── executor.py         # 安全命令执行器
├── requirements.txt    # Python 依赖
├── Dockerfile          # Docker 镜像构建（多阶段构建）
├── docker-compose.yml  # Docker Compose 配置
├── install.sh          # Linux 系统安装脚本
├── linux-mcp.service   # Systemd 服务配置模板
├── .env.example        # 环境变量配置示例
└── README.md           # 项目文档（中文）
```

## 模块说明

### server.py
MCP 服务器主模块，使用 FastMCP 框架：
- 定义 `linux_execute` 工具：执行安全的 Linux 命令
- 定义 `linux_list_commands` 工具：列出可用命令
- 支持 JSON 和 Markdown 两种响应格式
- 命令行参数支持：`--generate-key`, `--expiry-minutes`, `--list-commands`, `--host`, `--port`
- **本地 Key 管理**：`--generate-key` 只能在服务器本机执行，无法通过 MCP 远程申请

### config.py
配置管理模块：
- 从 `.env` 文件加载环境变量
- 定义允许/禁止的命令列表（白名单/黑名单）
- 安全设置：最大输出大小、超时时间、危险模式检测
- 支持自定义命令通过环境变量配置

### auth.py
API Key 认证模块：
- 生成格式为 `lnx_<32位十六进制>` 的 API Key
- **MD5 哈希存储**：明文 Key 只返回一次，之后只存储 MD5 Hash
- **有效期支持**：支持 30 分钟至 1 年的有效期，默认永久
- 一次性使用验证（使用后立即失效）
- 支持内存存储或 Redis 分布式存储
- 线程安全的并发访问控制

**核心类和方法：**
- `APIKeyRecord`: 存储 Key 的 MD5 Hash、创建时间、过期时间、使用时间
- `apply_for_key(expiry_minutes, client_id)`: 申请新 Key，返回明文 Key 和记录
- `validate_and_consume(api_key, client_id)`: 验证并使用 Key

### executor.py
安全命令执行器：
- 命令白名单验证
- 危险字符和模式检测
- 参数安全验证
- 子进程执行（`shell=False` 确保安全性）
- 输出截断和超时控制

## API Key 机制

### 申请流程（仅本地 CLI）

**⚠️ 安全设计**: 申请 API Key 只能在服务器本机通过命令行执行，**不能通过 MCP 远程申请**。这确保 Key 的发放完全由服务器管理员控制。

**通过 CLI 申请**（必须在服务器本机执行）：
```bash
# 永久有效
python server.py --generate-key

# 1 小时后过期
python server.py --generate-key --expiry-minutes 60

# 30 分钟后过期（最短有效期）
python server.py --generate-key --expiry-minutes 30
```

输出示例：
```
============================================================
New API Key Generated
============================================================

lnx_a1b2c3d4e5f6g7h8i9j0k1l2m3n4o5p6

============================================================
Key Details:
  - Type: 60 minutes
  - Created: 2026-04-10 10:30:00
  - Expires: 2026-04-10 11:30:00
  - Hash: 5d41402abc4b2a76...

IMPORTANT:
- This key can ONLY be used ONCE
- COPY IT NOW - it will never be shown again!
============================================================
```

### 安全特性

- **明文只显示一次**：申请时返回，之后仅存储 MD5 Hash
- **MD5 哈希验证**：验证时计算输入 Key 的 MD5，与存储的 Hash 比较
- **有效期检查**：验证时检查是否过期
- **一次性使用**：验证后立即标记为已使用
- **不可逆向**：无法从 MD5 Hash 反推出原始 Key

## 开发环境设置

### 1. 直接部署开发

```bash
cd linux_mcp_server

# 创建虚拟环境
python3 -m venv venv
source venv/bin/activate  # Windows: venv\Scripts\activate

# 安装依赖
pip install -r requirements.txt

# 生成测试 API Key（永久有效）
python server.py --generate-key

# 生成 1 小时后过期的 Key
python server.py --generate-key --expiry-minutes 60

# 启动开发服务器
python server.py --host 0.0.0.0 --port 8000
```

### 2. Docker 开发

```bash
# 构建镜像
docker build -t linux-mcp-server .

# 运行容器
docker run -d -p 8000:8000 --name linux-mcp linux-mcp-server

# 查看日志
docker logs -f linux-mcp
```

### 3. Docker Compose 开发

```bash
# 启动服务
docker-compose up -d

# 查看日志
docker-compose logs -f
```

## 配置说明

通过 `.env` 文件或环境变量配置：

```bash
# 服务器设置
HOST=0.0.0.0              # 监听地址
PORT=8000                 # 监听端口

# 安全设置
MAX_OUTPUT_SIZE=102400    # 最大输出大小（字节），默认 100KB
DEFAULT_TIMEOUT=30        # 默认超时（秒）
MAX_TIMEOUT=300           # 最大超时（秒）

# 日志
LOG_LEVEL=INFO            # 日志级别 (DEBUG/INFO/WARNING/ERROR)
LOG_FILE=server.log       # 日志文件路径（可选）

# 可选：Redis 存储（多实例共享 API Key 状态）
REDIS_URL=redis://localhost:6379/0

# 自定义命令
CUSTOM_ALLOWED_COMMANDS=ls,cat,pwd      # 覆盖默认白名单
CUSTOM_BLOCKED_COMMANDS=custom_cmd      # 添加到黑名单
```

## MCP 工具列表

### 1. linux_execute

执行 Linux 命令（需要一次性 API Key）。

**参数：**
- `api_key` (str): 一次性 API Key
- `command` (str): 要执行的命令
- `args` (List[str]): 命令参数
- `timeout` (int): 超时时间（秒）
- `response_format` (str): 响应格式（json/markdown）

### 2. linux_list_commands

列出所有可用命令（需要一次性 API Key）。

## 命令白名单

### 允许执行的命令类别

| 类别 | 命令 |
|------|------|
| 文件操作 | `ls`, `cat`, `head`, `tail`, `find`, `grep`, `wc`, `diff`, `touch`, `mkdir`, `cp`, `mv`, `stat` |
| 系统信息 | `pwd`, `uname`, `df`, `du`, `free`, `ps`, `uptime`, `hostname`, `env` |
| 网络工具 | `ping`, `curl`, `wget`, `netstat`, `ss`, `host`, `nslookup`, `dig` |
| 文本处理 | `echo`, `sort`, `uniq`, `awk`, `sed`, `cut`, `tr`, `strings` |
| 压缩工具 | `tar`, `gzip`, `gunzip`, `zip`, `unzip`, `xz` |
| 开发工具 | `git`, `python3`, `pip3`, `node`, `npm`, `gcc`, `make` |

### 明确禁止的命令

- **权限提升**: `sudo`, `su`, `doas`, `pkexec`
- **用户管理**: `passwd`, `usermod`, `useradd`, `userdel`
- **磁盘操作**: `mkfs`, `fdisk`, `parted`, `dd`
- **系统控制**: `shutdown`, `reboot`, `systemctl`
- **进程信号**: `kill`, `killall`, `pkill`
- **Shell**: `bash`, `sh`, `zsh` 等
- **远程访问**: `ssh`, `telnet`, `nc`

## API 使用示例

### MCP 客户端配置 (Claude Desktop)

```json
{
  "mcpServers": {
    "linux": {
      "type": "http",
      "url": "http://localhost:8000/mcp/v1"
    }
  }
}
```

### 完整使用流程

1. **在服务器本机申请 Key**（CLI）：
```bash
python server.py --generate-key --expiry-minutes 60
# 输出: lnx_a1b2c3d4e5f6g7h8i9j0k1l2m3n4o5p6
```

2. **复制返回的 api_key**

3. **通过 MCP 执行命令**（调用 linux_execute）：
```json
{
  "api_key": "lnx_a1b2c3d4e5f6g7h8i9j0k1l2m3n4o5p6",
  "command": "ls",
  "args": ["-la", "/tmp"],
  "timeout": 30
}
```

## 测试策略

### 手动测试

```bash
# 1. 列出所有允许命令
python server.py --list-commands

# 2. 生成测试 Key（永久有效）- 只能在服务器本机执行
python server.py --generate-key

# 3. 生成 30 分钟有效的 Key
python server.py --generate-key --expiry-minutes 30

# 4. 启动服务器（后台运行）
python server.py --host 0.0.0.0 --port 8000

# 5. 使用 MCP Inspector 测试（在另一终端）
npx @modelcontextprotocol/inspector python server.py
```

### 安全测试要点

1. **API Key 一次性验证**：确保同一 Key 不能重复使用
2. **有效期验证**：测试过期 Key 被拒绝
3. **MD5 存储验证**：确认明文 Key 只返回一次
4. **命令白名单**：验证非白名单命令被拒绝
5. **危险字符过滤**：测试 `;`, `|`, `&`, `$` 等字符被拦截
6. **超时控制**：验证长时间运行命令被终止
7. **输出限制**：测试大输出被截断

## 部署流程

### 1. 直接部署（生产环境）

```bash
# 运行安装脚本
sudo bash install.sh

# 编辑配置
sudo nano /opt/linux-mcp-server/.env

# 生成永久 API Key
sudo /opt/linux-mcp-server/venv/bin/python /opt/linux-mcp-server/server.py --generate-key

# 生成 1 天有效期的 Key
sudo /opt/linux-mcp-server/venv/bin/python /opt/linux-mcp-server/server.py --generate-key --expiry-minutes 1440

# 启动服务
sudo systemctl start linux-mcp
sudo systemctl enable linux-mcp
```

### 2. Docker 部署

```bash
docker build -t linux-mcp-server .
docker run -d \
  -p 8000:8000 \
  -e LOG_LEVEL=INFO \
  --name linux-mcp \
  linux-mcp-server
```

### 3. Docker Compose 部署

```bash
docker-compose up -d
```

## 日志监控

### Systemd 日志

```bash
sudo journalctl -u linux-mcp -f
```

### Docker 日志

```bash
docker logs -f linux-mcp
```

### 文件日志

```bash
tail -f /var/log/linux-mcp/server.log
```

## 安全注意事项

### 生产环境部署建议

1. **网络隔离**：建议在内网或 VPN 环境下使用
2. **防火墙限制**：使用防火墙限制访问 IP
   ```bash
   # firewalld
   sudo firewall-cmd --permanent --add-rich-rule='rule family="ipv4" source address="10.0.0.0/8" port protocol="tcp" port="8000" accept'
   sudo firewall-cmd --reload
   ```
3. **HTTPS 反向代理**：生产环境建议使用 Nginx/Caddy 提供 HTTPS
4. **最小权限**：以非 root 用户运行服务（已通过安装脚本配置）
5. **定期审计**：检查命令执行日志和 API Key 使用记录

### 代码安全规范

- 永远不要设置 `shell=True`（已在代码中强制）
- 所有用户输入经过验证（Pydantic 模型 + 自定义验证）
- API Key 以 MD5 Hash 存储，明文只返回一次
- 有效期检查防止过期 Key 被滥用
- 一次性使用防止重放攻击
- 输出大小限制防止 DoS
- 危险字符和模式黑名单

## 故障排除

### 常见问题

**Q: 如何批量生成不同有效期的 Key？**

```bash
# 生成 10 个 1 小时有效期的 Key
for i in {1..10}; do
  python server.py --generate-key --expiry-minutes 60 >> api_keys_1h.txt
done

# 生成 5 个永久有效的 Key
for i in {1..5}; do
  python server.py --generate-key >> api_keys_permanent.txt
done
```

**Q: Key 过期了怎么办？**

Key 过期后无法恢复，需要重新申请：
```bash
python server.py --generate-key --expiry-minutes 60
```

**Q: 服务启动失败？**

```bash
# 检查状态
sudo systemctl status linux-mcp

# 查看详细日志
sudo journalctl -u linux-mcp -n 100 --no-pager
```

**Q: 命令被拒绝执行？**

检查命令是否在白名单中：
```bash
python server.py --list-commands | grep your_command
```

## 开发规范

### 代码风格

- 遵循 PEP 8 规范
- 使用类型注解
- 添加详细的 docstring
- 异常处理必须记录日志

### 添加新功能流程

1. 修改 `config.py` 更新配置（如需要）
2. 在 `auth.py` 添加认证逻辑（如需要）
3. 在 `executor.py` 添加命令验证逻辑（如需要）
4. 在 `server.py` 添加 MCP 工具（如需要）
5. 更新 `README.md` 和 `AGENTS.md` 文档
6. 测试验证

### 添加新命令到白名单

编辑 `config.py` 中的 `DEFAULT_ALLOWED_COMMANDS`：

```python
DEFAULT_ALLOWED_COMMANDS: Set[str] = {
    # ... 现有命令
    "your_new_command",  # 添加新命令
}
```

或在 `.env` 中配置：
```bash
CUSTOM_ALLOWED_COMMANDS=cmd1,cmd2,your_new_command
```

## 许可证

MIT License
