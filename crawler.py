import streamlit as st
import pandas as pd
import plotly.express as px
import os
import itertools
import uuid
import json
import requests
import time  # 用于爬虫请求间隔
from datetime import datetime, timedelta
import streamlit.components.v1 as components

# ================= 🎨 页面配置与 UI CSS =================
st.set_page_config(page_title="数据量化终端", layout="wide", page_icon="📊")

st.markdown("""
    <style>
    /* 全局背景与文字 */
    .stApp { background-color: #0A0A0A; color: #E5E5E5; }
    
    /* 卡片容器 */
    div[data-testid="stVerticalBlock"] > div:has(div.custom-card) {
        background-color: #121212; border: 1px solid #262626;
        border-radius: 8px; padding: 20px; margin-bottom: 20px;
    }
    
    /* 标题与标签 */
    h1, h2, h3 { color: #FFFFFF !important; font-family: -apple-system, sans-serif; }
    label { color: #A3A3A3 !important; font-size: 13px !important; }
    
    /* 输入框与选择框 */
    div[data-baseweb="input"] > div, div[data-baseweb="select"] > div, textarea {
        background-color: #1A1A1A !important; border: 1px solid #333 !important; color: #FFF !important;
    }
    
    /* 按钮 */
    .stButton>button {
        border-radius: 6px; border: 1px solid #333; background-color: #1A1A1A;
        color: #FFF; font-weight: 500; transition: all 0.2s;
    }
    .stButton>button:hover { border-color: #22C55E; color: #22C55E; }
    .stButton>button[kind="primary"] { background-color: #22C55E; color: #000; border: none; }
    .stButton>button[kind="primary"]:hover { background-color: #16A34A; color: #FFF; }
    
    /* 侧边栏 */
    [data-testid="stSidebar"] { background-color: #0F0F0F; border-right: 1px solid #262626; }
    
    /* 核心数据大数字 */
    .huge-number { font-size: 42px; font-weight: 800; line-height: 1.2; }
    .profit { color: #22C55E; }
    .loss { color: #EF4444; }
    .text-gray { color: #A3A3A3; font-size: 13px; }
    
    /* 峰值文字样式 */
    .peak-text-pos { color: #22C55E; font-size: 14px; font-weight: bold; margin-top: 5px; }
    .peak-text-neg { color: #EF4444; font-size: 14px; font-weight: bold; margin-top: 5px; }
    </style>
""", unsafe_allow_html=True)

# ================= 🔊 提示音函数 =================
def play_beep_sound():
    js = """
    <script>
    function playSound() {
        var context = new (window.AudioContext || window.webkitAudioContext)();
        var osc = context.createOscillator();
        var gain = context.createGain();
        osc.connect(gain);
        gain.connect(context.destination);
        osc.type = 'sine';
        osc.frequency.setValueAtTime(880, context.currentTime); // 高音提示
        gain.gain.setValueAtTime(0.5, context.currentTime);
        gain.gain.exponentialRampToValueAtTime(0.001, context.currentTime + 0.8);
        osc.start();
        osc.stop(context.currentTime + 0.8);
    }
    playSound();
    </script>
    """
    components.html(js, height=0, width=0)

# ================= 🔄 数据更新配置 =================
LOTTERY_MAP = {
    "香港六合彩": {"code": "HK6", "type": "dpc"},
    "快乐8六合彩": {"code": "KLLHC", "type": "dpc"},
    "宾果六合彩": {"code": "TWBGLHC", "type": "gpc"},
    "加拿大六合彩": {"code": "JNDLHC", "type": "gpc"}
}

