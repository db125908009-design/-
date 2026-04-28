import paramiko
import json
import os
import time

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




#节点探测、时延丢包抖动、网卡流量、CPU使用率、磁盘使用率
#后端服务、两两之间的流量、mysql分别建表填充数据
#抓取或上报、推荐上报