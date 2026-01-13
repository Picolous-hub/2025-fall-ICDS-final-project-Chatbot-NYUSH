import time
import socket
import select
import sys
import string
import indexer
import json
import pickle as pkl
from chat_utils import *
import chat_group as grp
import random
import threading
import urllib.parse

# ==============================================================================
# 配置区域
# ==============================================================================
DEEPSEEK_API_KEY = "sk-908e02a0b83c4c07b774c25b0e80bf9a" # 请替换为您的真实密钥
DEEPSEEK_BASE_URL = "https://api.deepseek.com"

try:
    from openai import OpenAI
    ai_client = OpenAI(api_key=DEEPSEEK_API_KEY, base_url=DEEPSEEK_BASE_URL)
    AI_ENABLED = True
    print("[System] DeepSeek AI initialized.")
except:
    AI_ENABLED = False
    print("[System Warning] OpenAI lib not found or init failed. AI Chat disabled.")

# ==============================================================================
# PictionaryManager Class
# ==============================================================================
class PictionaryManager:
    def __init__(self, server_instance):
        self.server = server_instance
        self.game_clients = {} 
        self.scores = {}       
        self.words = ["APPLE", "BANANA", "COMPUTER", "KEYBOARD", "HOUSE", "AIRPLANE", "ELEPHANT", "CAT", "DOG", "SUN", "RAINBOW", "PIZZA", "GUITAR"]
        self.current_word = None
        self.drawer = None
        self.is_game_running = False
        self.last_drawer = None 
        # 新增：记录回合开始时间
        self.round_start_time = 0

    def player_login(self, name, sock):
        if name not in self.game_clients:
            self.game_clients[name] = sock
            if name not in self.scores:
                self.scores[name] = 0
            
            mysend(sock, json.dumps({"action": A_SCORE_LOGIN, "status": "success", "me": name}))
            self.server.handle_score_update() # 登录时刷新排行榜

            if not self.is_game_running and len(self.game_clients) >= 2:
                self.start_new_round()
        else:
            mysend(sock, json.dumps({"action": A_SCORE_LOGIN, "status": "duplicate", "me": name}))
            
    def player_logout(self, name):
        if name in self.game_clients:
            del self.game_clients[name]
            self.server.handle_score_update()
            if self.drawer == name:
                self.end_current_round(force=True)
            
    def start_new_round(self):
        if len(self.game_clients) < 2:
            self.is_game_running = False
            return
        
        eligible_drawers = [name for name in self.game_clients if name != self.last_drawer]
        if not eligible_drawers:
            eligible_drawers = list(self.game_clients.keys())
        
        self.drawer = random.choice(eligible_drawers)
        self.last_drawer = self.drawer
        self.current_word = random.choice(self.words)
        self.is_game_running = True
        
        # 记录开始时间
        self.round_start_time = time.time()
        print(f"[Pictionary] New Round: Drawer: {self.drawer}, Word: {self.current_word}")

        for name, sock in self.game_clients.items():
            msg = {
                "action": B_GAME_START,
                "drawer": self.drawer,
                "word_len": len(self.current_word),
                "is_drawer": (name == self.drawer),
                "word": self.current_word if name == self.drawer else "___",
                "duration": 60 
            }
            mysend(sock, json.dumps(msg))
            
        chat_msg = {
            "action": B_GAME_START,
            "drawer": self.drawer,
            "word_len": len(self.current_word)
        }
        self.server.broadcast_to_all_chat_clients(json.dumps(chat_msg))
        
    def end_current_round(self, force=False):
        self.is_game_running = False
        self.drawer = None
        self.current_word = None

    def broadcast_game_msg(self, msg):
        msg_str = json.dumps(msg)
        for sock in self.game_clients.values():
            mysend(sock, msg_str)

