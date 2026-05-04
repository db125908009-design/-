from flask import Flask, request, jsonify
import mysql.connector
import json
import os
import time
import threading
import psutil
import subprocess
import re
from datetime import datetime

app = Flask(__name__)

# ---------------- 配置区域 ----------------
DB_CONFIG = {
    'user': 'root',
    'password': '542644', # 替换为你的 MySQL 密码
    'host': '127.0.0.1',
    'database': 'monitor_db'
}

BACKUP_DIR = "data_backup"
if not os.path.exists(BACKUP_DIR):
    os.makedirs(BACKUP_DIR)

# --- Windows 本机监控配置 ---
WINDOWS_IP = "10.25.117.23"  # 替换为 Windows 的实际 IP
TARGET_VMS = ["10.25.117.25", "10.25.117.17"] # 需要探测的虚拟机 IP
# ------------------------------------------

def save_to_local_json(data):
    """按天生成本地 JSON 备份文件"""
    date_str = datetime.now().strftime("%Y-%m-%d")
    file_path = os.path.join(BACKUP_DIR, f"monitor_data_{date_str}.json")
    with open(file_path, 'a', encoding='utf-8') as f:
        f.write(json.dumps(data, ensure_ascii=False) + '\n')

def save_to_mysql(data):
    """解析 JSON 并插入 MySQL"""
    conn = mysql.connector.connect(**DB_CONFIG)
    cursor = conn.cursor()
    try:
        node_ip = data['source_node']
        res = data['resources']
        
        # 1. 基础资源入库
        cursor.execute(
            "INSERT INTO host_metrics (node_ip, cpu_usage, mem_usage, disk_usage) VALUES (%s, %s, %s, %s)",
            (node_ip, res['cpu'], res['mem'], res['disk'])
        )
        
        # 2. 链路探测入库
        for probe in data.get('network_probes', []):
            cursor.execute(
                "INSERT INTO network_topology (source_node, target_node, latency, packet_loss, jitter) VALUES (%s, %s, %s, %s, %s)",
                (node_ip, probe['target'], probe['latency'], probe['loss'], probe['jitter'])
            )
        conn.commit()
    except Exception as e:
        conn.rollback()
        print(f"[{datetime.now().strftime('%H:%M:%S')}] 数据库写入失败: {e}")
    finally:
        cursor.close()
        conn.close()

# ================= Windows 本机采集逻辑 =================
def get_windows_network_stats(target_ip):
    """Windows 下的 ping 探测及抖动计算"""
    cmd = ["ping", "-n", "4", "-w", "2000", target_ip]
    try:
        result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors='ignore')
        output = result.stdout
        
        loss_match = re.search(r'\((\d+)%', output)
        packet_loss = float(loss_match.group(1)) if loss_match else 100.0
        
        times_str = re.findall(r'(?:time|时间)[=<]\s*(\d+)ms', output, re.IGNORECASE)
        times = [float(t) for t in times_str]
        
        if times:
            avg_latency = sum(times) / len(times)
            jitter = sum(abs(times[i] - times[i-1]) for i in range(1, len(times))) / (len(times) - 1) if len(times) > 1 else 0.0
        else:
            avg_latency, jitter = 0.0, 0.0
            
        return {"target": target_ip, "latency": round(avg_latency, 3), "loss": packet_loss, "jitter": round(jitter, 3)}
    except Exception as e:
        return {"target": target_ip, "latency": 0.0, "loss": 100.0, "jitter": 0.0}

def windows_self_monitor_loop():
    """后台循环任务：Windows 每分钟采集自己并直接入库"""
    time.sleep(5) # 稍微延迟启动，等待主程序和数据库连接就绪
    while True:
        try:
            payload = {
                "source_node": WINDOWS_IP,
                "resources": {
                    "cpu": psutil.cpu_percent(interval=1),
                    "mem": psutil.virtual_memory().percent,
                    "disk": psutil.disk_usage('C:\\').percent
                },
                "network_probes": [get_windows_network_stats(ip) for ip in TARGET_VMS]
            }
            # 直接调用本地函数，无需 HTTP POST
            save_to_local_json(payload)
            save_to_mysql(payload)
            print(f"[{datetime.now().strftime('%H:%M:%S')}] Windows 本机 ({WINDOWS_IP}) 数据已直接完成本地 JSON 归档与 MySQL 入库")
        except Exception as e:
            print(f"[{datetime.now().strftime('%H:%M:%S')}] Windows 本机自采集出错: {e}")
            
        # 等待 60 秒后进行下一次采集
        time.sleep(60)

# ================= API 接收逻辑 =================
@app.route('/upload', methods=['POST'])
def upload_data():
    """处理来自虚拟机的 POST 请求"""
    try:
        data = request.get_json()
        if not data:
            return jsonify({"status": "error", "message": "No JSON data received"}), 400
        
        save_to_local_json(data)
        save_to_mysql(data)
        print(f"[{datetime.now().strftime('%H:%M:%S')}] 成功接收并入库来自 {data.get('source_node')} 的数据")
        return jsonify({"status": "success"}), 200
        
    except Exception as e:
        print(f"[{datetime.now().strftime('%H:%M:%S')}] 处理 {request.remote_addr} 数据出错: {str(e)}")
        return jsonify({"status": "error", "message": str(e)}), 500

if __name__ == '__main__':
    # 启动 Windows 自采集后台线程
    monitor_thread = threading.Thread(target=windows_self_monitor_loop, daemon=True)
    monitor_thread.start()
    
    # 启动 Flask 接收端主线程
    print("正在启动光网算用协同监控中心 (含 Windows 本机自采集)...")
    app.run(host='0.0.0.0', port=5000)