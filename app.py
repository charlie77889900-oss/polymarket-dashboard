import requests
import json
import ast
import time
import pandas as pd
from datetime import datetime, timezone
import streamlit as st

# ================= 页面配置 =================
st.set_page_config(
    page_title="Polymarket | 终极量化看板 2.0",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="expanded"
)

# 注入自定义 CSS
st.markdown("""
<style>
.market-card {
    background-color: #1E2026; 
    border-radius: 12px; 
    padding: 16px; 
    margin-bottom: 8px; 
    border: 1px solid #333; 
    transition: all 0.2s ease-in-out;
}
.market-card:hover {
    border-color: #555;
    transform: translateY(-3px);
    box-shadow: 0 4px 12px rgba(0,0,0,0.3);
}
</style>
""", unsafe_allow_html=True)

# ================= 配置、映射与辅助函数 =================
API_URL = "https://gamma-api.polymarket.com/markets"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
}

CATEGORY_MAPPING = {
    "🏛️ 政治 (Politics)":["politics", "elections", "us politics", "trump", "biden", "president", "harris", "senate"],
    "🪙 加密货币 (Crypto)":["crypto", "bitcoin", "ethereum", "solana", "btc", "eth", "defi"],
    "⚽ 体育 (Sports)":["sports", "soccer", "basketball", "nfl", "nba", "tennis", "premier league", "champions"],
    "🍿 流行文化 (Pop Culture)":["pop culture", "entertainment", "movies", "music", "oscars", "grammy", "box office"],
    "💼 商业与经济 (Business/Econ)":["business", "economics", "finance", "fed", "interest rate", "market", "acquisition"],
    "🔬 科学与科技 (Science/Tech)":["science", "technology", "space", "ai", "openai", "spacex", "gpt", "musk"]
}

def parse_list_field(field_data):
    if isinstance(field_data, list): return field_data
    if isinstance(field_data, str):
        try: return json.loads(field_data)
        except:
            try: return ast.literal_eval(field_data)
            except: return []
    return[]

def format_volume(volume):
    if volume >= 1_000_000_000: return f"${volume / 1_000_000_000:.2f}B"
    elif volume >= 1_000_000: return f"${volume / 1_000_000:.2f}M"
    elif volume >= 1_000: return f"${volume / 1_000:.1f}K"
    else: return f"${volume:.0f}"

# ================= 数据抓取逻辑 (增加 search_query 参数) =================
@st.cache_data(ttl=60)
def fetch_filtered_markets(target_count=5, threshold=0.90, min_volume=1.0, allowed_keywords=None, order_by="volume", search_query=""):
    markets =[]
    limit = 100  
    offset = 0
    max_pages = 30 
    now_utc = datetime.now(timezone.utc)
    
    for page in range(max_pages):
        try:
            params = {
                "active": "true", "closed": "false",
                "order": order_by, "ascending": "false", 
                "limit": limit, "offset": offset
            }
            response = requests.get(API_URL, params=params, headers=HEADERS)
            response.raise_for_status()
            data = response.json()
            if not data: break 
                
            for item in data:
                if item.get("closed") is True or item.get("active") is False: continue
                
                # 时间过滤
                end_date_str = item.get("endDate")
                if end_date_str:
                    try:
                        if datetime.fromisoformat(end_date_str.replace('Z', '+00:00')) < now_utc: continue
                    except: pass
                
                # 交易量过滤
                volume = float(item.get("volume") or 0)
                if volume < min_volume: continue
                
                question_lower = item.get("question", "").lower()
                raw_tags = parse_list_field(item.get("tags"))
                parsed_tags =[str(t.get("label", "")).lower() if isinstance(t, dict) else str(t).lower() for t in raw_tags]
                
                # 【升级3】精确搜索过滤
                if search_query:
                    if search_query not in question_lower and not any(search_query in pt for pt in parsed_tags):
                        continue
                
                # 栏目分类过滤
                if allowed_keywords:
                    matched = any(any(kw in pt for pt in parsed_tags) or (kw in question_lower) for kw in allowed_keywords)
                    if not matched: continue

                outcomes = parse_list_field(item.get("outcomes"))
                prices = parse_list_field(item.get("outcomePrices"))
                
                if not outcomes or not prices or len(outcomes) != len(prices): continue
                
                options =[]
                has_high_prob = False
                for outcome_label, price_str in zip(outcomes, prices):
                    try: price = float(price_str)
                    except: price = 0.0
                    
                    if price >= threshold: has_high_prob = True
                    options.append({"label": outcome_label, "price": price})
                
                if has_high_prob:
                    slug = item.get("slug") or ""
                    options = sorted([o for o in options if o['price'] > 0.001], key=lambda x: x['price'], reverse=True)
                    
                    markets.append({
                        "slug": slug,
                        "question": item.get("question", "N/A"),
                        "image": item.get("image") or "https://polymarket.com/favicon.ico",
                        "raw_volume": volume,
                        "volume_str": format_volume(volume),
                        "options": options,
                        "url": f"https://polymarket.com/event/{slug}" if slug else "https://polymarket.com/"
                    })
                    
                    if len(markets) >= target_count: return markets
            offset += limit
        except Exception as e:
            st.error(f"第 {page+1} 页抓取失败: {e}")
            break
    return markets

