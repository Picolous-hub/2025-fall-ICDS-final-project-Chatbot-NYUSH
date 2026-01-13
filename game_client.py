import tkinter as tk
from tkinter import messagebox
import socket
import json
import threading
from chat_utils import *

# 配置
SERVER_HOST = '127.0.0.1'
SERVER_PORT = 1112

class PictionaryClient:
    def __init__(self, name):
        self.name = name
        self.server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.is_drawer = False
        self.running = True
        self.last_x = None
        self.last_y = None
        
        self.timer_job = None 
        self.time_left = 60

        try:
            self.server_socket.connect((SERVER_HOST, SERVER_PORT))
            login_msg = json.dumps({"action": "score_login", "from": self.name})
            mysend(self.server_socket, login_msg)
        except Exception as e:
            print(f"Failed to connect: {e}")
            return

        self.setup_gui()
        
        self.recv_thread = threading.Thread(target=self.receive_loop)
        self.recv_thread.daemon = True
        self.recv_thread.start()
        
        self.root.mainloop()

    def setup_gui(self):
        self.root = tk.Tk()
        self.root.title(f"Pictionary - Player: {self.name}")
        self.root.geometry("600x550")

        self.info_frame = tk.Frame(self.root, pady=10)
        self.info_frame.pack(fill=tk.X)
        
        self.prompt_label = tk.Label(self.info_frame, text="Waiting for game start...", font=("Arial", 16, "bold"), fg="blue")
        self.prompt_label.pack()
        
        self.timer_label = tk.Label(self.info_frame, text="Time: --", font=("Arial", 14, "bold"), fg="red")
        self.timer_label.pack()

        self.canvas = tk.Canvas(self.root, bg="white", width=580, height=350, cursor="cross")
        self.canvas.pack(pady=10)
        
        self.canvas.bind("<Button-1>", self.on_button_down)
        self.canvas.bind("<B1-Motion>", self.on_mouse_drag)
        self.canvas.bind("<ButtonRelease-1>", self.on_button_up)

        self.bottom_frame = tk.Frame(self.root, pady=5)
        self.bottom_frame.pack(fill=tk.X, padx=10)
        
        self.entry_var = tk.StringVar()
        self.entry = tk.Entry(self.bottom_frame, textvariable=self.entry_var, font=("Arial", 14))
        self.entry.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.entry.bind("<Return>", self.send_guess)
        
        self.send_btn = tk.Button(self.bottom_frame, text="Send Guess", command=self.send_guess, font=("Arial", 10, "bold"))
        self.send_btn.pack(side=tk.RIGHT, padx=5)
        
        self.chat_display = tk.Text(self.root, height=6, state='disabled', font=("Arial", 10))
        self.chat_display.pack(fill=tk.X, padx=10, pady=5)

        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

    def on_close(self):
        self.running = False
        if self.timer_job:
            try: self.root.after_cancel(self.timer_job)
            except: pass
        try:
            mysend(self.server_socket, json.dumps({"action": "q"}))
            self.server_socket.close()
        except:
            pass
        self.root.destroy()

    def on_button_down(self, event):
        if self.is_drawer:
            self.last_x = event.x
            self.last_y = event.y

    def on_mouse_drag(self, event):
        if self.is_drawer and self.last_x:
            self.canvas.create_line(self.last_x, self.last_y, event.x, event.y, fill="black", width=2, capstyle=tk.ROUND)
            msg = {"action": "draw_update", "x1": self.last_x, "y1": self.last_y, "x2": event.x, "y2": event.y}
            try: mysend(self.server_socket, json.dumps(msg))
            except: pass
            self.last_x = event.x
            self.last_y = event.y

    def on_button_up(self, event):
        self.last_x = None
        self.last_y = None

    def draw_remote_line(self, x1, y1, x2, y2):
        self.canvas.create_line(x1, y1, x2, y2, fill="black", width=2, capstyle=tk.ROUND)

    def send_guess(self, event=None):
        text = self.entry_var.get().strip()
        if not text: return
        if self.is_drawer:
            self.display_msg("[System] Drawer cannot guess!")
            self.entry_var.set("")
            return
        msg = {"action": "guess_submit", "guess": text}
        try:
            mysend(self.server_socket, json.dumps(msg))
            self.display_msg(f"[Me]: {text}") 
        except Exception as e:
            self.display_msg(f"[Error] Failed: {e}")
        self.entry_var.set("")

    def display_msg(self, msg):
        self.chat_display.config(state='normal')
        self.chat_display.insert(tk.END, msg + "\n")
        self.chat_display.see(tk.END)
        self.chat_display.config(state='disabled')

    def clear_canvas(self):
        self.canvas.delete("all")

    # === 倒计时逻辑 ===
    def start_countdown(self, seconds):
        if self.timer_job:
            try: self.root.after_cancel(self.timer_job)
            except: pass
        
        self.time_left = seconds
        self.update_timer()

    def update_timer(self):
        if self.time_left > 0:
            self.timer_label.config(text=f"Time: {self.time_left}s")
            self.time_left -= 1
            self.timer_job = self.root.after(1000, self.update_timer)
        else:
            self.timer_label.config(text="Time's Up!")

    def receive_loop(self):
        while self.running:
            try:
                data = myrecv(self.server_socket)
                if not data: break
                msg = json.loads(data)
                self.root.after(0, lambda: self.handle_message(msg))
            except Exception as e:
                break

    def handle_message(self, msg):
        action = msg.get("action")
        
        if action == "score_login":
            if msg["status"] == "success":
                self.display_msg(f"[System] Joined game as {self.name}")

        elif action == "game_start": 
            self.clear_canvas()
            self.is_drawer = msg.get("is_drawer", False)
            word = msg.get("word")
            duration = int(msg.get("duration", 60)) # 确保转为 int
            
            self.start_countdown(duration)

            if self.is_drawer:
                self.prompt_label.config(text=f"YOU DRAW: {word}", fg="red")
                self.entry.config(state='disabled')     
                self.send_btn.config(state='disabled')
                self.display_msg(f"== DRAW: {word} ==")
            else:
                self.prompt_label.config(text=f"GUESS: {word}", fg="green") 
                self.entry.config(state='normal')       
                self.send_btn.config(state='normal')
                self.display_msg(f"== GUESS! ({msg.get('word_len')} letters) ==")

        elif action == "draw_update":
            if not self.is_drawer:
                self.draw_remote_line(msg["x1"], msg["y1"], msg["x2"], msg["y2"])
                
        elif action == "game_score": 
            winner = msg.get("guesser")
            answer = msg.get("word")
            add_score = msg.get("score_added", 0)
            self.display_msg(f"🎉 {winner} guessed '{answer}' (+{add_score} pts)!")
            self.prompt_label.config(text=f"Winner: {winner} ({answer})")
            
            if self.timer_job:
                try: self.root.after_cancel(self.timer_job)
                except: pass
            self.timer_label.config(text="Round Over")
            
        elif action == "text":
            sender = msg.get("from", "Unknown")
            text = msg.get("message", "")
            self.display_msg(f"{sender}: {text}")

if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1:
        name = sys.argv[1]
    else:
        name = "Player1"
    PictionaryClient(name)