import psutil
import time
import json
import os
import socket
from datetime import datetime

# ===== 配置 =====
INTERVAL = 5  # 采集周期（秒）
LOG_DIR = "./logs"

# ===== 初始化 =====
hostname = socket.gethostname() # 获取主机名
last_net = None # 上一次的网络流量数据，用于计算速度


# ===== 采集函数 =====
def get_cpu():
    return psutil.cpu_percent(interval=1) # 监控CPU使用率，interval=1表示采集1秒内的平均值


def get_memory():
    return psutil.virtual_memory().percent # 监控内存使用率


def get_disk():
    return psutil.disk_usage('/').percent # 监控根分区的使用率


def get_net_speed(interval): # 监控网络流量速度，单位为字节/秒
    global last_net

    curr = psutil.net_io_counters() # 获取当前的网络流量数据

    if last_net is None:
        last_net = curr
        time.sleep(interval)
        curr = psutil.net_io_counters()

    in_speed = (curr.bytes_recv - last_net.bytes_recv) / interval 
    out_speed = (curr.bytes_sent - last_net.bytes_sent) / interval 

    last_net = curr

    return in_speed, out_speed


# ===== 日志函数 =====
def write_log(data):
    os.makedirs(LOG_DIR, exist_ok=True)

    filename = os.path.join(
        LOG_DIR,
        f"monitor-{datetime.now().strftime('%Y-%m-%d')}.log"
    )

    with open(filename, "a") as f:
        f.write(json.dumps(data) + "\n")


# ===== 主逻辑 =====
def collect():
    net_in, net_out = get_net_speed(INTERVAL)

    return {
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "host": hostname,
        "cpu": get_cpu(),
        "memory": get_memory(),
        "disk": get_disk(),
        "net_in": net_in,  # 输入字节 B/s
        "net_out": net_out  # 输出字节 B/s
    }


def main():
    print("监控开始运行...")

    while True:
        data = collect()
        print(data)
        write_log(data)
        time.sleep(INTERVAL)


if __name__ == "__main__":
    main()