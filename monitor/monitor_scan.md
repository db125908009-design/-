# 跨系统资源监控部署：基于 SSH 的远程数据采集架构

通过 Bash 脚本进行 Linux 虚拟机数据采集，并利用 Windows 主机的 Python 程序通过 SSH 进行自动化数据拉取。

---

## 1. 系统架构概述
* **数据源 (虚拟机)**：运行 Bash 脚本 (`monitor.sh`)，通过 `cron` 定时将系统资源状态（CPU、内存、网络）输出为 `/tmp/system_stats.json`。
* **传输层**：SSH 协议（配合公钥认证实现免密）。
* **指挥中心 (Windows)**：运行 Python 脚本 (`central_collector.py`)，每分钟自动 SSH 连接虚拟机，读取 JSON 数据并归档至本地目录。

---

## 2. 虚拟机端配置 (Ubuntu)

### 2.1 SSH 服务部署
安装并确保 SSH 服务运行：
```bash
sudo apt update
sudo apt install openssh-server -y
```
检查状态：

```bash
sudo systemctl status ssh #(确保显示 active (running))
```

### 2.2 数据采集脚本 (`~/Desktop/monitor.sh`)
在桌面上创建脚本：
```bash
nano ~/monitor.sh
```
填入以下逻辑：
```bash
#!/bin/bash

# 1. 配置区域
INTERFACE="enp0s3"              # 指定要监控的网卡接口名称 (使用 'ip link' 查看)
STORAGE_FILE="/tmp/net_stats_prev" # 用于存放上一次统计的流量数据，以便计算差值
OUTPUT_FILE="/tmp/system_stats.json" # 最终生成的 JSON 数据文件路径

# 2. 获取基础信息
TIMESTAMP=$(date +"%Y-%m-%d %H:%M:%S") # 获取当前系统时间
RX_CURRENT=$(cat /sys/class/net/$INTERFACE/statistics/rx_bytes) # 读取网卡当前的接收总字节数
TX_CURRENT=$(cat /sys/class/net/$INTERFACE/statistics/tx_bytes) # 读取网卡当前的发送总字节数

# 3. 计算流量增量逻辑
# 如果存在历史数据文件，则读取；否则将当前值作为初始值
if [ -f "$STORAGE_FILE" ]; then
    read RX_PREV TX_PREV < "$STORAGE_FILE"
else
    RX_PREV=$RX_CURRENT
    TX_PREV=$TX_CURRENT
fi

# 计算两次采样之间的流量变化 (当前值 - 上一次值)
RX_DIFF=$((RX_CURRENT - RX_PREV))
TX_DIFF=$((TX_CURRENT - TX_PREV))

# 将当前的统计值覆盖写入文件，为下一分钟的计算做准备
echo "$RX_CURRENT $TX_CURRENT" > "$STORAGE_FILE"

# 4. 获取系统负载与内存状态
# 获取 1 分钟内的 CPU 平均负载
CPU_LOAD=$(uptime | awk -F'load average:' '{ print $2 }' | cut -d, -f1 | xargs)
# 获取当前已用内存 (单位：MB)
MEM_USED=$(free -m | awk '/Mem:/ {print $3}')

# 5. 输出 JSON 文件
# 使用 cat <<EOF 将数据格式化写入到 JSON 文件中
cat <<EOF > $OUTPUT_FILE
{
  "timestamp": "$TIMESTAMP",
  "cpu_load_1min": $CPU_LOAD,
  "memory_used_mb": $MEM_USED,
  "network_delta_bytes": {
    "rx_per_min": $RX_DIFF,
    "tx_per_min": $TX_DIFF
  }
}
EOF
```
**赋予执行权限：**
```bash
chmod +x ~/Desktop/monitor.sh
```

### 2.3 定时任务 (Cron)
运行 `crontab -e` (选择 `1`)，添加定时任务：