def update_latest_data(lottery_name):
    config = LOTTERY_MAP.get(lottery_name)
    if not config: return False, "未知的彩种代码"
    
    file_path = f"data/{lottery_name}.csv"
    if not os.path.exists(file_path):
        return False, "本地数据文件不存在，请先运行全量爬虫脚本建仓。"
        
    df_old = pd.read_csv(file_path, dtype={"期号": str})
    if df_old.empty:
        return False, "本地数据为空，请先运行全量爬虫脚本。"
        
    df_old["开奖日期"] = pd.to_datetime(df_old["开奖日期"], errors='coerce')
    df_old = df_old.dropna(subset=["开奖日期"])
    
    # 找到本地最新的一期日期，并从那天开始补齐
    max_date = df_old["开奖日期"].max().date()
    today = datetime.today().date()
    
    if max_date > today:
        return False, "本地数据日期异常（大于今天），请检查本地 CSV。"
        
    start_date = max_date
    end_date = today
    delta_days = (end_date - start_date).days + 1
    
    all_new_data = []
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Referer": "https://166w2.com/"
    }
    
    # 循环补齐缺失的每一天
    for day_offset in range(delta_days):
        target_date = start_date + timedelta(days=day_offset)
        y, m, d = target_date.strftime("%Y"), target_date.month, target_date.day
        
        if config["type"] == "dpc":
            # 传统彩：按天请求
            url = f"https://data.kai8.us/api/lottery/history_dpc/KAI166/{config['code']}/{y}/{m:02d}/{d:02d}"
            try:
                res = requests.get(url, headers=headers, timeout=5)
                if res.status_code == 200:
                    records = res.json().get("data", {}).get("list", [])
                    for item in records:
                        all_new_data.append({"期号": str(item.get("issue")), "开奖日期": item.get("draw_time"), "开奖号码": item.get("draw_code")})
            except Exception:
                pass
            
        else:
            # 高频彩：按天循环每个小时请求
            for h in range(24):
                url = f"https://data.kai8.us/api/lottery/history_gpc/KAI166/{config['code']}/{y}-{m:02d}-{d:02d}/{h}/30"
                try:
                    res = requests.get(url, headers=headers, timeout=5)
                    if res.status_code == 200:
                        records = res.json().get("data", {}).get("list", [])
                        for item in records:
                            all_new_data.append({"期号": str(item.get("issue")), "开奖日期": item.get("draw_time"), "开奖号码": item.get("draw_code")})
                except Exception:
                    pass
                time.sleep(0.05)

    if not all_new_data:
        return False, f"检查完毕：{start_date} 至 {end_date} 期间接口无数据返回（可能今天还没开奖）。"
        
    df_new = pd.DataFrame(all_new_data)
    df_new["开奖日期"] = pd.to_datetime(df_new["开奖日期"], errors='coerce')
    
    df_all = pd.concat([df_new, df_old]).drop_duplicates(subset=["期号"], keep="first")
    df_all = df_all.sort_values(by=["开奖日期", "期号"], ascending=[True, True])
    
    new_count = len(df_all) - len(df_old)
    latest_issue = df_all.iloc[-1]['期号']
    
    try:
        df_all.to_csv(file_path, index=False, encoding="utf-8-sig")
    except PermissionError:
        return False, f"保存失败：{lottery_name}.csv 正被其他软件（如 Excel）占用！"
        
    if new_count > 0:
        return True, f"补齐成功！扫描了 {start_date} 至 {end_date}，共计新增 {new_count} 期数据。当前最新：{latest_issue}"
    else:
        return True, f"数据已是最新。当前最新：{latest_issue}"

# ================= 💾 本地持久化方案 =================
SCHEMES_FILE = "saved_schemes.json"
def save_schemes():
    with open(SCHEMES_FILE, "w", encoding="utf-8") as f: json.dump(st.session_state.schemes, f, ensure_ascii=False, indent=4)
def load_schemes():
    if os.path.exists(SCHEMES_FILE):
        with open(SCHEMES_FILE, "r", encoding="utf-8") as f: return json.load(f)
    return []

if 'schemes' not in st.session_state: st.session_state.schemes = load_schemes() 
if 'editing_id' not in st.session_state: st.session_state.editing_id = None
if 'calc_triggered' not in st.session_state: st.session_state.calc_triggered = False

# ================= 1. 数据加载 =================
data_dir = "data"
os.makedirs(data_dir, exist_ok=True)
available_lotteries = [f.replace('.csv', '') for f in os.listdir(data_dir) if f.endswith('.csv')]
if not available_lotteries:
    st.error("未找到数据文件！请先运行 crawler.py 爬取数据，或者在 data 文件夹放入 CSV。")
    st.stop()

