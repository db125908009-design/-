from flask import Flask, request, jsonify
import mysql.connector
import json
import os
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
# ------------------------------------------

def save_to_local_json(data):
    """按天生成本地 JSON 备份文件"""
    date_str = datetime.now().strftime("%Y-%m-%d")
    file_path = os.path.join(BACKUP_DIR, f"monitor_data_{date_str}.json")
    
    # 使用 a 模式追加写入，每行一个完整的 JSON 对象 (JSON Lines 格式)
    with open(file_path, 'a', encoding='utf-8') as f:
        f.write(json.dumps(data, ensure_ascii=False) + '\n')

def save_to_mysql(data):
    """解析 JSON 并插入 MySQL 对应的表中"""
    conn = mysql.connector.connect(**DB_CONFIG)
    cursor = conn.cursor()
    
    try:
        # 1. 提取并插入基础资源数据
        node_ip = data['source_node']
        res = data['resources']
        
        cursor.execute(
            "INSERT INTO host_metrics (node_ip, cpu_usage, mem_usage, disk_usage) VALUES (%s, %s, %s, %s)",
            (node_ip, res['cpu'], res['mem'], res['disk'])
        )
        
        # 2. 提取并遍历插入网络探测数据
        probes = data.get('network_probes', [])
        for probe in probes:
            cursor.execute(
                "INSERT INTO network_topology (source_node, target_node, latency, packet_loss, jitter) VALUES (%s, %s, %s, %s, %s)",
                (node_ip, probe['target'], probe['latency'], probe['loss'], probe['jitter'])
            )
            
        conn.commit()
    except Exception as e:
        conn.rollback() # 发生错误时回滚事务
        raise e
    finally:
        cursor.close()
        conn.close()

@app.route('/upload', methods=['POST'])
def upload_data():
    """定义接收数据的 API 接口"""
    try:
        data = request.get_json()
        if not data:
            return jsonify({"status": "error", "message": "No JSON data received"}), 400
        
        # 执行双写逻辑
        save_to_local_json(data)
        save_to_mysql(data)
        
        # 终端打印一下日志，方便你调试看效果
        print(f"[{datetime.now().strftime('%H:%M:%S')}] 成功接收并入库来自 {data.get('source_node')} 的数据")
        
        return jsonify({"status": "success", "message": "Data processed successfully"}), 200
        
    except Exception as e:
        print(f"处理出错: {str(e)}")
        return jsonify({"status": "error", "message": str(e)}), 500

if __name__ == '__main__':
    # host='0.0.0.0' 允许局域网内的虚拟机访问该 Windows 物理机
    # port=5000 是开放的端口号
    print("正在启动光网算用协同监控中心接收端...")
    app.run(host='0.0.0.0', port=5000)