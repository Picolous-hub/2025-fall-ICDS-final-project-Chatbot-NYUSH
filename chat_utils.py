import socket
import time
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa, padding
from cryptography.hazmat.primitives import hashes
import base64

# --- 配置 ---
CHAT_IP = '127.0.0.1' 
CHAT_PORT = 1112
SERVER = (CHAT_IP, CHAT_PORT)

menu = "\n++++ Chatbot Commands ++++\n \
        <Any Text>: Chat with AI directly\n \
        draw <prompt>: Generate an image (e.g., draw a cat)\n \
        who: List online users\n \
        c <peer>: Connect to peer\n \
        g: Join Pictionary game\n \
        q: Quit\n\n"

# --- 状态常量 ---
S_OFFLINE   = 0
S_CONNECTED = 1
S_LOGGEDIN  = 2
S_CHATTING  = 3
S_PLAYING   = 4 

SIZE_SPEC = 5
CHAT_WAIT = 0.2

# --- 动作常量 ---
A_SCORE_LOGIN    = "score_login"
A_DRAW_UPDATE    = "draw_update"
A_GUESS_SUBMIT   = "guess_submit"
A_SCORE_REPORT   = "score_report"
A_SCORE_UPDATE   = "score_update"
A_AI_CHAT        = "ai_chat"   # AI 聊天
A_AI_IMAGE       = "ai_image"  # [NEW] AI 画图

# --- 游戏广播常量 ---
B_GAME_START     = "game_start"
B_DRAW_BROADCAST = "draw_update"
B_GAME_SCORE     = "game_score"

def mysend(s, msg):
    msg = ('0' * SIZE_SPEC + str(len(msg)))[-SIZE_SPEC:] + str(msg)
    msg = msg.encode()
    total_sent = 0
    while total_sent < len(msg) :
        sent = s.send(msg[total_sent:])
        if sent==0:
            print('server disconnected')
            break
        total_sent += sent

def myrecv(s):
    size = ''
    while len(size) < SIZE_SPEC:
        text = s.recv(SIZE_SPEC - len(size)).decode()
        if not text:
            print('disconnected')
            return('')
        size += text
    size = int(size)
    msg = ''
    while len(msg) < size:
        text = s.recv(size-len(msg)).decode()
        if text == b'':
            print('disconnected')
            break
        msg += text
    return (msg)

def text_proc(text, user):
    ctime = time.strftime('%d.%m.%y,%H:%M', time.localtime())
    return('(' + ctime + ') ' + user + ' : ' + text) 

def print_state(state):
    print('*** State:', state)

# --- RSA Encryption Utils ---
def generate_rsa_keys():
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_key = private_key.public_key()
    return public_key, private_key

def serialize_public_key(pubkey):
    pem = pubkey.public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo
    )
    return pem

def deserialize_public_key(pem_bytes):
    pubkey = serialization.load_pem_public_key(pem_bytes)
    return pubkey

def rsa_decrypt(cipher_bytes, private_key):
    try:
        plain_bytes = private_key.decrypt(
            cipher_bytes,
            padding.OAEP(
                mgf=padding.MGF1(algorithm=hashes.SHA256()),
                algorithm=hashes.SHA256(),
                label=None
            )
        )
        return plain_bytes
    except Exception as e:
        print(f"Decryption error: {e}")
        return b"[Decryption Failed]"

def rsa_encrypt(plain_text, public_key):
    return public_key.encrypt(
        plain_text,
        padding.OAEP(
            mgf=padding.MGF1(algorithm=hashes.SHA256()),
            algorithm=hashes.SHA256(),
            label=None
        )
    )