```bash
* * * * * /home/vboxuser/Desktop/monitor.sh
```
可以根据需要进行修改：
修改脚本路径：确保路径指向你的脚本真实所在位置。
修改执行频率：Cron 的语法是 分 时 日 月 周。
常用的频率修改示例：
每 5 分钟执行一次：
*/5 * * * * /home/vboxuser/Desktop/monitor.sh
每小时执行一次：
0 * * * * /home/vboxuser/Desktop/monitor.sh
每天凌晨 2 点执行：
0 2 * * * /home/vboxuser/Desktop/monitor.sh

### 2.4 配置 SSH 免密登录 
这是 Windows 能够无需密码直接抓取数据的核心。
在 Windows 上查看公钥：
```bash
ssh-keygen   #（一路回车）
cat ~/.ssh/id_rsa.pub，
```

在虚拟机上运行：
```bash
mkdir -p ~/.ssh
nano ~/.ssh/authorized_keys
```
将刚才从 Windows 复制的公钥粘贴进去，保存退出。
```bash
chmod 600 ~/.ssh/authorized_keys #确保权限安全
```
---

### 2.5 验证 桥接 环境下的访问
由于使用 桥接，需确保虚拟机的 IP 地址。
查看 IP：运行 ip addr show enp0s3（或对应的网卡名），找到 inet 后面的地址（例如 10.0.2.15）
测试：在 Windows 的 CMD 或 PowerShell 中运行：
```bash
ssh vboxuser@10.0.2.15 "cat /tmp/system_stats.json"
```

如果能看到 JSON 输出且没让你输入密码，说明配置已完美完成。

## 3. Windows 端配置

### 3.1 环境准备
安装 `paramiko` 库以支持 SSH 操作：
```powershell
pip install paramiko
```

### 3.2 自动化采集脚本 (`central_collector.py`)
```python
import paramiko, json, os, time, logging

# 虚拟机连接配置
# 虚拟机列表及对应的用户名
VMS = [
    {"ip": "10.25.117.25", "user": "vboxuser"},
    {"ip": "10.25.117.17", "user": "vboxuser"}
    # 如果有更多机器，继续在这里添加
]

# 本地保存数据的路径
LOCAL_BASE_DIR = r"D:\code\pycode\logs"

def collect_from_vm(vm):
    ip = vm["ip"]
    user = vm["user"]
    
    # 创建 SSH 客户端
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    
    try:
        # 使用你 Windows 默认的私钥路径，确保虚拟机里已经添加了你的公钥
        client.connect(ip, username=user)
        
        # 远程读取 JSON 文件
        stdin, stdout, stderr = client.exec_command("cat /tmp/system_stats.json")
        json_str = stdout.read().decode('utf-8')
        
        if json_str:
            data = json.loads(json_str)
            # 保存到本地
            save_path = os.path.join(LOCAL_BASE_DIR, ip)
            if not os.path.exists(save_path):
                os.makedirs(save_path)
            
            filename = f"stats_{time.strftime('%Y%m%d_%H%M')}.json"
            with open(os.path.join(save_path, filename), 'w') as f:
                json.dump(data, f, indent=2)
            print(f"成功同步 {ip} 的数据至 {filename}")
        
    except Exception as e:
        print(f"无法连接 {ip}: {e}")
    finally:
        client.close()

if __name__ == "__main__":
    while True:
        print("开始新一轮数据采集...")
        for vm in VMS:
            collect_from_vm(vm)
        print("采集完成，等待 60 秒...")
        time.sleep(60) # 每分钟采集一次
```

---

## 4. 故障排查清单
* **无法 Ping 通虚拟机**：检查 VirtualBox 网络模式是否为“桥接网卡”。
* **SSH 连接拒绝**：确保虚拟机已安装 `openssh-server` 并处于运行状态。
* **Cron 任务不执行**：检查 `monitor.sh` 的绝对路径是否正确，并确认是否有执行权限。
