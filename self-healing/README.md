# 🔄 Self-Healing Infrastructure

> **Automatically detect service failures and recover them — zero human intervention.**
>
> Powered by **Prometheus · Alertmanager · Ansible · Python** on Ubuntu / Docker

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Prometheus](https://img.shields.io/badge/Prometheus-v2.51-orange)](https://prometheus.io)
[![Ansible](https://img.shields.io/badge/Ansible-2.15+-red)](https://www.ansible.com)
[![Python](https://img.shields.io/badge/Python-3.11-blue)](https://python.org)

---

## 📋 Table of Contents

- [Overview](#-overview)
- [Architecture](#-architecture)
- [Project Structure](#-project-structure)
- [Prerequisites](#-prerequisites)
- [Quick Start — Docker](#-quick-start--docker-compose)
- [Bare-Metal Setup — Ubuntu](#-bare-metal-setup--ubuntu)
- [Configuration Reference](#-configuration-reference)
- [Alert Rules Explained](#-alert-rules-explained)
- [Ansible Playbooks](#-ansible-playbooks)
- [Simulating a Failure](#-simulating-a-failure)
- [Demo Logs](#-demo-logs)
- [Extending the Project](#-extending-the-project)
- [Troubleshooting](#-troubleshooting)

---

## 🌐 Overview

This project implements a **fully automated self-healing infrastructure pipeline**. When a monitored service (NGINX) fails, the system:

1. **Detects** the failure within seconds via Prometheus metric scraping
2. **Classifies** the failure using pre-defined alert rules (service down, HTTP probe failing, CPU > 90%)
3. **Routes** the alert through Alertmanager to a custom Python webhook server
4. **Remediates** automatically by executing the appropriate Ansible playbook
5. **Validates** recovery and logs every action to a structured audit trail
6. **Resolves** the alert in Prometheus once the service is healthy again

**Mean Time To Recovery (MTTR): ~60 seconds** — fully autonomous.

---

## 🏗 Architecture

```
┌─────────────────────────────────────────────────────────────────────┐
│                    SELF-HEALING PIPELINE                            │
│                                                                     │
│  ┌──────────┐   scrape    ┌─────────────┐   fire    ┌───────────┐  │
│  │  NGINX   │◄────────────│ Prometheus  │──────────►│Alertmgr   │  │
│  │:80       │   metrics   │:9090        │  alert    │:9093      │  │
│  └────┬─────┘             └──────┬──────┘           └─────┬─────┘  │
│       │                          │                         │        │
│  ┌────▼─────┐             ┌──────▼──────┐           ┌─────▼─────┐  │
│  │  nginx-  │   stub_     │  blackbox-  │   HTTP    │  Webhook  │  │
│  │ exporter │   status    │  exporter   │   probe   │  Server   │  │
│  │:9113     │             │:9115        │           │:5001      │  │
│  └──────────┘             └─────────────┘           └─────┬─────┘  │
│                                                            │        │
│  ┌──────────┐                                       ┌─────▼─────┐  │
│  │   Node   │   host      ┌─────────────┐           │  Ansible  │  │
│  │ Exporter │   metrics   │  Grafana    │           │ Playbook  │  │
│  │:9100     │             │:3000        │           │ executor  │  │
│  └──────────┘             └─────────────┘           └───────────┘  │
└─────────────────────────────────────────────────────────────────────┘
```

### Data Flow on Alert

```
NGINX goes down
     │
     ▼  ~15s
Prometheus detects nginx_up=0
     │
     ▼  ~30s (for: 30s)
Alert state: FIRING
     │
     ▼  webhook fires
Alertmanager POST → http://webhook-server:5001/alert
     │
     ▼  immediately
Python app parses alert, checks cooldown, maps action
     │
     ▼
ansible-playbook restart_nginx.yml --extra-vars {...}
     │
     ├── Diagnose (config test, logs, resources)
     ├── Gate (abort if config broken)
     ├── Heal (reload → restart)
     ├── Validate (HTTP health check, systemd state)
     └── Harden (set restart policy)
     │
     ▼  ~60s total
NGINX healthy → Prometheus resolves alert ✓
```

---

## 📁 Project Structure

```
self-healing-infra/
├── 📄 docker-compose.yml            # Full stack in Docker
├── 📄 nginx.conf                    # NGINX with /health & /stub_status
│
├── 📂 prometheus/
│   ├── prometheus.yml               # Scrape config + alertmanager endpoint
│   ├── blackbox.yml                 # HTTP/TCP probe modules
│   └── rules/
│       └── alert_rules.yml          # NginxDown, HighCPU, DiskLow, NodeDown
│
├── 📂 alertmanager/
│   ├── alertmanager.yml             # Routes, receivers, inhibitions
│   └── templates/
│       └── email.tmpl               # HTML email template
│
├── 📂 webhook-server/
│   ├── app.py                       # Flask webhook + Ansible dispatcher
│   ├── Dockerfile
│   └── requirements.txt
│
├── 📂 ansible/
│   ├── ansible.cfg
│   ├── inventory/
│   │   └── hosts.ini
│   └── playbooks/
│       ├── restart_nginx.yml        # Primary heal: diagnose → restart → validate
│       ├── investigate_cpu.yml      # CPU spike investigation
│       ├── disk_cleanup.yml         # Automated disk reclamation
│       └── escalate.yml             # NodeDown — human required
│
├── 📂 scripts/
│   ├── setup.sh                     # Bare-metal Ubuntu installer
│   └── simulate_failure.sh          # Demo: stop NGINX and watch it recover
│
└── 📂 docs/
    └── demo_log.txt                 # Full captured demo session
```

---

## ✅ Prerequisites

### Docker Mode (Recommended)
| Tool | Version |
|---|---|
| Docker Engine | 24.x+ |
| Docker Compose | v2.x+ |
| curl | any |

### Bare-Metal Mode
| Tool | Version |
|---|---|
| Ubuntu | 22.04 or 24.04 |
| Ansible | 2.15+ |
| Python | 3.10+ |
| NGINX | 1.18+ |

---

## 🚀 Quick Start — Docker Compose

```bash
# 1. Clone the repository
git clone https://github.com/yourname/self-healing-infra.git
cd self-healing-infra

# 2. Launch the entire stack
docker compose up -d

# 3. Verify all containers are healthy
docker compose ps

# 4. Check NGINX health endpoint
curl http://localhost/health

# 5. Open Prometheus UI → check targets are UP
open http://localhost:9090/targets

# 6. Open Alertmanager UI
open http://localhost:9093

# 7. Run the failure simulation!
bash scripts/simulate_failure.sh
```

**Expected output:**
```
✓ AUTO-HEAL SUCCEEDED after ~95s
✓ NGINX is back → HTTP 200 ✓
```

---

## 🖥 Bare-Metal Setup — Ubuntu

```bash
# Run as root on your Ubuntu 22.04 / 24.04 VM
sudo bash scripts/setup.sh

# Verify services
systemctl status prometheus alertmanager node_exporter nginx webhook-healer

# Adjust Alertmanager webhook URL to point to localhost
vim /etc/alertmanager/alertmanager.yml
# Change: url: 'http://localhost:5001/alert'
systemctl reload alertmanager

# Test the failure simulation
bash scripts/simulate_failure.sh --bare-metal
```

---

## ⚙️ Configuration Reference

### Prometheus (`prometheus/prometheus.yml`)

| Parameter | Value | Purpose |
|---|---|---|
| `scrape_interval` | `15s` | How often to pull metrics |
| `evaluation_interval` | `15s` | How often to evaluate alert rules |
| Jobs | nginx, node_exporter, blackbox_http | What to monitor |

Reload config without restart:
```bash
curl -X POST http://localhost:9090/-/reload
```

### Alertmanager (`alertmanager/alertmanager.yml`)

| Setting | Value | Purpose |
|---|---|---|
| `group_wait` | `30s` (10s for critical) | Batch delay before firing |
| `group_interval` | `5m` | Re-send interval |
| `repeat_interval` | `1h` | Repeat if still firing |
| Webhook URL | `http://webhook-server:5001/alert` | Auto-heal endpoint |

### Webhook Server Environment Variables

| Variable | Default | Description |
|---|---|---|
| `WEBHOOK_USERNAME` | `alertmanager` | Basic auth username |
| `WEBHOOK_PASSWORD` | `changeme123` | Basic auth password |
| `ANSIBLE_DIR` | `/ansible` | Path to ansible directory |
| `COOLDOWN_SECONDS` | `120` | Min seconds between same-alert playbooks |

---

## 🚨 Alert Rules Explained

| Alert | Condition | `for` | Severity | Action |
|---|---|---|---|---|
| `NginxDown` | `nginx_up == 0` | 30s | critical | `restart_nginx` |
| `NginxHttpProbeFailure` | `probe_success == 0` | 45s | critical | `restart_nginx` |
| `NginxNoActiveConnections` | `nginx_connections_active == 0` | 2m | warning | `restart_nginx` |
| `HighCpuUsage` | CPU > 90% | 5m | critical | `investigate_cpu` |
| `HighMemoryUsage` | Memory > 85% | 5m | warning | `investigate_memory` |
| `DiskSpaceLow` | Disk > 80% | 10m | warning | `disk_cleanup` |
| `NodeDown` | `up == 0` (node_exporter) | 1m | critical | `escalate` |

### Inhibition Rules

If `NodeDown` fires for a host, all NGINX alerts for the same instance are **automatically silenced** — no point restarting NGINX on a dead host.

---

## 📚 Ansible Playbooks

### `restart_nginx.yml` — Primary Healing Playbook

**Steps executed:**
1. **Pre-check** — Create audit log directory, log attempt start
2. **Diagnose** — Capture pre-restart status, run `nginx -t`, snapshot system resources, tail error log
3. **Gate** — If config is broken, **abort** (prevent crash loop) and alert humans
4. **Heal** — Try graceful reload first; fall back to full stop+start
5. **Wait** — `wait_for` port 80 to be listening
6. **Validate** — HTTP health check with retries; assert systemd active state
7. **Harden** — Write `Restart=on-failure` drop-in to prevent future manual restarts
8. **Post** — Log SUCCESS/FAILURE to structured audit log, print summary

### Adding a New Playbook

1. Create `ansible/playbooks/my_new_action.yml`
2. Add the mapping in `webhook-server/app.py`:
   ```python
   ACTION_MAP["my_new_action"] = "playbooks/my_new_action.yml"
   ```
3. Add the alert rule in `prometheus/rules/alert_rules.yml` with `action: my_new_action`
4. Reload Prometheus: `curl -X POST http://localhost:9090/-/reload`

---

## 🔥 Simulating a Failure

### Docker
```bash
# Method 1: Use the simulation script
bash scripts/simulate_failure.sh

# Method 2: Manual
docker stop nginx
# Watch the logs
docker logs -f alertmanager
docker logs -f webhook-server
# Check audit log
docker exec webhook-server cat /var/log/self-healing/heal_audit.log
```

### Bare-Metal
```bash
# Stop NGINX
sudo systemctl stop nginx
bash scripts/simulate_failure.sh --bare-metal
# Audit log
sudo cat /var/log/self-healing/heal_audit.log
```

### Simulate High CPU
```bash
# Install stress-ng
apt-get install -y stress-ng
# Spike CPU for 10 minutes (will trigger HighCpuUsage after 5m)
stress-ng --cpu $(nproc) --timeout 600
```

---

## 📊 Demo Logs

See [`docs/demo_log.txt`](docs/demo_log.txt) for a full captured session showing:

- Stack startup
- NGINX failure injection
- Prometheus detection (T+27s)
- Alertmanager webhook dispatch (T+40s)
- Ansible playbook execution with full task output
- Recovery confirmation (T+62s)
- Audit trail

**Key metrics from demo:**
```
T+00s  NGINX stopped
T+27s  Prometheus: FIRING
T+40s  Alertmanager → Webhook
T+62s  NGINX recovered (HTTP 200)
MTTR:  ~62 seconds
```

---

## 🔧 Extending the Project

### Add Email Notifications
Edit `alertmanager/alertmanager.yml`, fill in `smtp_*` fields, and update the `ops-email` receiver's `to:` address.

### Add Slack Notifications
Replace the `api_url` in the `slack-warnings` receiver with your Slack Incoming Webhook URL.

### Add PagerDuty
Set `PAGERDUTY_KEY` environment variable and it will be used by `escalate.yml` for `NodeDown` events.

### Monitor Additional Services
1. Deploy the service's Prometheus exporter
2. Add a scrape job in `prometheus.yml`
3. Write alert rules in `prometheus/rules/`
4. Write an Ansible playbook in `ansible/playbooks/`
5. Map the action in `webhook-server/app.py`

### Add Grafana Dashboards
Import dashboard IDs from Grafana.com:
- **Node Exporter Full**: `1860`
- **NGINX**: `9614`
- **Alertmanager**: `9578`

---

## 🛠 Troubleshooting

| Symptom | Check | Fix |
|---|---|---|
| Prometheus targets DOWN | `http://localhost:9090/targets` | Check container networking / firewall |
| No alerts firing | `http://localhost:9090/alerts` | Verify rule files loaded, check `for:` duration |
| Webhook 401 | Webhook logs | Match username/password in alertmanager.yml & app.py env |
| Ansible fails | `docker logs webhook-server` | Check `ANSIBLE_DIR` path, inventory connection type |
| Alert fires but NGINX stays down | Audit log | Check if config gate aborted; run `nginx -t` manually |
| Cooldown blocking | `GET /status` on webhook | Wait for cooldown or restart webhook-server |

### Useful Commands
```bash
# Validate Prometheus config
docker exec prometheus promtool check config /etc/prometheus/prometheus.yml

# Validate alert rules
docker exec prometheus promtool check rules /etc/prometheus/rules/alert_rules.yml

# Validate Alertmanager config
docker exec alertmanager amtool check-config /etc/alertmanager/alertmanager.yml

# Manually send test alert to webhook
curl -X POST http://localhost:5001/alert \
  -u alertmanager:changeme123 \
  -H "Content-Type: application/json" \
  -d '{"alerts":[{"status":"firing","labels":{"alertname":"NginxDown","severity":"critical","service":"nginx","action":"restart_nginx","instance":"test"},"annotations":{"summary":"Test alert"}}]}'

# View real-time webhook logs
docker logs -f webhook-server

# Check audit trail
docker exec webhook-server cat /var/log/self-healing/heal_audit.log
```

---

## 📄 License

MIT License — see [LICENSE](LICENSE) for details.

---

## 🙌 Contributing

PRs welcome! Please:
1. Fork the repo
2. Create a feature branch (`git checkout -b feature/new-healer`)
3. Add your playbook + tests
4. Open a Pull Request

---

*Built with ❤️ for production reliability engineering.*
