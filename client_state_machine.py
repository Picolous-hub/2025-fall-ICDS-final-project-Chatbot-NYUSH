from chat_utils import (
    S_OFFLINE, S_CONNECTED, S_LOGGEDIN, S_CHATTING, S_PLAYING,
    A_SCORE_LOGIN, A_DRAW_UPDATE, A_GUESS_SUBMIT,
    A_SCORE_REPORT, A_SCORE_UPDATE, A_AI_CHAT, A_AI_IMAGE,
    B_GAME_START, B_DRAW_BROADCAST, B_GAME_SCORE,
    mysend, myrecv, menu, print_state,
    generate_rsa_keys, serialize_public_key, deserialize_public_key,
    rsa_decrypt, rsa_encrypt, text_proc
)
import json
import base64
import time

class ClientSM:
    def __init__(self, s):
        self.state = S_OFFLINE
        self.peer = ''
        self.me = ''
        self.out_msg = ''
        self.s = s
        
        # RSA Keys
        self.rsa_public_key, self.rsa_private_key = generate_rsa_keys()
        self.rsa_public_key_str = serialize_public_key(self.rsa_public_key).decode()
        self.peer_public_key = None
        self.key_exchanged = False
        self.sent_pubkey = False

        self.drawer = None              
        self.current_word = None        
        
        # === 数据容器 ===
        self.user_list_data = {} 
        self.leaderboard_data = {}  # 排行榜数据存储在这里

        # === 最近聊天记录，用于 /summary & /keywords & sentiment ===
        self.recent_msgs = []       # 存 "name: text"
        self.MAX_RECENT = 50        # 只保留最近 50 条

    # ---------------- 基本状态操作 ----------------
    def set_state(self, state): 
        self.state = state

    def get_state(self): 
        return self.state

    def set_myname(self, name): 
        self.me = name

    def get_myname(self): 
        return self.me

    # ---------------- 工具函数：聊天记录 & NLP ----------------
    def _store_chat_message(self, text):
        """缓存一条聊天内容，例如 'Alice: hello'"""
        self.recent_msgs.append(text)
        if len(self.recent_msgs) > self.MAX_RECENT:
            self.recent_msgs.pop(0)

    def _tokenize(self, text):
        """非常简单的分词：小写 + 去标点 + 按空格切"""
        text = text.lower()
        for ch in ",.!?;:'\"()[]{}":
            text = text.replace(ch, " ")
        return [w for w in text.split() if len(w) >= 3]

    def _get_top_keywords(self, top_k=5):
        """Return a list of top keywords based on simple frequency."""
        if not self.recent_msgs:
            return []

        stopwords = {
            "the", "and", "you", "for", "with", "this", "that",
            "are", "have", "has", "but", "not", "your", "just",
            "was", "were", "from", "they", "them", "our", "can",
            "will", "would", "could", "should", "about", "here",
            "what", "when", "where", "how", "why", "who"
        }

        freq = {}
        for line in self.recent_msgs:
            # line 形如 "Alice: hello everyone"
            parts = line.split(":", 1)
            text = parts[1] if len(parts) == 2 else line
            for w in self._tokenize(text):
                if w in stopwords:
                    continue
                freq[w] = freq.get(w, 0) + 1

        if not freq:
            return []

        sorted_words = sorted(freq.items(), key=lambda x: x[1], reverse=True)
        top_words = [w for w, c in sorted_words[:top_k]]
        return top_words

    def _extract_keywords(self, top_k=5):
        """Format keywords for /keywords command."""
        top_words = self._get_top_keywords(top_k=top_k)
        if not top_words:
            return "[Keywords] No clear key topics in recent chat."
        return "[Keywords] " + ", ".join(top_words)

    def _build_summary(self):
        """Return a brief natural-language summary of recent chat."""
        if not self.recent_msgs:
            return "[Summary] No recent messages."

        # 统计每个人发了多少条
        user_count = {}
        for line in self.recent_msgs:
            if ":" in line:
                name, _ = line.split(":", 1)
                name = name.strip()
                user_count[name] = user_count.get(name, 0) + 1

        total = len(self.recent_msgs)
        users = list(user_count.keys())

        # 构造参与者描述
        if not users:
            users_part = "the conversation"
        elif len(users) == 1:
            users_part = f"{users[0]}'s messages"
        elif len(users) == 2:
            users_part = f"chat between {users[0]} and {users[1]}"
        else:
            users_part = "chat among " + ", ".join(users)

        # 话题部分：用 top keywords 当作 topics
        top_words = self._get_top_keywords(top_k=3)
        if top_words:
            topics_part = "The main topics were: " + ", ".join(top_words) + "."
        else:
            topics_part = "There were no very clear repeated topics."

        summary = (
            f"[Summary] Recently, there were {total} messages in {users_part}. "
            f"{topics_part}"
        )
        return summary

    def _sentiment_emoji(self, label):
        mapping = {
            "positive": "😊",
            "neutral": "😐",
            "negative": "😡",
        }
        return mapping.get(label, "😐")

    def _analyze_sentiment(self, text):
        """非常简单的基于词表的情感分析"""
        positives = {
            "good", "great", "awesome", "nice", "happy", "love",
            "fun", "cool", "amazing", "excellent", "interesting"
        }
        negatives = {
            "bad", "sad", "angry", "hate", "terrible", "awful",
            "boring", "worst", "annoying", "upset"
        }

        words = self._tokenize(text)
        pos = sum(1 for w in words if w in positives)
        neg = sum(1 for w in words if w in negatives)

        if pos > neg:
            return "positive"
        elif neg > pos:
            return "negative"
        else:
            return "neutral"

    # ---------------- 连接 / 断开 ----------------
    def connect_to(self, peer):
        msg = json.dumps({"action": "connect", "target": peer})
        mysend(self.s, msg)
        
        response_raw = myrecv(self.s)
        try:
            response = json.loads(response_raw)
        except json.JSONDecodeError:
            self.out_msg += "[System] Invalid response from server.\n"
            return
        
        if response.get("status") == "success":
            self.peer = peer
            self.state = S_CHATTING
            self.out_msg += 'You are connected with ' + self.peer + '\n'
            self.sent_pubkey = True
            key_msg = json.dumps({
                "action": "send_public_key",
                "key": self.rsa_public_key_str,
                "target": self.peer,
                "from": self.me
            })
            mysend(self.s, key_msg)
            self.out_msg += "[System] Exchanging public keys...\n"
        else:
            self.out_msg += response.get("reason", "Connection failed.") + '\n'
            
    def disconnect(self):
        msg = json.dumps({"action": "disconnect"})
        mysend(self.s, msg)
        self.out_msg += 'You are disconnected from ' + self.peer + '\n'
        self.peer = ''
        self.state = S_LOGGEDIN
        self.peer_public_key = None
        self.key_exchanged = False
        self.sent_pubkey = False

    # ---------------- 处理用户输入 ----------------
    def proc_by_user(self, user_input):
        self.out_msg = '' 
        user_input = user_input.strip()
        
        # ---------- 已登录状态 ----------
        if self.state == S_LOGGEDIN:
            if user_input == 'q':
                self.state = S_OFFLINE
                msg = json.dumps({"action": "logout"})
                mysend(self.s, msg)
                self.out_msg += "Logging out..."
            
            elif user_input == 'who':
                msg = json.dumps({"action": "who"})
                mysend(self.s, msg)
                
            elif user_input.startswith('c '):
                peer = user_input[2:].strip()
                if not peer:
                    self.out_msg += "[System] Usage: c <peer_name>\n"
                elif peer == self.me:
                    self.out_msg += "[System] Cannot chat with yourself!\n"
                else:
                    self.connect_to(peer)
                    
            elif user_input.startswith('?'):
                term = user_input[1:].strip()
                msg = json.dumps({"action": "search", "term": term})
                mysend(self.s, msg)
            
            elif user_input == 'time':
                msg = json.dumps({"action": "time"})
                mysend(self.s, msg)

            elif user_input == 'l': 
                msg = json.dumps({"action": "list_leaderboard"})
                mysend(self.s, msg)

            # --- 本地 summary / keywords ---
            elif user_input in ("/summary", "summary"):
                summary = self._build_summary()
                self.out_msg += summary + "\n"

            elif user_input in ("/keywords", "keywords"):
                keywords = self._extract_keywords()
                self.out_msg += keywords + "\n"

            # --- 默认：AI 聊天 / 画图 ---
            elif user_input:
                # 智能识别：是画图还是AI聊天
                if user_input.lower().startswith("draw ") or user_input.lower().startswith("img "):
                    prompt = user_input.split(' ', 1)[1]
                    msg = json.dumps({"action": "ai_image", "prompt": prompt})
                    mysend(self.s, msg)
                    self.out_msg += f"[Me -> AI Painter]: {prompt}\n"
                    # 记录到本地历史
                    self._store_chat_message(f"{self.me}: {prompt}")
                else:
                    msg = json.dumps({"action": "ai_chat", "message": user_input})
                    mysend(self.s, msg)
                    self.out_msg += f"[Me]: {user_input}\n"
                    # 记录到本地历史 + 情感分析
                    self._store_chat_message(f"{self.me}: {user_input}")
                    sentiment = self._analyze_sentiment(user_input)
                    emo = self._sentiment_emoji(sentiment)
                    self.out_msg += f"{emo} Sentiment: {sentiment.capitalize()}\n"

        # ---------- 正在和某个 peer 聊天 ----------
        elif self.state == S_CHATTING:
            if user_input == 'q':
                self.disconnect()

            # 支持在 CHATTING 状态下也用 /summary / /keywords
            elif user_input in ("/summary", "summary"):
                summary = self._build_summary()
                self.out_msg += summary + "\n"

            elif user_input in ("/keywords", "keywords"):
                keywords = self._extract_keywords()
                self.out_msg += keywords + "\n"

            elif user_input.startswith('p ') and self.peer_public_key:
                msg = user_input[2:]
                enc = base64.b64encode(rsa_encrypt(msg.encode(), self.peer_public_key)).decode()
                mysend(self.s, json.dumps({"action":"exchange", "message":enc, "encrypted":True}))
                self.out_msg += f"[{self.me}] (encrypted): {msg}\n"
                # 记录 & 情感分析
                self._store_chat_message(f"{self.me}: {msg}")
                sentiment = self._analyze_sentiment(msg)
                emo = self._sentiment_emoji(sentiment)
                self.out_msg += f"{emo} Sentiment: {sentiment.capitalize()}\n"

            elif user_input:
                mysend(self.s, json.dumps({"action":"exchange", "message":user_input}))
                self.out_msg += text_proc(user_input, self.me) + '\n'
                # 记录 & 情感分析
                self._store_chat_message(f"{self.me}: {user_input}")
                sentiment = self._analyze_sentiment(user_input)
                emo = self._sentiment_emoji(sentiment)
                self.out_msg += f"{emo} Sentiment: {sentiment.capitalize()}\n"
        
        return self.out_msg

    # ---------------- 处理服务器消息 ----------------
    def proc_server_msg(self, msg):
        self.out_msg = ''
        try:
            peer_msg = json.loads(msg)
            action = peer_msg.get("action", "")
            
            # --- 登录成功 & 状态更新 ---
            if "status" in peer_msg:
                if peer_msg["status"] == "success" and self.state == S_CONNECTED:
                    self.state = S_LOGGEDIN
                    self.out_msg += "[System] Login successful!\n"
                    # 登录时如果有排行榜 / 用户列表，也要保存
                    if "leaderboard" in peer_msg:
                        self.leaderboard_data = peer_msg["leaderboard"]
                    if "user_list" in peer_msg:
                        self.user_list_data = peer_msg["user_list"]
                        
                elif peer_msg["status"] == "user_list":
                    self.user_list_data = peer_msg.get("users", {}) 
                    
                elif peer_msg["status"] == "failure":
                    self.out_msg += "[System Error] " + peer_msg.get("reason", "Unknown.") + "\n"

            # --- 公钥交换 ---
            elif action == "send_public_key":
                peer_key_str = peer_msg.get("key")
                if peer_key_str:
                    self.peer_public_key = deserialize_public_key(peer_key_str.encode())
                    self.key_exchanged = True
                    self.out_msg += "[System] Secure connection established.\n"

            # --- 聊天消息 ---
            elif action == "exchange":
                sender = peer_msg.get("from", "Unknown")
                if peer_msg.get("encrypted"):
                    try:
                        encrypted_b64 = peer_msg.get("message", "")
                        encrypted_bytes = base64.b64decode(encrypted_b64)
                        decrypted_msg = rsa_decrypt(encrypted_bytes, self.rsa_private_key).decode()
                        self.out_msg += f"[ENCRYPTED] [{sender}] {decrypted_msg}\n"
                        # 记录 & 情感分析
                        self._store_chat_message(f"{sender}: {decrypted_msg}")
                        sentiment = self._analyze_sentiment(decrypted_msg)
                        emo = self._sentiment_emoji(sentiment)
                        self.out_msg += f"{emo} Sentiment: {sentiment.capitalize()}\n"
                    except:
                        self.out_msg += f"[System Error] Decryption failed from {sender}\n"
                else:
                    text = peer_msg.get("message", "")
                    self.out_msg += text_proc(text, sender) + "\n"
                    # 记录 & 情感分析
                    self._store_chat_message(f"{sender}: {text}")
                    sentiment = self._analyze_sentiment(text)
                    emo = self._sentiment_emoji(sentiment)
                    self.out_msg += f"{emo} Sentiment: {sentiment.capitalize()}\n"
            
            # --- AI ---
            elif action == "ai_chat":
                bot_name = peer_msg.get("from", "AI")
                text = peer_msg.get("message", "")
                self.out_msg += f"🤖 [{bot_name}]: {text}\n"
                # 记录到历史（summary/keywords 用），情感可选
                self._store_chat_message(f"{bot_name}: {text}")

            elif action == "ai_image":
                url = peer_msg.get("message", "")
                self.out_msg += f">>>IMAGE<<<{url}" 

            # --- 系统通知 ---
            elif action == "disconnect_notify":
                peer_name = peer_msg.get("from", "Peer")
                self.out_msg += f"[System] {peer_name} disconnected.\n"
                self.peer = ''
                self.state = S_LOGGEDIN
                self.peer_public_key = None
                self.key_exchanged = False

            elif action == "time":
                time_str = peer_msg.get("results", "")
                self.out_msg += "[System] Time: " + time_str + "\n"
            
            # --- WHO 命令 ---
            elif action == "who":
                # 服务器发来: {"action":"who", "results":{...}, "leaderboard":{...}}
                self.user_list_data = peer_msg.get("results", "")
                self.leaderboard_data = peer_msg.get("leaderboard", {}) 
                self.out_msg += "++++ Users & Scores Updated ++++\n"
            
            elif action == "search":
                results = peer_msg.get("results", "No results.")
                self.out_msg += "++++ Search Results ++++\n" + str(results) + "\n"

            # --- 排行榜 / 计分更新 ---
            elif action == "list_leaderboard" or action == A_SCORE_UPDATE:
                self.leaderboard_data = peer_msg.get("leaderboard", {}) 
                # 不需要在聊天框打印 "Leaderboard updated"，GUI会自动刷新
                
            elif action == A_SCORE_REPORT:
                self.leaderboard_data = peer_msg.get("leaderboard", {}) 
                self.out_msg += "🏆 [Game Finished]\n"

            # --- 游戏广播 ---
            elif action == B_GAME_START:
                drawer = peer_msg.get("drawer", "?")
                self.out_msg += f"📢 [GAME] New Round! Drawer: {drawer}.\n"
                
            elif action == B_GAME_SCORE:
                winner = peer_msg.get("guesser", "?")
                word = peer_msg.get("word", "?")
                score = peer_msg.get("score_added", 0)
                self.out_msg += f"📢 [GAME] {winner} got it! Word: {word} (+{score})\n"
                # 同时更新排行榜数据
                if "leaderboard" in peer_msg:
                    self.leaderboard_data = peer_msg["leaderboard"]

            else:
                msg_text = peer_msg.get("message")
                if msg_text:
                    self.out_msg += f"[System] {msg_text}\n"

        except Exception as e:
            self.out_msg += f"[System Error] {e}\n"

        return self.out_msg
