import threading
import select
from tkinter import *
from tkinter import font, ttk, messagebox
import json
import socket
import time
import sys
import os 
import subprocess 
from chat_utils import *
from client_state_machine import ClientSM
from PIL import Image, ImageTk
import requests
from io import BytesIO

# === NYU Theme Colors ===
NYU_PURPLE = "#57068c"
NYU_DEEP   = "#330662"
NYU_LIGHT  = "#8900e1"
BG_COLOR   = "#FFFFFF"
TEXT_BLACK = "#000000"
TEXT_WHITE = "#FFFFFF"

class GUI:
    def __init__(self, send, recv, sm, s):
        self.Window = Tk()
        self.Window.withdraw()
        self.Window.title("NYU Chat & Game System")
        self.Window.configure(bg=BG_COLOR)
        
        self.send = send
        self.recv = recv
        self.sm = sm
        self.socket = s
        self.name = ""
        self.images_cache = [] 

        self.Window.protocol("WM_DELETE_WINDOW", self.on_closing)
        self.running = True
        self.receive_thread = threading.Thread(target=self.receive)
        self.receive_thread.daemon = True

    def login(self):
        self.login_window = Toplevel()
        self.login_window.title("NYU Login")
        self.login_window.geometry("350x220")
        self.login_window.configure(bg=NYU_PURPLE)
        self.login_window.resizable(False, False)
        
        screen_width = self.login_window.winfo_screenwidth()
        screen_height = self.login_window.winfo_screenheight()
        x = (screen_width/2) - (350/2)
        y = (screen_height/2) - (220/2)
        self.login_window.geometry('%dx%d+%d+%d' % (350, 220, x, y))

        Label(self.login_window, text="NYU CHAT", font=("Helvetica", 20, "bold"), 
              bg=NYU_PURPLE, fg="white").pack(pady=(30, 10))
        Label(self.login_window, text="Enter your NetID/Name:", font=("Helvetica", 10), 
              bg=NYU_PURPLE, fg="#DDDDDD").pack(pady=5)
        
        self.entry_name = Entry(self.login_window, font=("Helvetica", 12), 
                                bg="white", fg="black", bd=0, relief=FLAT)
        self.entry_name.pack(pady=5, ipady=5, ipadx=5, padx=40, fill=X)
        self.entry_name.bind("<Return>", lambda x: self.go_ahead(self.entry_name.get()))
        self.entry_name.focus()
        
        btn = Button(self.login_window, text="CONNECT", font=("Helvetica", 11, "bold"), 
                     bg="white", fg=NYU_PURPLE, activebackground="#DDDDDD", bd=0,
                     command=lambda: self.go_ahead(self.entry_name.get()))
        btn.pack(pady=20, ipadx=30, ipady=3)
        self.Window.wait_window(self.login_window)

    def go_ahead(self, name):
        if len(name) > 0:
            msg = json.dumps({"action": "login", "name": name})
            mysend(self.socket, msg)
            self.name = name
            self.login_window.destroy()

    def setup_main_window(self):
        self.Window.deiconify()
        self.Window.geometry("1100x750")
        
        # Left Frame
        left_frame = Frame(self.Window, bg=BG_COLOR)
        left_frame.pack(side=LEFT, fill=BOTH, expand=True)
        
        header_frame = Frame(left_frame, bg=NYU_PURPLE, height=50)
        header_frame.pack(fill=X)
        header_frame.pack_propagate(False)
        Label(header_frame, text=f"Welcome, {self.name}", font=("Segoe UI", 14, "bold"), 
              bg=NYU_PURPLE, fg="white", padx=15).pack(side=LEFT, fill=Y)
        
        self.textCons = Text(left_frame, bg=BG_COLOR, fg=TEXT_BLACK, font=("Segoe UI", 11), 
                             bd=0, padx=15, pady=15, wrap=WORD)
        self.textCons.pack(fill=BOTH, expand=True)
        
        self.textCons.tag_config("me", foreground=NYU_PURPLE, font=("Segoe UI", 11, "bold"))
        self.textCons.tag_config("system", foreground="#E06C75")
        self.textCons.tag_config("peer", foreground="#333333")
        
        scrollbar = Scrollbar(self.textCons, command=self.textCons.yview)
        scrollbar.place(relx=1, rely=0, relheight=1, anchor='ne')
        self.textCons.config(yscrollcommand=scrollbar.set)
        self.textCons.config(state=DISABLED)
        
        input_frame = Frame(left_frame, bg="#F0F0F0", height=60)
        input_frame.pack(fill=X)
        input_frame.pack_propagate(False)
        
        self.entryMsg = Entry(input_frame, bg="white", fg="black", font=("Segoe UI", 12), bd=1, relief=SOLID)
        self.entryMsg.pack(side=LEFT, fill=BOTH, expand=True, padx=15, pady=10)
        self.entryMsg.bind("<Return>", lambda x: self.send_entry_msg())
        
        send_btn = Button(input_frame, text="SEND", font=("Segoe UI", 10, "bold"), 
                          bg=NYU_PURPLE, fg="white", activebackground=NYU_LIGHT,
                          bd=0, width=10, command=self.send_entry_msg)
        send_btn.pack(side=RIGHT, fill=Y, padx=(0, 15), pady=10)

        # Right Frame
        right_frame = Frame(self.Window, bg=NYU_DEEP, width=280)
        right_frame.pack(side=RIGHT, fill=Y)
        right_frame.pack_propagate(False) 

        Label(right_frame, text="NYU ICDS", font=("Times New Roman", 18, "bold"), 
              bg=NYU_DEEP, fg="white", pady=20).pack(fill=X)

        Label(right_frame, text="ONLINE USERS", font=("Segoe UI", 10, "bold"), 
              bg=NYU_DEEP, fg="#AAAAAA", anchor="w", padx=20).pack(fill=X)
        
        self.user_list_box = Text(right_frame, bg=NYU_DEEP, fg="white", 
                                  font=("Segoe UI", 11), bd=0, height=8, padx=20, cursor="arrow")
        self.user_list_box.pack(fill=X)
        self.user_list_box.config(state=DISABLED)
        
        Frame(right_frame, bg="#555555", height=1).pack(fill=X, pady=10, padx=20)

        Label(right_frame, text="LEADERBOARD", font=("Segoe UI", 10, "bold"), 
              bg=NYU_DEEP, fg="#E5C07B", anchor="w", padx=20).pack(fill=X)
        
        self.leaderboard_box = Text(right_frame, bg=NYU_DEEP, fg="#E5C07B", 
                                    font=("Consolas", 11), bd=0, height=10, padx=20, cursor="arrow")
        self.leaderboard_box.pack(fill=BOTH, expand=True)
        self.leaderboard_box.config(state=DISABLED)

        game_btn = Button(right_frame, text="🎨 Join Pictionary", font=("Segoe UI", 12, "bold"),
                          bg="white", fg=NYU_PURPLE, activebackground="#DDDDDD", bd=0, cursor="hand2",
                          command=self.start_game_client)
        game_btn.pack(side=BOTTOM, fill=X, padx=20, pady=30, ipady=10)

    def send_entry_msg(self):
        msg = self.entryMsg.get()
        self.entryMsg.delete(0, END)
        if not msg.strip(): return
        self.sm.proc_by_user(msg)

    def receive(self):
        while self.running:
            try:
                msg = self.recv()
                if msg:
                    self.sm.proc_server_msg(msg)
                else:
                    print("Disconnected from server.")
                    break
            except Exception:
                break
        if self.running: self.on_closing()

    def update_gui_from_sm(self):
        if not self.running: return

        # Update Chat
        if len(self.sm.out_msg) > 0:
            content = self.sm.out_msg
            self.sm.out_msg = "" 

            if ">>>IMAGE<<<" in content:
                # 使用 split(">>>IMAGE<<<", 1) 仅分割一次
                parts = content.split(">>>IMAGE<<<", 1)
                
                # 处理图片标记之前的内容（例如用户的 "[Me -> AI Painter]: prompt\n"）
                pre_content = parts[0].strip()
                if pre_content:
                    if pre_content.startswith("[Me]"):
                        # 处理 proc_by_user 中添加的 "[Me -> AI Painter]: prompt\n"
                        self.insert_text(pre_content + "\n", "me") 
                    else:
                        self.insert_text(pre_content + "\n", "system")
                        
                # 处理图片 URL
                url = parts[1].strip()
                if url:
                    self.insert_text("🎨 AI Painter Response:\n", "system")
                    self.insert_text("⬇️ Downloading Image (Timeout: 60s)...\n", "system")
                    threading.Thread(target=self.download_and_show_image, args=(url,)).start()
                
            # 原有的文本消息处理逻辑
            else:
                tag = "peer"
                if content.startswith("[Me]"):
                    # 处理用户自己发出的普通聊天消息
                    content = content.replace("[Me]:", "").strip()
                    self.insert_text("Me:\n" + content + "\n", "me")
                elif "[System]" in content:
                    self.insert_text(content, "system")
                else:
                    self.insert_text(content, "peer")

        # Update Users
        if self.sm.user_list_data:
            self.update_text_widget(self.user_list_box, str(self.sm.user_list_data))

        # Update Leaderboard
        if self.sm.leaderboard_data:
            lb_str = ""
            sorted_scores = sorted(self.sm.leaderboard_data.items(), key=lambda x: x[1], reverse=True)
            for idx, (player, score) in enumerate(sorted_scores):
                lb_str += f"{idx+1}. {player:<10} {score}\n"
            self.update_text_widget(self.leaderboard_box, lb_str)
        else:
            self.update_text_widget(self.leaderboard_box, "No scores yet.")

        self.Window.after(100, self.update_gui_from_sm)

    def insert_text(self, text, tag="peer"):
        self.textCons.config(state=NORMAL)
        self.textCons.insert(END, text, tag)
        self.textCons.config(state=DISABLED)
        self.textCons.see(END)

    def update_text_widget(self, widget, content):
        widget.config(state=NORMAL)
        widget.delete(1.0, END)
        widget.insert(END, content)
        widget.config(state=DISABLED)

    def download_and_show_image(self, url):
        try:
            headers = {'User-Agent': 'Mozilla/5.0', 'Cache-Control': 'no-cache'}
            # 【主要修改】：将 timeout 从 20 增加到 60 秒
            response = requests.get(url, headers=headers, timeout=120)
            if response.status_code == 200:
                self.Window.after(0, lambda: self.render_image(response.content))
            else:
                self.Window.after(0, lambda: self.insert_text(f"[Error] DL Fail: {response.status_code}\n", "system"))
        except Exception as e:
            # 优化异常捕获逻辑
            self.Window.after(0, lambda err=e: self.insert_text(f"[Error] {str(err)}\n", "system"))

    def render_image(self, img_data):
        try:
            pil_image = Image.open(BytesIO(img_data))
            base_width = 400
            w_percent = (base_width / float(pil_image.size[0]))
            h_size = int((float(pil_image.size[1]) * float(w_percent)))
            pil_image = pil_image.resize((base_width, h_size), Image.Resampling.LANCZOS)
            photo = ImageTk.PhotoImage(pil_image)
            self.images_cache.append(photo)
            
            self.textCons.config(state=NORMAL)
            self.textCons.insert(END, "\n")
            self.textCons.image_create(END, image=photo)
            self.textCons.insert(END, "\n\n") 
            self.textCons.config(state=DISABLED)
            self.textCons.see(END)
        except Exception as e:
            self.insert_text(f"[Error] Render fail: {e}\n", "system")

    def start_game_client(self):
        game_script = "game_client.py" 
        if not os.path.exists(game_script):
            messagebox.showerror("Error", f"Missing {game_script}!")
            return
        try:
            subprocess.Popen([sys.executable, game_script, self.name])
        except Exception as e:
            messagebox.showerror("Error", str(e))

    def on_closing(self):
        self.running = False
        try: self.sm.proc_by_user("q") 
        except: pass
        self.Window.destroy()
        sys.exit(0)

    def run(self):
        self.login()
        if self.name:
            self.setup_main_window()
            self.receive_thread.start()
            self.Window.after(100, self.update_gui_from_sm)
            self.Window.mainloop()