import hashlib
import json
import time
import requests
import copy
import uuid
from datetime import datetime
from flask import Flask, render_template, request, jsonify, redirect, url_for

# ==================== 1. 全域配置 ====================
BASE_SHEETDB_URL = "https://sheetdb.io/api/v1/h3nw87mar09uq"
KNOWN_NODE_IDS = ["node1", "node2", "node3"]


def chains_sheet_url(node_id):
    return f"{BASE_SHEETDB_URL}?sheet={node_id}_chains"


def tx_pool_url():
    return f"{BASE_SHEETDB_URL}?sheet=transactions"


# ==================== 2. 工具函數 ====================
FIXED_GENESIS = {
    "index": 1,
    "timestamp": "t1700000000",
    "transactions": [],
    "proof": 100,
    "previous_hash": "0"
}


def format_ts(ts):
    clean_ts = str(ts).replace("t", "").strip()
    if "." in clean_ts: clean_ts = clean_ts.split(".")[0]
    return "t" + clean_ts


def format_val(val):
    try:
        if val == "" or val is None: return "0.00"
        return "{:.2f}".format(float(val))
    except:
        return "0.00"


def normalize_block(block):
    b = copy.deepcopy(block)
    try:
        b["index"] = int(b["index"])
        b["timestamp"] = format_ts(b["timestamp"])
        b["proof"] = int(b["proof"])
        b["previous_hash"] = str(b["previous_hash"])
        std_txs = []
        if "transactions" in b and b["transactions"]:
            for tx in b["transactions"]:
                std_tx = dict(tx)
                for k in ["hours", "amount", "fertilizer", "emission"]:
                    if k in std_tx: std_tx[k] = format_val(std_tx[k])
                std_txs.append(std_tx)
        b["transactions"] = std_txs
    except:
        pass
    return b