def parse_draw(row):
    nums = [int(x) for x in str(row["开奖号码"]).replace('"', '').replace("'", "").split(",") if x.strip().isdigit()]
    if len(nums) >= 7: return sorted(nums[:6]), nums[-1]
    return [], 0

# ================= 2. 侧边栏控制台 =================
st.sidebar.markdown("### ⚙️ 全局控制")
st.sidebar.markdown("**📅 快捷时间**")
btn_col1, btn_col2, btn_col3 = st.sidebar.columns(3)
today = datetime.today().date()
yesterday = today - timedelta(days=1)
week_start = today - timedelta(days=today.weekday())

if btn_col1.button("今天", use_container_width=True): st.session_state.date_range = (today, today)
if btn_col2.button("昨天", use_container_width=True): st.session_state.date_range = (yesterday, yesterday)
if btn_col3.button("本周", use_container_width=True): st.session_state.date_range = (week_start, today)

if 'date_range' not in st.session_state: st.session_state.date_range = (today, today)
start_date = st.sidebar.date_input("开始日期", value=st.session_state.date_range[0])
end_date = st.sidebar.date_input("结束日期", value=st.session_state.date_range[1])

st.sidebar.markdown("---")
st.sidebar.markdown("### 📝 方案管理")

# 表单渲染
is_editing = st.session_state.editing_id is not None
edit_scheme = next((s for s in st.session_state.schemes if s['id'] == st.session_state.editing_id), None) if is_editing else None
form_title = "✏️ 修改方案" if is_editing else "➕ 新增方案"