# ================= 前端渲染 =================
def render_market_card(market, threshold_percent):
    options_html = ""
    for opt in market['options'][:3]:
        prob_percent = int(opt['price'] * 100)
        icon, bar_color, bg_color, text_color = ("🔥 ", "#00C853", "#00C85330", "#00C853") if prob_percent >= threshold_percent else ("", "#2D2DF2", "#2D2DF240", "#EFEFEF")
        options_html += f"""
        <div style="display: flex; justify-content: space-between; font-size: 14px; margin-top: 8px; color: #ddd;">
        <span style="font-weight: 500;">{icon}{opt['label']}</span><span style="font-weight: bold; color: {text_color};">{prob_percent}%</span>
        </div>
        <div style="background-color: {bg_color}; width: 100%; height: 6px; border-radius: 4px; margin-top: 4px;">
        <div style="background-color: {bar_color}; width: {prob_percent}%; height: 100%; border-radius: 4px;"></div>
        </div>
        """

    st.markdown(f"""
    <a href="{market['url']}" target="_blank" style="text-decoration: none; color: inherit;">
    <div class="market-card">
        <div style="display: flex; align-items: flex-start; gap: 12px; margin-bottom: 12px;">
        <img src="{market['image']}" style="width: 40px; height: 40px; border-radius: 50%; object-fit: cover;">
        <div>
            <div style="color: #FFFFFF; font-size: 16px; font-weight: 600; line-height: 1.3;">{market['question']}</div>
            <div style="color: #8E929B; font-size: 12px; margin-top: 4px;">Vol: {market['volume_str']}</div>
        </div>
        </div>
        <div style="margin-top: 16px;">{options_html}</div>
    </div>
    </a>
    """, unsafe_allow_html=True)

def main():
    st.sidebar.header("⚙️ 抓取与过滤设置")
    
    # 【升级3】关键词搜索
    search_kw = st.sidebar.text_input("🔍 关键词搜索", placeholder="例如: Trump, OpenAI...").strip().lower()
    
    sort_option = st.sidebar.radio("📊 核心排序方式",["🔥 按交易量排序 (官网默认)", "⏱️ 按最新发布排序 (发现早期)"], index=0)
    api_order_by = "volume" if "交易量" in sort_option else "createdAt"
    st.sidebar.markdown("---")
    
    target_count_ui = st.sidebar.slider("📌 抓取条目数", 1, 100, 6, 1)
    threshold_ui = st.sidebar.slider("🎯 最小赔率阈值 (%)", 0, 100, 90, 1)
    min_volume_ui = st.sidebar.slider("💰 最小交易量 ($)", 1, 1_000_000, 1000, 1000)
    
    all_categories = list(CATEGORY_MAPPING.keys())
    selected_categories_ui = st.sidebar.multiselect("🗂️ 关注的栏目", all_categories, default=all_categories)
    
    st.sidebar.markdown("---")
    
    # 【升级2】自动刷新开关
    auto_refresh = st.sidebar.toggle("⏱️ 开启自动刷新 (每 60 秒)", value=False)
    
    if st.sidebar.button("🔄 立即刷新 / 应用过滤", use_container_width=True):
        fetch_filtered_markets.clear()

    st.title("⚡ Polymarket 高级量化看板 2.0")
    
    if not selected_categories_ui:
        st.warning("⚠️ 请至少选择一个【栏目】！")
        return

    allowed_keywords =[]
    for cat in selected_categories_ui: allowed_keywords.extend(CATEGORY_MAPPING[cat])

    with st.spinner("正在扫描 Polymarket..."):
        markets = fetch_filtered_markets(
            target_count_ui, threshold_ui / 100.0, float(min_volume_ui),
            allowed_keywords, api_order_by, search_kw
        )
    
    if not markets:
        st.warning("🤷‍♂️ 暂无满足条件的数据。试试调低阈值或清除搜索词。")
        return

    # 【升级1 & 4】本地数据驻留与异动监控初始化
    if 'history' not in st.session_state:
        st.session_state.history = {}

    current_time = datetime.now().strftime("%H:%M:%S")
    for m in markets:
        slug = m["slug"]
        if slug not in st.session_state.history:
            st.session_state.history[slug] = {"times": [], "volume":[], "prices": {}}
        
        h = st.session_state.history[slug]
        
        # 记录本地走势数据
        if not h["times"] or h["times"][-1] != current_time:
            h["times"].append(current_time)
            h["volume"].append(m["raw_volume"])
            for opt in m["options"]:
                label = opt["label"]
                if label not in h["prices"]:
                    h["prices"][label] = [0.0] * (len(h["times"]) - 1) # 对齐历史长度
                h["prices"][label].append(opt["price"])
            
            # 仅保留最近 30 次的数据记录防止内存溢出
            if len(h["times"]) > 30:
                h["times"].pop(0)
                h["volume"].pop(0)
                for k in h["prices"]: h["prices"][k].pop(0)

        # 异动判定：最新交易量比上一次记录多 5000 U
        m["alert"] = ""
        if len(h["volume"]) >= 2:
            vol_diff = h["volume"][-1] - h["volume"][-2]
            if vol_diff > 5000:
                m["alert"] = f"🚨 资金异动: 交易量突然增加 +${vol_diff:,.0f}"

    # 瀑布流渲染
    for i in range(0, len(markets), 3):
        cols = st.columns(3)
        for j in range(3):
            if i + j < len(markets):
                m = markets[i + j]
                with cols[j]:
                    # 显示报警
                    if m["alert"]:
                        st.error(m["alert"], icon="🚨")
                        
                    render_market_card(m, threshold_ui)
                    
                    # 绘制历史走势图展开面板
                    with st.expander("📈 本地追踪走势 & 详情"):
                        h = st.session_state.history[m["slug"]]
                        if len(h["times"]) > 1:
                            df = pd.DataFrame(h["prices"], index=h["times"])
                            st.line_chart(df, height=150)
                            st.caption(f"当前总交易量: {m['volume_str']}")
                        else:
                            st.caption("⏳ 正在追踪数据，请等待下一次刷新产生连线...")

    # 【升级2】自动刷新执行逻辑
    if auto_refresh:
        time.sleep(60)
        st.rerun()

if __name__ == "__main__":
    main()