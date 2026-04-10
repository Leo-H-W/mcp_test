#!/bin/bash
#
# Linux MCP Server Installation Script
# This script installs the Linux MCP Server on a Linux system
#

set -e

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Configuration
INSTALL_DIR="/opt/linux-mcp-server"
SERVICE_NAME="linux-mcp"
USER_NAME="mcpuser"

echo -e "${GREEN}Linux MCP Server Installation Script${NC}"
echo "======================================"
echo

# Check if running as root
if [ "$EUID" -ne 0 ]; then
    echo -e "${RED}Error: Please run as root (use sudo)${NC}"
    exit 1
fi

# Check Python version
if ! command -v python3 &> /dev/null; then
    echo -e "${RED}Error: Python 3 is not installed${NC}"
    exit 1
fi

PYTHON_VERSION=$(python3 --version | cut -d' ' -f2 | cut -d'.' -f1,2)
REQUIRED_VERSION="3.9"

if [ "$(printf '%s\n' "$REQUIRED_VERSION" "$PYTHON_VERSION" | sort -V | head -n1)" != "$REQUIRED_VERSION" ]; then
    echo -e "${RED}Error: Python 3.9 or higher is required (found $PYTHON_VERSION)${NC}"
    exit 1
fi

echo -e "${GREEN}✓ Python version check passed${NC}"

# Create user
if id "$USER_NAME" &>/dev/null; then
    echo -e "${YELLOW}User $USER_NAME already exists${NC}"
else
    echo "Creating user: $USER_NAME"
    useradd -r -s /bin/false -M "$USER_NAME"
    echo -e "${GREEN}✓ User created${NC}"
fi

# Create installation directory
echo "Creating installation directory: $INSTALL_DIR"
mkdir -p "$INSTALL_DIR"
mkdir -p "$INSTALL_DIR/logs"

# Copy files
echo "Copying application files..."
cp -r *.py "$INSTALL_DIR/"
cp requirements.txt "$INSTALL_DIR/"

if [ -f ".env" ]; then
    cp .env "$INSTALL_DIR/"
    chmod 600 "$INSTALL_DIR/.env"
else
    cp .env.example "$INSTALL_DIR/.env"
    echo -e "${YELLOW}⚠ .env file not found, using .env.example${NC}"
    echo -e "${YELLOW}  Please edit $INSTALL_DIR/.env to configure the server${NC}"
fi

# Set permissions
chown -R "$USER_NAME:$USER_NAME" "$INSTALL_DIR"
chmod 750 "$INSTALL_DIR"
chmod 755 "$INSTALL_DIR"/*.py

# Create virtual environment
echo "Creating Python virtual environment..."
cd "$INSTALL_DIR"
python3 -m venv venv
source venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt

echo -e "${GREEN}✓ Dependencies installed${NC}"

# Create systemd service
echo "Installing systemd service..."
cat > "/etc/systemd/system/${SERVICE_NAME}.service" << EOF
[Unit]
Description=Linux MCP Server
After=network.target

[Service]
Type=simple
User=$USER_NAME
Group=$USER_NAME
WorkingDirectory=$INSTALL_DIR
Environment=PATH=$INSTALL_DIR/venv/bin
EnvironmentFile=$INSTALL_DIR/.env
ExecStart=$INSTALL_DIR/venv/bin/python server.py --host 0.0.0.0 --port 8000
Restart=always
RestartSec=5
StandardOutput=journal
StandardError=journal
SyslogIdentifier=$SERVICE_NAME

# Security hardening
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true
ReadWritePaths=$INSTALL_DIR/logs

[Install]
WantedBy=multi-user.target
EOF

echo -e "${GREEN}✓ Service installed${NC}"

# Reload systemd
systemctl daemon-reload

# Create log directory
mkdir -p /var/log/linux-mcp
chown "$USER_NAME:$USER_NAME" /var/log/linux-mcp

echo
echo -e "${GREEN}======================================${NC}"
echo -e "${GREEN}Installation completed successfully!${NC}"
echo -e "${GREEN}======================================${NC}"
echo
echo "Next steps:"
echo "  1. Edit configuration: sudo nano $INSTALL_DIR/.env"
echo "  2. Generate API Key:   sudo $INSTALL_DIR/venv/bin/python $INSTALL_DIR/server.py --generate-key"
echo "  3. Start service:      sudo systemctl start $SERVICE_NAME"
echo "  4. Enable on boot:     sudo systemctl enable $SERVICE_NAME"
echo "  5. Check status:       sudo systemctl status $SERVICE_NAME"
echo "  6. View logs:          sudo journalctl -u $SERVICE_NAME -f"
echo
echo "Service commands:"
echo "  - Start:   sudo systemctl start $SERVICE_NAME"
echo "  - Stop:    sudo systemctl stop $SERVICE_NAME"
echo "  - Restart: sudo systemctl restart $SERVICE_NAME"
echo "  - Status:  sudo systemctl status $SERVICE_NAME"
echo

# Check if firewalld or ufw is active
if command -v firewall-cmd &> /dev/null && systemctl is-active --quiet firewalld; then
    echo -e "${YELLOW}Note: firewalld is active. You may need to open port 8000:${NC}"
    echo "  sudo firewall-cmd --permanent --add-port=8000/tcp"
    echo "  sudo firewall-cmd --reload"
elif command -v ufw &> /dev/null && ufw status | grep -q "Status: active"; then
    echo -e "${YELLOW}Note: ufw is active. You may need to open port 8000:${NC}"
    echo "  sudo ufw allow 8000/tcp"
fi