with st.sidebar.expander(form_title, expanded=is_editing):
    if is_editing: st.info(f"正在修改：{edit_scheme['name']}")

    def_name = edit_scheme['name'] if is_editing else f"方案 {len(st.session_state.schemes) + 1}"
    def_group = edit_scheme.get('group_name', '') if is_editing else ""
    def_cat = edit_scheme['category'] if is_editing else "连码复式"
    def_sub = edit_scheme['sub_type'] if is_editing else "3中3"
    def_nums = " ".join(map(str, edit_scheme['numbers'])) if is_editing else "4 5 9 14 17 37 41 42 47"
    def_nums2 = " ".join(map(str, edit_scheme['numbers2'])) if is_editing and edit_scheme.get('numbers2') else ""
    def_pos = edit_scheme['pos_index'] if is_editing else 1
    def_bet = edit_scheme['bet'] if is_editing else 10
    def_rebate = edit_scheme['rebate'] if is_editing else 0.155

    scheme_name = st.text_input("方案名称", value=def_name)
    group_name = st.text_input("📦 所属组合 (可选)", value=def_group, placeholder="比如：544大方案")
    category = st.selectbox("玩法类目", ["连码复式", "连码对碰", "特码类"], index=["连码复式", "连码对碰", "特码类"].index(def_cat))
    
    if is_editing:
        odds_val_1 = float(edit_scheme.get('odds_1') or 700.0)
        odds_val_2 = float(edit_scheme.get('odds_2') or 125.0)
    else:
        odds_val_1, odds_val_2 = 700.0, 125.0

    if category == "特码类":
        sub_cat = st.selectbox("玩法细分", ["特码", "正码特"], index=["特码", "正码特"].index(def_sub) if def_sub in ["特码", "正码特"] else 0)
        pos_index = st.selectbox("指定位置 (1-6正码，7特码)", [1,2,3,4,5,6,7], index=def_pos-1)
        numbers_str = st.text_input("号码池", value=def_nums)
        numbers2_str = ""
        odds_val_1 = st.number_input("手动设置赔率", value=odds_val_1, step=1.0)
        odds_val_2 = None
    elif category == "连码复式":
        sub_cat = st.selectbox("玩法细分", ["3中3", "3中2", "2中2", "特串"], index=["3中3", "3中2", "2中2", "特串"].index(def_sub) if def_sub in ["3中3", "3中2", "2中2", "特串"] else 0)
        numbers_str = st.text_input("号码池", value=def_nums)
        numbers2_str = st.text_input("特码池", value=def_nums2) if sub_cat == "特串" else ""
        if sub_cat == "3中2":
            col1, col2 = st.columns(2)
            with col1: odds_val_1 = st.number_input("中2个赔率", value=odds_val_1, step=1.0)
            with col2: odds_val_2 = st.number_input("中3个赔率", value=odds_val_2, step=1.0)
        else:
            default_odds = 700.0 if sub_cat == "3中3" else (65.8 if sub_cat == "2中2" else 165.0)
            odds_val_1 = st.number_input("手动设置赔率", value=odds_val_1 if is_editing else default_odds, step=1.0)
            odds_val_2 = None
        pos_index = 0
    else: 
        sub_cat = st.selectbox("玩法细分", ["3中3", "3中2", "2中2", "特串"], index=["3中3", "3中2", "2中2", "特串"].index(def_sub) if def_sub in ["3中3", "3中2", "2中2", "特串"] else 0)
        numbers_str = st.text_input("左边号码组 (组A)", value=def_nums)
        numbers2_str = st.text_input("右边号码组 (组B)", value=def_nums2)
        if sub_cat == "3中2":
            col1, col2 = st.columns(2)
            with col1: odds_val_1 = st.number_input("中2个赔率", value=odds_val_1, step=1.0)
            with col2: odds_val_2 = st.number_input("中3个赔率", value=odds_val_2, step=1.0)
        else:
            default_odds = 700.0 if sub_cat == "3中3" else (65.8 if sub_cat == "2中2" else 165.0)
            odds_val_1 = st.number_input("手动设置赔率", value=odds_val_1 if is_editing else default_odds, step=1.0)
            odds_val_2 = None
        pos_index = 0

    bet_amount = st.number_input("单注金额", value=def_bet, step=1)
    rebate = st.number_input("退水比例", value=def_rebate, step=0.005, format="%.3f")

    btn_text = "💾 保存修改" if is_editing else "➕ 添加方案"
    if st.button(btn_text, use_container_width=True, type="primary"):
        try:
            num_pool = [int(x) for x in numbers_str.replace(",", " ").split()]
            num_pool2 = [int(x) for x in numbers2_str.replace(",", " ").split()] if numbers2_str else []
            new_scheme = {
                "id": edit_scheme['id'] if is_editing else str(uuid.uuid4()),
                "name": scheme_name, "group_name": group_name, "category": category, 
                "sub_type": sub_cat, "pos_index": pos_index, "numbers": num_pool, "numbers2": num_pool2, 
                "bet": bet_amount, "rebate": rebate, "odds_1": odds_val_1, "odds_2": odds_val_2, 
                "active": edit_scheme['active'] if is_editing else True
            }
            if is_editing:
                idx = next(i for i, s in enumerate(st.session_state.schemes) if s['id'] == st.session_state.editing_id)
                st.session_state.schemes[idx] = new_scheme
                st.session_state.editing_id = None
            else:
                st.session_state.schemes.append(new_scheme)
            save_schemes()
            st.rerun()
        except: st.error("号码格式有误！")
    if is_editing:
        if st.button("取消修改", use_container_width=True): 
            st.session_state.editing_id = None
            st.rerun()

# 方案列表（组合模式）
active_schemes = []
def render_scheme_row(s):
    c1, c2, c3 = st.columns([3, 1, 1])
    is_active = c1.checkbox(s['name'], value=s['active'], key=f"chk_{s['id']}")
    if is_active != s['active']: s['active'] = is_active; save_schemes()
    if c2.button("改", key=f"e_{s['id']}"): st.session_state.editing_id = s['id']; st.rerun()
    if c3.button("删", key=f"d_{s['id']}"):
        st.session_state.schemes = [x for x in st.session_state.schemes if x['id'] != s['id']]
        save_schemes(); st.rerun()
    if s['active']: active_schemes.append(s)