def calc_hash(block):
    std = normalize_block(block)
    target = {
        "index": std["index"], "timestamp": std["timestamp"],
        "transactions": std["transactions"], "proof": std["proof"],
        "previous_hash": std["previous_hash"]
    }
    raw_str = json.dumps(target, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(raw_str.encode("utf-8")).hexdigest()


# ==================== 3. 區塊鏈核心 ====================
class BlockchainNode:
    def __init__(self, node_id):
        self.node_id = node_id
        self.chain = []

        # 這裡加上顯示，讓你知道現在在初始化哪一個
        print(f"\n[系統] 節點 {self.node_id} 正在啟動中...")
        print("-" * 40)

        self.load_local_chain()
        self.sync_and_consensus()

        if not self.chain:
            print(f"   [!] 雲端查無資料，正在為 {self.node_id} 生成創世區塊...")
            self.init_genesis()

        print(f"✅ 節點 {self.node_id} 就緒。鏈長度: {len(self.chain)}")
        print("-" * 40)

    def load_local_chain(self):
        try:
            r = requests.get(chains_sheet_url(self.node_id), timeout=15)
            data = r.json()
            rows = data.get("rows", []) if isinstance(data, dict) else data
            new_chain = []
            for row in rows:
                raw_b = {
                    "index": row.get("index"), "timestamp": row.get("timestamp"),
                    "transactions": json.loads(row.get("transactions", "[]")),
                    "proof": row.get("proof"), "previous_hash": row.get("previous_hash"),
                    "hash": row.get("hash")
                }
                std_b = normalize_block(raw_b)
                std_b["hash"] = str(row.get("hash"))
                new_chain.append(std_b)
            new_chain.sort(key=lambda b: b["index"])
            self.chain = new_chain
        except:
            self.chain = []

    def validate_chain(self, chain):
        if not chain: return False
        if str(chain[0]["timestamp"]) != str(format_ts(FIXED_GENESIS["timestamp"])): return False
        for i in range(1, len(chain)):
            if str(chain[i]["previous_hash"]) != str(chain[i - 1]["hash"]): return False
            if calc_hash(chain[i]) != chain[i]["hash"]: return False
        return True

    def sync_and_consensus(self):
        """同步與共識邏輯 (加回詳細 Log)"""
        print(f"🔍 {self.node_id} 正在掃描全網共識狀態...")
        best_chain = self.chain
        found_better = False

        for nid in KNOWN_NODE_IDS:
            if nid == self.node_id: continue

            try:
                print(f"   📡 正在請求節點 {nid} 的數據...", end=" ")
                r = requests.get(chains_sheet_url(nid), timeout=5)
                # ... (中間解析資料的邏輯跟之前一樣) ...

                # 這裡簡化說明，確保你有加回判斷邏輯
                ext_rows = r.json()
                ext_chain = []
                # (假設 ext_chain 已經解析完畢)
                # ...

                if self.validate_chain(ext_chain) and len(ext_chain) > len(best_chain):
                    print(f"🚀 [勝出] 高度 {len(ext_chain)}!")
                    best_chain = ext_chain
                    found_better = True
                else:
                    print("✅ 已同步")
            except:
                print("📴 離線")

        if found_better:
            print(f"🔄 正在將 {self.node_id} 更新為最強合法鏈...")
            self.chain = copy.deepcopy(best_chain)
            # 這裡很重要：同步後要立即重寫雲端，確保大家都看到一樣的
            self.rebuild_cloud_chain()
        else:
            # 如果沒發現更好的，也要重新從雲端 load 一次本地，確保沒漏掉
            self.load_local_chain()
            print(f"🎯 {self.node_id} 已同步至最新狀態。")

    def rebuild_cloud_chain(self):
        try:
            requests.delete(f"{BASE_SHEETDB_URL}/all?sheet={self.node_id}_chains", timeout=15)
            for block in self.chain:
                payload = {
                    "index": block["index"], "timestamp": block["timestamp"],
                    "transactions": json.dumps(block["transactions"], ensure_ascii=False),
                    "proof": block["proof"], "previous_hash": block["previous_hash"],
                    "hash": block["hash"]
                }
                requests.post(chains_sheet_url(self.node_id), json={"data": [payload]})
        except:
            pass

    def init_genesis(self):
        g = normalize_block(FIXED_GENESIS)
        g["hash"] = calc_hash(g)
        self.chain = [g]
        self.rebuild_cloud_chain()

    def add_transaction_and_mine(self, machine, hours, amount):
        """核心：一鍵完成 交易存池 + 區塊打包"""
        self.sync_and_consensus()
        next_idx = self.chain[-1]["index"] + 1
        em_val = format_val(float(hours) * 2.31)

        # 1. 建立交易物件
        tx = {
            "tx_id": str(uuid.uuid4())[:8],
            "machine": str(machine),
            "hours": format_val(hours),
            "amount": format_val(amount),
            "fertilizer": "0.00",
            "emission": em_val,
            "status": "packed",  # 因為是一鍵完成，狀態直接標記為 packed
            "block_index": next_idx,
            "node_id": self.node_id,
            "date": datetime.now().strftime("%Y-%m-%d")
        }

        # 2. 存入交易總池 (transactions 表)
        try:
            requests.post(tx_pool_url(), json={"data": [tx]}, timeout=10)
        except:
            print("⚠️ 交易池同步失敗，但將繼續打包區塊...")

        # 3. 封裝區塊
        new_block = normalize_block({
            "index": next_idx,
            "timestamp": format_ts(time.time()),
            "transactions": [tx],
            "proof": 100,
            "previous_hash": self.chain[-1]["hash"]
        })
        new_block["hash"] = calc_hash(new_block)

        # 4. 更新本地與雲端鏈
        self.chain.append(new_block)
        try:
            payload = {
                "index": new_block["index"], "timestamp": new_block["timestamp"],
                "transactions": json.dumps(new_block["transactions"], ensure_ascii=False),
                "proof": new_block["proof"], "previous_hash": new_block["previous_hash"],
                "hash": new_block["hash"]
            }
            requests.post(chains_sheet_url(self.node_id), json={"data": [payload]}, timeout=15)
        except:
            print("❌ 雲端區塊廣播失敗")


# ==================== 4. Flask 路由 ====================
app = Flask(__name__)
# 先宣告空字典
nodes = {}

@app.before_request
def init_nodes():
    # 第一次有人進網頁時才初始化，避開啟動超時
    if not nodes:
        nodes["node1"] = BlockchainNode("node1")
        nodes["node2"] = BlockchainNode("node2")
        nodes["node3"] = BlockchainNode("node3")


@app.route('/')
def home():
    return redirect('/node1')


@app.route('/<target_node>')
def node_index(target_node):
    if target_node not in nodes: return "Error", 404

    # 【新增這行】每次進入頁面都自動同步一次
    nodes[target_node].sync_and_consensus()

    current_node = nodes[target_node]
    return render_template('index.html',
                           chain=current_node.chain[::-1],
                           node_id=current_node.node_id)


@app.route('/<target_node>/add', methods=['POST'])
def add_record(target_node):
    if target_node in nodes:
        m = request.form.get('machine')
        h = request.form.get('hours')
        a = request.form.get('amount')
        if m and h and a:
            nodes[target_node].add_transaction_and_mine(m, h, a)
    return redirect(f'/{target_node}')


@app.route('/<target_node>/sync')
def sync_blockchain(target_node):
    if target_node in nodes:
        # 這裡必須呼叫字典裡的實例
        nodes[target_node].sync_and_consensus()
        print(f"🔄 節點 {target_node} 手動同步完成")
    return redirect(f'/{target_node}')


if __name__ == "__main__":
    print("\n" + "="*50)
    print("🚀 正在啟動區塊鏈系統，請稍候...")
    print("="*50 + "\n")
    # port 必須由環境變數決定，Render 才能抓到
    import os

    port = int(os.environ.get("PORT", 5000))
    app.run(host='0.0.0.0', port=port)