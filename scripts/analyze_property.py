#!/usr/bin/env python3
"""
房地產物件自動分析腳本
讀取 MongoDB 資料並產生專業買房分析報告
"""

import json
import os
import sys
from datetime import datetime

try:
    from pymongo import MongoClient
except ImportError:
    print("❌ 缺少 pymongo")
    sys.exit(1)


# ─── 區域行情參考資料（單位：萬/坪）─────────────────
MARKET_DATA = {
    "嘉義縣": {
        "太保市": {"house": 12, "land": 8},
        "水上鄉": {"house": 11, "land": 7},
        "朴子市": {"house": 10, "land": 6},
        "default": {"house": 10, "land": 6},
    },
    "嘉義市": {
        "東區": {"house": 22, "land": 15},
        "西區": {"house": 20, "land": 13},
        "default": {"house": 21, "land": 14},
    },
    "台南市": {
        "東區": {"house": 30, "land": 20},
        "北區": {"house": 28, "land": 18},
        "南區": {"house": 25, "land": 16},
        "default": {"house": 27, "land": 17},
    },
    "default": {"house": 15, "land": 10},
}


def get_market_price(city, district, property_type="房屋"):
    """取得區域行情參考價"""
    city_data = MARKET_DATA.get(city, MARKET_DATA["default"])
    if isinstance(city_data, dict) and "default" in city_data:
        # 處理 district 可能帶有代碼前綴，如 "608水上鄉"
        clean_district = district
        if district and len(district) > 3 and district[0:3].isdigit():
            clean_district = district[3:]  # 去掉 "608" 這種代碼
        district_data = city_data.get(clean_district, city_data["default"])
        is_house = any(kw in property_type for kw in ["房屋", "透天", "公寓", "大樓", "華廈", "別墅"])
        return district_data.get("house" if is_house else "land", 15)
    is_house = any(kw in property_type for kw in ["房屋", "透天", "公寓", "大樓", "華廈", "別墅"])
    return city_data.get("house" if is_house else "land", 15)


def analyze_pricing(item):
    """資金行情分析"""
    price = item.get("price_total_wan", 0)
    ping = item.get("area_total_ping", 0)
    city = item.get("city", "")
    district = item.get("district", "")
    ptype = item.get("property_type", "房屋")
    
    if not price or not ping:
        return {"score": 0, "details": "缺少價格或坪數資料，無法分析"}
    
    price_per_ping = round(price / ping, 1)
    market_price = get_market_price(city, district, ptype)
    
    diff_pct = round((price_per_ping - market_price) / market_price * 100, 1)
    
    if diff_pct <= -15:
        score = 28
        comment = f"大幅低於行情 {abs(diff_pct)}%，可能撿便宜或需確認瑕疵"
    elif diff_pct <= -5:
        score = 26
        comment = f"略低於行情 {abs(diff_pct)}%，定價合理偏甜"
    elif diff_pct <= 5:
        score = 24
        comment = "接近行情，定價合理"
    elif diff_pct <= 15:
        score = 20
        comment = f"略高於行情 {diff_pct}%，需確認是否有額外價值"
    else:
        score = 15
        comment = f"高於行情 {diff_pct}%，建議議價或尋找替代方案"
    
    return {
        "score": score,
        "price_per_ping": price_per_ping,
        "market_price": market_price,
        "diff_pct": diff_pct,
        "comment": comment,
    }


def analyze_environment(item):
    """環境條件分析"""
    tags = item.get("tags", [])
    score = 20
    details = []
    
    transport_score = 0
    if "近台鐵" in tags:
        transport_score += 5
        details.append("近台鐵（通勤族加分）")
    if "近公車站" in tags:
        transport_score += 3
        details.append("近公車站（無車族加分）")
    if "近交流道" in tags:
        transport_score += 4
        details.append("近交流道（跨縣市通勤加分）")
    if "近快速道路" in tags:
        transport_score += 3
        details.append("近快速道路（開車族加分）")
    
    score += min(transport_score, 10)
    
    quality_score = 0
    if "廁所開窗" in tags:
        quality_score += 2
        details.append("廁所開窗（通風好）")
    if "格局方正" in tags:
        quality_score += 2
        details.append("格局方正（空間利用率高）")
    if "前後陽台" in tags:
        quality_score += 2
        details.append("前後陽台（採光通風佳）")
    if "房間皆有窗" in tags:
        quality_score += 2
        details.append("房間皆有窗（居住品質加分）")
    if "有露臺" in tags:
        quality_score += 2
        details.append("有露臺（休閒空間加分）")
    
    score += min(quality_score, 8)
    
    if "屋主自售" in tags:
        score += 2
        details.append("屋主自售（免仲介費，議價空間可能較大）")
    
    score = min(score, 35)
    
    return {
        "score": score,
        "transport_rating": "優良" if transport_score >= 10 else ("尚可" if transport_score >= 5 else "偏弱"),
        "details": "；".join(details) if details else "基本條件",
    }