if st.session_state.schemes:
    with st.sidebar.expander("📁 已保存的方案列表 (点击折叠)", expanded=True):
        groups = {}
        for s in st.session_state.schemes:
            g_name = s.get('group_name', '').strip() or "（未分组）"
            groups.setdefault(g_name, []).append(s)
            
        for g_name, s_list in groups.items():
            if g_name == "（未分组）":
                for s in s_list: render_scheme_row(s)
            else:
                group_active = all(s['active'] for s in s_list)
                new_group_active = st.checkbox(f"📦 {g_name}", value=group_active, key=f"grp_{g_name}")
                if new_group_active != group_active:
                    for s in s_list: s['active'] = new_group_active
                    save_schemes(); st.rerun()
                with st.expander(f"🔽 查看 {g_name} 内的 {len(s_list)} 个方案", expanded=False):
                    for s in s_list: render_scheme_row(s)

# ================= 3. 主界面：控制台 =================
# 显示数据更新的结果信息
if "update_result" in st.session_state:
    status, msg = st.session_state.update_result
    if status == "success": st.success(msg, icon="✅")
    else: st.error(msg, icon="❌")
    del st.session_state.update_result

st.markdown(f"<h1>📊 历史盈亏回测 <span style='font-size:14px;color:#A3A3A3;'>当前时间范围: {start_date} 至 {end_date}</span></h1>", unsafe_allow_html=True)

c_lottery, c_time, c_update, c_btn = st.columns([1.5, 1.5, 1, 1])
with c_lottery:
    selected_lottery = st.selectbox("🎯 目标彩种", available_lotteries)
    csv_file = os.path.join(data_dir, f"{selected_lottery}.csv")
    df_all = pd.read_csv(csv_file, dtype={"期号": str})
    df_all["开奖日期"] = pd.to_datetime(df_all["开奖日期"], errors='coerce')
    df_all["日期_only"] = df_all["开奖日期"].dt.date
    df_all = df_all.dropna(subset=["开奖日期"]).sort_values(by="期号", ascending=True)

with c_time:
    time_filter = st.text_input("🕒 时间过滤(可选)", value="", placeholder="例: 08:20") if ("宾果" in selected_lottery or "加拿大" in selected_lottery) else ""

with c_update:
    st.markdown("<div style='margin-top: 28px;'></div>", unsafe_allow_html=True)
    if st.button("🔄 实时更新数据", use_container_width=True):
        with st.spinner("正在请求接口，补齐历史断层数据..."):
            success, msg = update_latest_data(selected_lottery)
            st.session_state.update_result = ("success" if success else "error", msg)
            st.rerun()

with c_btn:
    st.markdown("<div style='margin-top: 28px;'></div>", unsafe_allow_html=True)
    if st.button("🚀 开始测算", type="primary", use_container_width=True):
        st.session_state.calc_triggered = True
        st.session_state.date_range = (start_date, end_date)

# 第二行：报警阈值设置
st.markdown("<div style='margin-top: 10px; margin-bottom: 10px; color:#A3A3A3; font-size:13px;'>🔔 报警线设置 (当测算结果突破以下峰值时，触发提示音)：</div>", unsafe_allow_html=True)
c_alert1, c_alert2, c_alert3 = st.columns(3)
with c_alert1:
    pos_alert = st.number_input("📈 正峰值报警线 (元) - 止盈", value=10000.0, step=1000.0, help="如果最高累计盈亏 >= 此值，则报警")
with c_alert2:
    neg_alert = st.number_input("📉 负峰值报警线 (元) - 止损", value=-5000.0, step=-1000.0, help="如果最低累计盈亏 <= 此值，则报警 (请填负数)")

