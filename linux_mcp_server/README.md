# Linux MCP Server

一个安全的 Linux 命令执行 MCP (Model Context Protocol) 服务器，支持 API Key 一次性认证。

## 特性

- 🔐 **一次性 API Key 认证** - 每个 API Key 只能使用一次，确保安全性
- 🔒 **MD5 加密存储** - API Key 以 MD5 Hash 形式存储，明文只显示一次
- ⏰ **有效期支持** - 支持 30 分钟至永久的有效期设置（默认永久）
- 🛡️ **本地 Key 管理** - 申请 Key 只能在服务器本机执行，无法远程申请
- 🛡️ **命令白名单** - 只允许执行预定义的安全命令
- ⏱️ **执行超时控制** - 防止长时间运行的命令
- 📏 **输出限制** - 限制输出大小防止资源耗尽
- 🐳 **多种部署方式** - 支持 Docker、Systemd、直接部署
- 🔧 **可配置** - 通过环境变量灵活配置

## 支持的命令

### 文件操作
`ls`, `cat`, `head`, `tail`, `find`, `grep`, `wc`, `diff`, `less`, `more`, `touch`, `mkdir`, `rmdir`, `mv`, `cp`, `stat`

### 系统信息
`pwd`, `uname`, `df`, `du`, `free`, `ps`, `uptime`, `who`, `hostname`, `env`, `nproc`

### 网络工具
`ping`, `curl`, `wget`, `netstat`, `ss`, `host`, `nslookup`, `dig`, `traceroute`

### 文本处理
`echo`, `sort`, `uniq`, `awk`, `sed`, `cut`, `tr`, `rev`, `strings`, `nl`

### 压缩工具
`tar`, `gzip`, `gunzip`, `zip`, `unzip`, `xz`

### 开发工具
`git`, `python3`, `pip3`, `node`, `npm`, `gcc`, `make`

## 快速开始

### 方式一：直接部署

```bash
# 克隆或下载代码
cd linux_mcp_server

# 安装依赖
pip install -r requirements.txt

# 生成 API Key
python server.py --generate-key
# 输出: lnx_a1b2c3d4e5f6g7h8i9j0k1l2m3n4o5p6

# 启动服务器
python server.py --host 0.0.0.0 --port 8000
```

### 方式二：使用安装脚本

```bash
# 运行安装脚本（需要 root 权限）
sudo bash install.sh

# 编辑配置
sudo nano /opt/linux-mcp-server/.env

# 生成 API Key
sudo /opt/linux-mcp-server/venv/bin/python /opt/linux-mcp-server/server.py --generate-key

# 启动服务
sudo systemctl start linux-mcp
sudo systemctl enable linux-mcp
```

### 方式三：Docker 部署

```bash
# 构建镜像
docker build -t linux-mcp-server .

# 运行容器
docker run -d \
  -p 8000:8000 \
  -e LOG_LEVEL=INFO \
  --name linux-mcp \
  linux-mcp-server
```

### 方式四：Docker Compose

```bash
docker-compose up -d
```

## 配置

通过环境变量或 `.env` 文件配置：

```bash
# 服务器设置
HOST=0.0.0.0              # 监听地址
PORT=8000                 # 监听端口

# 安全设置
MAX_OUTPUT_SIZE=102400    # 最大输出大小（字节）
DEFAULT_TIMEOUT=30        # 默认超时（秒）
MAX_TIMEOUT=300           # 最大超时（秒）

# 日志
LOG_LEVEL=INFO            # 日志级别
LOG_FILE=server.log       # 日志文件

# 可选：Redis 存储（多实例共享）
REDIS_URL=redis://localhost:6379/0

# 自定义命令
CUSTOM_ALLOWED_COMMANDS=ls,cat,pwd
custom_blocked_commands=custom_cmd
```

## API 使用

### 申请 API Key（仅本地 CLI）

**⚠️ 重要**: 出于安全考虑，申请 API Key 只能在服务器本机通过命令行执行，**不能通过 MCP 远程申请**。

#### 命令行 (CLI)

```bash
# 生成永久有效的 Key
python server.py --generate-key

# 生成 1 小时后过期的 Key
python server.py --generate-key --expiry-minutes 60

# 生成 30 分钟后过期的 Key（最短有效期）
python server.py --generate-key --expiry-minutes 30

# 生成 1 天后过期的 Key
python server.py --generate-key --expiry-minutes 1440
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
- Format: lnx_<32 hexadecimal characters>
============================================================
```

**重要**: API Key 只在申请时显示一次，请立即复制保存！

### 查看可用命令

```bash
python server.py --list-commands
```

### 执行命令

通过 MCP 客户端调用 `linux_execute` 工具：