# ==============================================================================
# Server Class
# ==============================================================================
class Server:
    def __init__(self):
        self.init_server()
        self.logged_name2sock = {}  
        self.logged_sock2name = {}  
        self.new_clients = []       
        self.group = grp.Group()
        self.index = indexer.Index("server_log") 
        self.pictionary_manager = PictionaryManager(self) 

    def init_server(self):
        self.server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.server.bind(SERVER)
        self.server.listen(5)
        self.all_sockets = [self.server]

    def new_client(self, sock):
        self.new_clients.append(sock)
        self.all_sockets.append(sock)

    def logout(self, sock):
        if sock in self.logged_sock2name:
            name = self.logged_sock2name[sock]
            del self.logged_name2sock[name]
            del self.logged_sock2name[sock]
            self.group.leave(name)
            if sock in self.all_sockets: self.all_sockets.remove(sock)
            mysend(sock, json.dumps({"action": "disconnect"})) 
            self.handle_who(sock) 
            return

        game_client_name = None
        for name, game_sock in list(self.pictionary_manager.game_clients.items()):
            if game_sock == sock:
                game_client_name = name
                break
        if game_client_name:
            self.pictionary_manager.player_logout(game_client_name)
            if sock in self.all_sockets: self.all_sockets.remove(sock)
            return

        if sock in self.new_clients:
            self.new_clients.remove(sock)
            if sock in self.all_sockets: self.all_sockets.remove(sock)
            return
            
        if sock in self.all_sockets: self.all_sockets.remove(sock)
        try: sock.close()
        except: pass

    def login(self, sock):
        try:
            data = myrecv(sock)
            if not data: self.logout(sock); return
            msg = json.loads(data)
            action = msg.get("action")
        except:
            self.logout(sock); return

        if action == "login":
            name = msg.get("name")
            if name in self.logged_name2sock:
                mysend(sock, json.dumps({"action": "login", "status": "duplicate"}))
            else: 
                self.logged_name2sock[name] = sock
                self.logged_sock2name[sock] = name
                if sock in self.new_clients: self.new_clients.remove(sock)
                self.group.join(name)
                # 初始化分数为0
                if name not in self.pictionary_manager.scores:
                    self.pictionary_manager.scores[name] = 0
                
                mysend(sock, json.dumps({
                    "action": "login", "status": "success", "me": name, 
                    "user_list": self.group.get_user_status(), 
                    "leaderboard": self.pictionary_manager.scores
                }))
                self.handle_who(sock) 

        elif action == A_SCORE_LOGIN: 
            name = msg.get("from")
            if name in self.pictionary_manager.game_clients:
                 mysend(sock, json.dumps({"action": A_SCORE_LOGIN, "status": "duplicate"}))
                 return
            self.pictionary_manager.player_login(name, sock)
            if sock in self.new_clients: self.new_clients.remove(sock)
            
        else:
            self.logout(sock)

    def handle_who(self, from_sock):
        msg = json.dumps({"action": "who", "results": self.group.get_user_status(), "leaderboard": self.pictionary_manager.scores})
        self.broadcast_to_all_chat_clients(msg)
        
    def handle_score_update(self):
        # 广播给所有聊天客户端，用于更新 GUI 的 Leaderboard
        msg = json.dumps({"action": A_SCORE_UPDATE, "leaderboard": self.pictionary_manager.scores})
        self.broadcast_to_all_chat_clients(msg)
        
    def broadcast_to_all_chat_clients(self, msg):
        for sock in list(self.logged_name2sock.values()):
            try: mysend(sock, msg)
            except: pass

    def handle_msg(self, from_sock):
        if from_sock in self.logged_sock2name.keys():
            self._handle_chat_client_msg(from_sock, self.logged_sock2name[from_sock])
        else:
            self._handle_game_client_msg(from_sock)

    def _handle_chat_client_msg(self, from_sock, name):
        data = myrecv(from_sock)
        if len(data) > 0:
            try:
                msg = json.loads(data)
                action = msg.get("action")
                
                if action == "exchange_key":
                    target = msg.get("target")
                    if target in self.logged_name2sock: mysend(self.logged_name2sock[target], data)
                
                elif action == "connect":
                    mysend(from_sock, json.dumps({"action": "connect", "status": "fail", "reason": "Use 'c <name>'"}))
                
                elif action == "disconnect":
                    self.group.disconnect(name)
                    mysend(from_sock, json.dumps({"action": "disconnect", "status": "success"}))
                    self.handle_who(from_sock)
                
                elif action == "text":
                    self._handle_text_action(from_sock, name, msg)

                elif action == "ai_chat":
                    prompt = msg.get("message", "")
                    print(f"User {name} -> AI: {prompt}")
                    def run_ai(p, s):
                        reply = "AI disabled."
                        if AI_ENABLED:
                            try:
                                res = ai_client.chat.completions.create(
                                    model="deepseek-chat",
                                    messages=[{"role": "user", "content": p}], stream=False)
                                reply = res.choices[0].message.content
                            except Exception as e: reply = f"AI Error: {e}"
                        try: mysend(s, json.dumps({"action": "ai_chat", "from": "DeepSeek", "message": reply}))
                        except: pass
                    threading.Thread(target=run_ai, args=(prompt, from_sock)).start()
                
                elif action == "ai_image":
                    prompt = msg.get("prompt", "")
                    print(f"User {name} -> Image: {prompt}")
                    def run_img(p, s):
                        encoded = urllib.parse.quote(p)
                        # 【核心修改】扩大 seed 值的范围，确保随机性，避免重复图片
                        seed = random.randint(0, 1000000000)
                        url = f"https://image.pollinations.ai/prompt/{encoded}?seed={seed}&nodelay=true"
                        try: mysend(s, json.dumps({"action": "ai_image", "from": "AI Painter", "message": url}))
                        except: pass
                    threading.Thread(target=run_img, args=(prompt, from_sock)).start()

                elif action == "time":
                    mysend(from_sock, json.dumps({"action": "time", "results": time.strftime('%H:%M', time.localtime())}))
                elif action == "who":
                    self.handle_who(from_sock)
                elif action == "q":
                    self.logout(from_sock)
                elif action == "l": 
                    self.handle_score_update()
                elif action == "search":
                    res = self.index.search(msg.get("term"))
                    mysend(from_sock, json.dumps({"action": "search", "results": res}))

            except: self.logout(from_sock)
        else: self.logout(from_sock)

    def _handle_game_client_msg(self, from_sock):
        name = None
        for n, sock in self.pictionary_manager.game_clients.items():
            if sock == from_sock:
                name = n
                break
        
        if not name: self.logout(from_sock); return
            
        data = myrecv(from_sock)
        if len(data) > 0:
            try:
                msg = json.loads(data)
                action = msg.get("action")

                if action == A_DRAW_UPDATE:
                    self.pictionary_manager.broadcast_game_msg(msg)
                    
                elif action == A_GUESS_SUBMIT:
                    guess = msg.get("guess", "").upper().strip()
                    target = self.pictionary_manager.current_word
                    
                    # 猜对了
                    if target and guess == target:
                        # 1. 计算时间分
                        elapsed = time.time() - self.pictionary_manager.round_start_time
                        remaining = max(0, 60 - int(elapsed))
                        
                        # 2. 积分规则: 猜对者得剩余时间分(最少1分)，画画者得一半
                        guesser_score = max(1, remaining)
                        drawer_score = int(guesser_score / 2)
                        
                        self.pictionary_manager.scores[name] += guesser_score
                        drawer_name = self.pictionary_manager.drawer
                        if drawer_name in self.pictionary_manager.scores:
                            self.pictionary_manager.scores[drawer_name] += drawer_score
                        
                        # 3. 广播结果
                        score_msg = {
                            "action": B_GAME_SCORE,
                            "guesser": name,
                            "drawer": drawer_name,
                            "word": target,
                            "score_added": guesser_score,
                            "leaderboard": self.pictionary_manager.scores
                        }
                        self.pictionary_manager.broadcast_game_msg(score_msg)
                        self.broadcast_to_all_chat_clients(json.dumps(score_msg))
                        
                        # 4. 立即更新 GUI 排行榜
                        self.handle_score_update()
                        
                        # 5. 开始新一轮
                        self.pictionary_manager.start_new_round()
                    
                    # 猜错了 - 广播给所有人(除了正确答案，其他都显示)
                    else:
                        chat_msg = {
                            "action": "text",
                            "from": name,
                            "message": f"[Guess] {msg.get('guess')}"
                        }
                        self.pictionary_manager.broadcast_game_msg(chat_msg)

                elif action == "q":
                    self.logout(from_sock)

            except Exception as e:
                print(f"Game Msg Error: {e}")
                self.logout(from_sock)
        else: self.logout(from_sock)

    def _handle_text_action(self, from_sock, name, msg):
        self.index.add_msg(name, msg.get("message"))
        peers = self.group.list_me(name)
        if name in peers: peers.remove(name)
        for p in peers:
            if p in self.logged_name2sock:
                mysend(self.logged_name2sock[p], json.dumps({"action":"exchange", "from":name, "message":msg.get("message")}))

    def run(self):
        print('Server running...')
        while 1:
            read, _, _ = select.select(self.all_sockets, [], [])
            if self.server in read:
                s, _ = self.server.accept()
                self.new_client(s)
                read.remove(self.server)
            for c in self.new_clients[:]:
                if c in read: self.login(c); read.remove(c)
            for s in read:
                if s in self.all_sockets: self.handle_msg(s)

if __name__ == '__main__':
    Server().run()