# ================= 4. 计算引擎 =================
def calculate_scheme(df, scheme, time_filter=""):
    cat, sub = scheme['category'], scheme['sub_type']
    if cat == "特码类": bet_count = len(scheme['numbers'])
    elif cat == "连码复式":
        n = len(scheme['numbers'])
        if sub in ["3中3", "3中2"]: bet_count = len(list(itertools.combinations(range(n), 3)))
        elif sub == "2中2": bet_count = len(list(itertools.combinations(range(n), 2)))
        else: bet_count = n * len(scheme['numbers2']) if scheme.get('numbers2') else n
    else: 
        L, R = len(scheme['numbers']), len(scheme['numbers2'])
        if sub in ["2中2", "特串"]: bet_count = L * R
        else: bet_count = int(L*(L-1)/2)*R + L*int(R*(R-1)/2)
    actual_cost = bet_count * scheme['bet'] * (1 - scheme['rebate'])

    results = []
    for _, row in df.iterrows():
        if time_filter and time_filter not in row['开奖日期'].strftime('%H:%M'): continue
        draw_normals, draw_special = set(row['正码']), row['特码']
        h2, h3, hn = 0, 0, 0
        
        if cat == "特码类":
            pos_idx = scheme['pos_index'] - 1
            draw_num = row['正码'][pos_idx] if pos_idx < 6 else row['特码']
            if draw_num in scheme['numbers']: hn = scheme['numbers'].count(draw_num)
        elif cat == "连码复式":
            nums = scheme['numbers']
            if sub in ["3中3", "3中2"]:
                for grp in itertools.combinations(nums, 3):
                    match = sum(1 for n in grp if n in draw_normals)
                    if sub == "3中3" and match == 3: hn += 1
                    elif sub == "3中2":
                        if match == 2: h2 += 1
                        elif match == 3: h3 += 1
            elif sub == "2中2":
                for grp in itertools.combinations(nums, 2):
                    if all(n in draw_normals for n in grp): hn += 1
            elif sub == "特串":
                for n in nums:
                    for sp in scheme['numbers2']:
                        if n in draw_normals and sp == draw_special: hn += 1
        elif cat == "连码对碰":
            L_nums, R_nums = scheme['numbers'], scheme['numbers2']
            if sub == "2中2":
                for l in L_nums:
                    for r in R_nums:
                        if l in draw_normals and r in draw_normals: hn += 1
            elif sub == "特串":
                for l in L_nums:
                    for r in R_nums:
                        if (l in draw_normals and r == draw_special) or (l == draw_special and r in draw_normals): hn += 1
            elif sub in ["3中3", "3中2"]:
                for l_pair in itertools.combinations(L_nums, 2):
                    for r in R_nums:
                        match = sum(1 for n in (list(l_pair) + [r]) if n in draw_normals)
                        if sub == "3中3" and match == 3: hn += 1
                        elif sub == "3中2":
                            if match == 2: h2 += 1
                            elif match == 3: h3 += 1
                for l in L_nums:
                    for r_pair in itertools.combinations(R_nums, 2):
                        match = sum(1 for n in ([l] + list(r_pair)) if n in draw_normals)
                        if sub == "3中3" and match == 3: hn += 1
                        elif sub == "3中2":
                            if match == 2: h2 += 1
                            elif match == 3: h3 += 1

        prize = (h2 * scheme['bet'] * scheme['odds_1'] + h3 * scheme['bet'] * scheme['odds_2']) if sub == "3中2" else (hn * scheme['bet'] * scheme['odds_1'])
        pl = prize - actual_cost
        total_hit = h2 + h3 if sub == "3中2" else hn
        results.append({"期号": row['期号'], "开奖日期": row['开奖日期'], "正码": row['正码'], "特码": draw_special, "命中注数": total_hit, "本期盈亏": round(pl, 2)})
        
    res_df = pd.DataFrame(results)
    if not res_df.empty: res_df['累计盈亏'] = res_df['本期盈亏'].cumsum()
    return res_df

# ================= 5. 测算结果展示 =================
if not st.session_state.calc_triggered:
    st.info("👈 请在左侧勾选方案，并点击上方【🚀 开始测算】按钮。")
elif not active_schemes:
    st.warning("请先在左侧勾选至少一个参与测算的方案。")