```json
{
  "api_key": "lnx_a1b2c3d4e5f6g7h8i9j0k1l2m3n4o5p6",
  "command": "ls",
  "args": ["-la", "/tmp"],
  "timeout": 30,
  "response_format": "json"
}
```

### MCP 客户端配置示例

#### Claude Desktop

```json
{
  "mcpServers": {
    "linux": {
      "type": "http",
      "url": "http://your-server:8000/mcp/v1"
    }
  }
}
```

#### Cline

在 `cline_mcp_settings.json` 中添加：

```json
{
  "mcpServers": {
    "linux": {
      "command": "python",
      "args": ["/path/to/server.py"]
    }
  }
}
```

## 安全注意事项

⚠️ **重要提示**

1. **网络隔离** - 建议在内网或 VPN 环境下使用
2. **防火墙** - 使用防火墙限制访问 IP
3. **HTTPS** - 生产环境建议使用 HTTPS 反向代理
4. **定期审计** - 检查命令执行日志
5. **最小权限** - 以非 root 用户运行服务

### 危险命令黑名单

以下命令被明确禁止：
- `sudo`, `su`, `passwd` - 权限提升
- `rm -rf /`, `mkfs`, `fdisk` - 破坏性操作
- `ssh`, `telnet`, `nc` - 远程访问
- `kill`, `killall` - 进程终止
- 所有 Shell（bash, sh, zsh 等）

## 响应格式

### 成功响应

```json
{
  "success": true,
  "stdout": "total 12\ndrwxrwxrwt  3 root root 4096 Jan 1 00:00 .\n...",
  "stderr": "",
  "exit_code": 0,
  "execution_time_ms": 45.23,
  "command": "ls -la /tmp",
  "truncated": false,
  "api_key_consumed": true
}
```

### 错误响应

```json
{
  "success": false,
  "stdout": "",
  "stderr": "Authentication failed: API Key has already been used",
  "exit_code": -1,
  "error_message": "API Key has already been used",
  "api_key_consumed": false
}
```

## 工具列表

| 工具名 | 描述 | 只读 | 需要 Key |
|--------|------|------|----------|
| `linux_execute` | 执行 Linux 命令 | 否 | 是 |
| `linux_list_commands` | 列出可用命令 | 是 | 是 |

### 工具说明

#### linux_execute
执行 Linux 命令（需要一次性 API Key）。

#### linux_list_commands
列出所有可用命令（需要一次性 API Key）。

## 故障排除

### 检查服务状态

```bash
sudo systemctl status linux-mcp
```

### 查看日志

```bash
# Systemd
sudo journalctl -u linux-mcp -f

# Docker
docker logs -f linux-mcp

# 文件日志
tail -f /var/log/linux-mcp/server.log
```

### 常见问题

**Q: API Key 只能使用一次，如何批量生成？**

在服务器本机执行：
```bash
# 生成 10 个永久 Key
for i in {1..10}; do
  python server.py --generate-key >> api_keys.txt
done

# 生成 10 个 1 小时有效的 Key
for i in {1..10}; do
  python server.py --generate-key --expiry-minutes 60 >> api_keys_1h.txt
done
```

**Q: 为什么不能远程申请 Key？**

出于安全考虑，申请 Key 只能在服务器本机执行。这确保：
- Key 的发放完全由服务器管理员控制
- 防止未授权用户大量申请 Key
- 符合最小权限原则

**Q: Server 如何后台运行？**

使用 Systemd（推荐生产环境）：
```bash
sudo systemctl start linux-mcp
sudo systemctl enable linux-mcp
```

或使用 Docker：
```bash
docker-compose up -d
```

**Q: 如何添加自定义命令？**

编辑 `.env` 文件：
```bash
CUSTOM_ALLOWED_COMMANDS=my_custom_cmd,another_cmd
```

**Q: 如何限制访问 IP？**

使用防火墙：
```bash
# firewalld
sudo firewall-cmd --permanent --add-rich-rule='rule family="ipv4" source address="10.0.0.0/8" port protocol="tcp" port="8000" accept'
sudo firewall-cmd --reload

# ufw
sudo ufw allow from 10.0.0.0/8 to any port 8000
```

## 开发

### 项目结构

```
linux_mcp_server/
├── server.py           # 主服务入口
├── config.py           # 配置文件
├── auth.py             # API Key 认证
├── executor.py         # 命令执行器
├── requirements.txt    # 依赖
├── Dockerfile          # Docker 镜像
├── docker-compose.yml  # Docker Compose
├── install.sh          # 安装脚本
└── README.md           # 使用文档
```

### 本地开发

```bash
# 创建虚拟环境
python3 -m venv venv
source venv/bin/activate

# 安装依赖
pip install -r requirements.txt

# 运行测试
python server.py --list-commands

# 生成测试 Key
python server.py --generate-key
```

## 许可证

MIT License

## 贡献

欢迎提交 Issue 和 Pull Request！