def analyze_trends(item):
    """發展趨勢分析"""
    city = item.get("city", "")
    district = item.get("district", "")
    score = 15
    details = []
    potential = "中"
    target_buyer = "首購族"
    hold_advice = "長期持有"
    
    if "嘉義縣" in city or "嘉義市" in city:
        details.append("嘉義縣市近年受高鐵嘉義站、故宮南院帶動")
        if "太保" in district:
            score += 8
            details.append("太保為高鐵特區，長期發展看好")
            potential = "中高"
        elif "水上" in district:
            score += 5
            details.append("水上鄉近交流道、台鐵，交通區位佳")
            potential = "中"
        target_buyer = "首購族、通勤族、退休族"
        hold_advice = "長期持有（3-5年）"
    elif "台南" in city:
        score += 6
        details.append("台南市為直轄市，生活機能完善")
        if "東區" in district or "北區" in district:
            score += 4
            details.append("市區核心地段，保值性佳")
            potential = "高"
        target_buyer = "換屋族、投資客"
        hold_advice = "中長期持有"
    
    ptype = item.get("property_type", "")
    if "透天厝" in ptype:
        details.append("透天厝土地使用彈性大，未來有都更/改建空間")
        score += 3
    elif "公寓" in ptype:
        details.append("公寓總價門檻低，適合首購")
        score += 1
    
    age = item.get("age_years", 0)
    if age < 10:
        details.append(f"屋齡僅 {age} 年，屋況佳")
        score += 2
    elif age > 40:
        details.append(f"屋齡 {age} 年，需評估修繕成本，但有都更潛力")
        score += 1
    
    score = min(score, 35)
    
    return {
        "score": score,
        "details": "；".join(details),
        "potential": potential,
        "target_buyer": target_buyer,
        "hold_advice": hold_advice,
    }


def calculate_rating(total_score):
    """計算星級評等"""
    if total_score >= 85:
        return "🌟🌟🌟🌟🌟", "極力推薦，條件優秀"
    elif total_score >= 70:
        return "🌟🌟🌟🌟", "值得考慮，整體條件良好"
    elif total_score >= 55:
        return "🌟🌟🌟", "中規中矩，需確認個人需求匹配度"
    elif total_score >= 40:
        return "🌟🌟", "條件一般，建議多看多比較"
    else:
        return "🌟", "不推薦，有明顯缺點"


def analyze_item(item):
    """分析單一物件，回傳完整報告"""
    pricing = analyze_pricing(item)
    env = analyze_environment(item)
    trends = analyze_trends(item)
    
    total = pricing["score"] + env["score"] + trends["score"]
    stars, advice = calculate_rating(total)
    
    report = {
        "name": item.get("title", ""),
        "price_score": pricing["score"],
        "env_score": env["score"],
        "trend_score": trends["score"],
        "total_score": total,
        "rating": stars,
        "price_per_ping": pricing.get("price_per_ping", 0),
        "market_comparison": pricing.get("comment", ""),
        "location_assessment": env.get("details", ""),
        "future_potential": trends.get("potential", ""),
        "target_buyer": trends.get("target_buyer", ""),
        "hold_advice": trends.get("hold_advice", ""),
        "advice": advice,
        "analyzed_at": datetime.now().isoformat(),
        "pricing_details": pricing,
        "env_details": env,
        "trend_details": trends,
    }
    
    return report


def print_report(report):
    """印出分析報告"""
    print(f"\n{'='*60}")
    print(f"📊 物件分析報告：{report['name'][:40]}...")
    print(f"{'='*60}")
    
    print(f"\n💰 資金行情（{report['price_score']}/30）")
    if report.get('price_per_ping'):
        print(f"   ├── 每坪單價：{report['price_per_ping']} 萬/坪")
    if report.get('pricing_details', {}).get('market_price'):
        print(f"   ├── 區域行情：{report['pricing_details']['market_price']} 萬/坪（參考值）")
    print(f"   └── 定價評估：{report['market_comparison']}")
    
    print(f"\n🏠 環境條件（{report['env_score']}/35）")
    env = report.get('env_details', {})
    print(f"   ├── 交通：{env.get('transport_rating', '尚可')}")
    print(f"   └── 評估：{env.get('details', '')}")
    
    print(f"\n📈 發展趨勢（{report['trend_score']}/35）")
    print(f"   ├── 增值潛力：{report['future_potential']}")
    print(f"   ├── 適合族群：{report['target_buyer']}")
    print(f"   └── 持有建議：{report['hold_advice']}")
    
    print(f"\n{'='*60}")
    print(f"📋 綜合評分：{report['total_score']}/100（{report['rating']}）")
    print(f"💡 總結建議：{report['advice']}")
    print(f"{'='*60}\n")


def analyze_from_mongodb(source_url=None, item_id=None):
    """從 MongoDB 讀取物件並分析"""
    uri = os.getenv("MONGODB_URI", "")
    if not uri:
        print("❌ 請設定 MONGODB_URI")
        return None
    
    client = MongoClient(uri)
    coll = client["real_estate"]["listings"]
    
    item = None
    if source_url:
        item = coll.find_one({"source_url": source_url})
    elif item_id:
        from bson.objectid import ObjectId
        item = coll.find_one({"_id": ObjectId(item_id)})
    else:
        item = coll.find_one(sort=[("_id", -1)])
    
    if not item:
        print("❌ 找不到符合條件的物件")
        return None
    
    report = analyze_item(item)
    
    coll.update_one(
        {"_id": item["_id"]},
        {"$set": {"analysis": report}}
    )
    print("✅ 分析結果已寫回 MongoDB")
    
    print_report(report)
    return report


if __name__ == "__main__":
    if len(sys.argv) > 1:
        analyze_from_mongodb(source_url=sys.argv[1])
    else:
        analyze_from_mongodb()