else:
    df_filtered = df_all[(df_all["日期_only"] >= start_date) & (df_all["日期_only"] <= end_date)].copy()
    if df_filtered.empty:
        st.warning("⚠️ 当前日期范围内本地没有数据！请点击上方【🔄 实时更新数据】抓取数据。")
        st.stop()
        
    df_filtered["正码"], df_filtered["特码"] = zip(*df_filtered.apply(parse_draw, axis=1))
    
    all_res_dfs = []
    for scheme in active_schemes:
        res = calculate_scheme(df_filtered, scheme, time_filter)
        if not res.empty:
            res['方案名称'] = scheme['name']
            all_res_dfs.append(res)
            
    if not all_res_dfs:
        st.warning("当前过滤条件下无数据。")
        st.stop()
        
    combined_df = pd.concat(all_res_dfs)
    merged_pl = combined_df.groupby(['期号', '开奖日期']).agg({'命中注数': 'sum', '本期盈亏': 'sum'}).reset_index()
    merged_pl['累计盈亏'] = merged_pl['本期盈亏'].cumsum()
    total_combined_pl = merged_pl['本期盈亏'].sum()
    
    # 提取正峰值
    peak_value = merged_pl['累计盈亏'].max()
    peak_issue = merged_pl.loc[merged_pl['累计盈亏'].idxmax(), '期号']
    
    # 提取负峰值
    low_peak_value = merged_pl['累计盈亏'].min()
    low_peak_issue = merged_pl.loc[merged_pl['累计盈亏'].idxmin(), '期号']
    
    # 判断是否报警
    alert_pos_triggered = peak_value >= pos_alert
    alert_neg_triggered = low_peak_value <= neg_alert
    
    if alert_pos_triggered or alert_neg_triggered:
        play_beep_sound()
        if alert_pos_triggered and alert_neg_triggered:
            st.error(f"🚨 **极度波动报警！** 触发正峰值线 (最高: ¥{peak_value:,.2f}) 且 触发负峰值线 (最低: ¥{low_peak_value:,.2f})。")
        elif alert_pos_triggered:
            st.success(f"🎉 **止盈报警！** 突破正峰值报警线！最高盈亏达到 ¥{peak_value:,.2f} (设定线: ¥{pos_alert:,.2f})")
        elif alert_neg_triggered:
            st.warning(f"⚠️ **止损报警！** 跌破负峰值报警线！最低盈亏达到 ¥{low_peak_value:,.2f} (设定线: ¥{neg_alert:,.2f})")

    active_groups = set([s.get('group_name','').strip() for s in active_schemes if s.get('group_name','').strip()])
    combined_names = list(active_groups)[0] if active_groups and len(active_groups) == 1 else " + ".join([s['name'] for s in active_schemes])
    st.markdown(f"### 💰 合并总盈亏 ({combined_names})")
    
    c_mid, c_right = st.columns([1, 2])
    with c_mid:
        st.markdown(f"""
        <div class="custom-card" style="border-left: 4px solid {'#22C55E' if total_combined_pl >= 0 else '#EF4444'};">
            <div class="text-gray">所有勾选方案合计盈亏 (元)</div>
            <div class="huge-number {'profit' if total_combined_pl >= 0 else 'loss'}">¥ {total_combined_pl:,.2f}</div>
            <div class="peak-text-pos">📈 最高峰值: ¥ {peak_value:,.2f} <span style="color:#A3A3A3;font-weight:normal;">(第 {peak_issue} 期)</span></div>
            <div class="peak-text-neg">📉 最低峰值: ¥ {low_peak_value:,.2f} <span style="color:#A3A3A3;font-weight:normal;">(第 {low_peak_issue} 期)</span></div>
        </div>
        """, unsafe_allow_html=True)
    
    with c_right:
        fig_combined = px.line(merged_pl, x="期号", y="累计盈亏", markers=True, template="plotly_dark")
        fig_combined.update_layout(plot_bgcolor='rgba(0,0,0,0)', paper_bgcolor='rgba(0,0,0,0)', height=180, margin=dict(l=0, r=0, t=10, b=0), title=dict(text="合并总盈亏走势", font=dict(size=14, color="#A3A3A3")))
        
        fig_combined.add_scatter(x=[peak_issue], y=[peak_value], mode='markers+text', text=[f"最高: {peak_value:,.0f}"], textposition="top center", marker=dict(size=10, color='#22C55E', symbol='star'), textfont=dict(color='#22C55E'))
        fig_combined.add_scatter(x=[low_peak_issue], y=[low_peak_value], mode='markers+text', text=[f"最低: {low_peak_value:,.0f}"], textposition="bottom center", marker=dict(size=10, color='#EF4444', symbol='star'), textfont=dict(color='#EF4444'))
        
        fig_combined.update_traces(selector=dict(type='scatter', mode='lines+markers'), line_color='#38BDF8', line_width=3, marker=dict(size=8, color='#38BDF8'))
        st.plotly_chart(fig_combined, use_container_width=True, key="chart_combined")

    st.markdown("### 📋 合并每日明细记录")
    st.dataframe(merged_pl, use_container_width=True, hide_index=True)
    
    st.markdown("---")
    st.markdown("### 🔍 各方案独立明细")
    
    tabs = st.tabs([s['name'] for s in active_schemes])
    for idx, scheme in enumerate(active_schemes):
        with tabs[idx]:
            res_df = calculate_scheme(df_filtered, scheme, time_filter)
            if res_df.empty:
                st.warning("该时间过滤条件下无数据。")
                continue
            
            total_pl = res_df['本期盈亏'].sum()
            win_periods = len(res_df[res_df['命中注数'] > 0])
            win_rate = (win_periods / len(res_df) * 100) if len(res_df) > 0 else 0
            
            s_peak_value = res_df['累计盈亏'].max()
            s_peak_issue = res_df.loc[res_df['累计盈亏'].idxmax(), '期号']
            s_low_peak_value = res_df['累计盈亏'].min()
            s_low_peak_issue = res_df.loc[res_df['累计盈亏'].idxmin(), '期号']
            
            col_res_left, col_res_right = st.columns([1, 2])
            with col_res_left:
                st.markdown(f"""
                <div class="custom-card" style="border-left: 4px solid {'#22C55E' if total_pl >= 0 else '#EF4444'};">
                    <div class="text-gray">单方案累计盈亏 (元)</div>
                    <div class="huge-number {'profit' if total_pl >= 0 else 'loss'}">¥ {total_pl:,.2f}</div>
                    <div class="peak-text-pos">📈 最高峰值: ¥ {s_peak_value:,.2f} <span style="color:#A3A3A3;font-weight:normal;">(第 {s_peak_issue} 期)</span></div>
                    <div class="peak-text-neg">📉 最低峰值: ¥ {s_low_peak_value:,.2f} <span style="color:#A3A3A3;font-weight:normal;">(第 {s_low_peak_issue} 期)</span></div>
                </div>
                <div class="custom-card">
                    <div class="text-gray">胜率</div>
                    <div class="huge-number" style="color: #FFF;">{win_rate:.1f}%</div>
                    <div class="text-gray" style="margin-top:5px;">命中 {win_periods} / 总 {len(res_df)} 期</div>
                </div>
                """, unsafe_allow_html=True)
            
            with col_res_right:
                fig = px.line(res_df, x="期号", y="累计盈亏", markers=True, template="plotly_dark")
                fig.update_layout(plot_bgcolor='rgba(0,0,0,0)', paper_bgcolor='rgba(0,0,0,0)', height=280, margin=dict(l=0, r=0, t=10, b=0), title=dict(text="单方案盈亏走势", font=dict(size=14, color="#A3A3A3")))
                
                fig.add_scatter(x=[s_peak_issue], y=[s_peak_value], mode='markers+text', text=[f"最高: {s_peak_value:,.0f}"], textposition="top center", marker=dict(size=10, color='#22C55E', symbol='star'), textfont=dict(color='#22C55E'))
                fig.add_scatter(x=[s_low_peak_issue], y=[s_low_peak_value], mode='markers+text', text=[f"最低: {s_low_peak_value:,.0f}"], textposition="bottom center", marker=dict(size=10, color='#EF4444', symbol='star'), textfont=dict(color='#EF4444'))
                
                fig.update_traces(selector=dict(type='scatter', mode='lines+markers'), line_color='#22C55E', line_width=2)
                st.plotly_chart(fig, use_container_width=True, key=f"chart_{scheme['id']}")