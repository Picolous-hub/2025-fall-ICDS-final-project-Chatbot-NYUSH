"""
chat_gui_client.py

Graphical User Interface (GUI) entry point for the chat application.
It establishes the socket connection, initializes the Client State Machine (ClientSM),
and runs the main GUI loop.
"""

import socket
import sys
import json
import time
import argparse
import threading
from tkinter import messagebox

# 导入核心模块
from chat_utils import SERVER, CHAT_IP, mysend, myrecv, S_CONNECTED # 确保所有常量和函数已导入
from client_state_machine import ClientSM # 核心逻辑
from GUI import GUI # 导入你的 GUI 类

class GUIClient:
    def __init__(self, name):
        """初始化客户端、socket和状态机，并实例化GUI。"""
        self.name = name
        self.s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sm = None
        self.gui = None

        # 1. 尝试连接服务器
        try:
            self.s.connect(SERVER)
            print(f"Connected to chat server at {CHAT_IP}:{SERVER[1]}.")
        except ConnectionRefusedError:
            print("Connection refused. Make sure the chat server is running.")
            messagebox.showerror("连接错误", "无法连接到服务器。请确保 chat_server.py 正在运行。")
            sys.exit(1)
        except Exception as e:
            print(f"An error occurred during connection: {e}")
            messagebox.showerror("连接错误", f"连接时发生未知错误: {e}")
            sys.exit(1)

        # 2. 初始化状态机
        self.sm = ClientSM(self.s)
        self.sm.set_myname(self.name)
        self.sm.set_state(S_CONNECTED)
        
        # 3. 发送初始登录请求
        # 注意：GUI.py 的 login 方法会处理这个，但为了稳健性，可以先发一次。
        login_msg = json.dumps({"action": "login", "name": self.name})
        mysend(self.s, login_msg)
        print("Sending initial login request...")
        
        # 4. 实例化 GUI
        # GUI 的 send 参数应连接到 sm.proc_by_user 来处理用户输入的命令和消息。
        # GUI 的 recv 参数是 socket 的接收函数。
        self.gui = GUI(
            send=self.sm.proc_by_user,    # 将用户输入交给状态机处理
            recv=lambda: myrecv(self.s),  # 接收函数
            sm=self.sm,                   # 状态机实例
            s=self.s                      # 原始 socket
        )

    def run(self):
        """运行 GUI 的主循环，它会启动自己的接收线程。"""
        self.gui.run()


# ======================================================================
# Main execution block
# ======================================================================
if __name__ == "__main__":
    
    parser = argparse.ArgumentParser(description='Graphical Chat Client')
    # 强制用户输入用户名
    parser.add_argument('name', type=str, help='Your nickname for the chat/game.')
    
    args = parser.parse_args()

    # 1. 创建客户端实例 (此时已完成连接和状态机初始化)
    client = GUIClient(args.name)

    # 2. 启动 GUI 主循环
    client.run()