#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
icao_abbrev.py  —  陆空通话 ICAO 缩写规则 (build_hotwords.py 与 atc_batch.py 共用)
================================================================================
按 ICAO 规则把口语形式归一成标准缩写, 便于热词注入和文本规范化:

  - 航司电话呼号 -> 三字代码:  china eastern -> CES, china southern -> CSN,
                              air china -> CCA, japan (air) -> JAL ...
  - 拼读字母点位 -> 字母+数字:  lima 4 -> L4, papa 9 -> P9 ("等待点 lima4 → L4")
  - 已分开写的点位合并空格:     L 13 -> L13, P 9 -> P9
  - 识别已是三字码的呼号:       CSN 523, JAL 111 (排除 QNH / ILS 等非呼号词)

映射表面向本批数据里真实出现的航司 (JAL/CSN/CCA/THY/CQH/...) + 你举的例子,
可按需在 AIRLINE_ICAO 增删。
"""

import re
from collections import Counter

# ----------------------------------------------------------------------------
# 航司电话呼号(口语, 小写) -> ICAO 三字代码
# ----------------------------------------------------------------------------
AIRLINE_ICAO = {
    # 你举的例子 + 中国主要航司
    "china eastern": "CES",
    "china southern": "CSN",
    "air china": "CCA",
    "hainan": "CHH",
    "shenzhen": "CSZ",
    "shenzhen air": "CSZ",
    "xiamen": "CXA",
    "xiamen air": "CXA",
    "shandong": "CDG",
    "sichuan": "CSC",
    "si chuan": "CSC",
    "spring": "CQH",
    "air spring": "CQH",
    "juneyao": "DKH",
    "air juneyao": "DKH",
    "okay": "DKH",          # ASR 常把 "Juneyao/OK Air" 听错, 谨慎保留
    # 日韩
    "japan air": "JAL",
    "japan": "JAL",
    "jalways": "JAL",
    "all nippon": "ANA",
    "jin air": "JNA",
    "asiana": "AAR",
    "korean air": "KAL",
    "koreanair": "KAL",     # ASR 常把 "korean air" 连写成一个词
    "korean": "KAL",
    "shanghai air": "CSH",
    "shanghai": "CSH",
    # 港台东南亚
    "dynasty": "CAL",
    "china airlines": "CAL",
    "cathay": "CPA",
    "eva air": "EVA",
    "eva": "EVA",
    "starlux": "SJX",
    "singapore": "SIA",
    "garuda": "GIA",
    "qantas": "QFA",
    "thai": "THA",
    "philippine": "PAL",
    "malaysia": "MAS",
    # 中东/欧美
    "turkish": "THY",
    "qatar": "QTR",
    "lufthansa": "DLH",
    "air france": "AFR",
    "speedbird": "BAW",
    "british airways": "BAW",
    "united": "UAL",
    "air canada": "ACA",
    "ethiopian": "ETH",
    "emirates": "UAE",
    "delta": "DAL",
    "american": "AAL",
    "alaska": "ASA",
    "fedex": "FDX",
    "southwest": "SWA",
}

# 三字代码 -> 显示名 (给 hotwords.txt 人工核对用)
ICAO_NAME = {
    "CES": "China Eastern", "CSN": "China Southern", "CCA": "Air China",
    "CHH": "Hainan", "CSZ": "Shenzhen", "CXA": "Xiamen", "CDG": "Shandong",
    "CSC": "Sichuan", "CQH": "Spring", "DKH": "Juneyao", "JAL": "Japan Airlines",
    "ANA": "All Nippon", "JNA": "Jin Air", "AAR": "Asiana", "KAL": "Korean Air",
    "CAL": "China Airlines", "CPA": "Cathay Pacific", "EVA": "EVA Air",
    "SJX": "Starlux", "SIA": "Singapore", "GIA": "Garuda", "QFA": "Qantas",
    "THA": "Thai", "PAL": "Philippine", "MAS": "Malaysia", "THY": "Turkish",
    "QTR": "Qatar", "DLH": "Lufthansa", "AFR": "Air France", "BAW": "British Airways",
    "UAL": "United", "ACA": "Air Canada", "ETH": "Ethiopian", "UAE": "Emirates",
    "DAL": "Delta", "AAL": "American", "KAL": "Korean Air", "CSH": "Shanghai",
    "ASA": "Alaska", "FDX": "FedEx", "SWA": "Southwest",
}

# 看起来像三字码、但其实是术语/缩写, 不是呼号 —— 抽呼号时排除
NON_CALLSIGN_3 = {
    "QNH", "QFE", "ILS", "RWY", "ATC", "VOR", "NDB", "DME", "UTC", "VHF",
    "IFR", "VFR", "TWR", "GND", "APP", "DEP", "RVR", "ATD", "ATA", "ETA",
    "ETD", "PDC", "SID", "VAR", "MSA", "TCA", "TMA", "FIR", "FIS", "AFB",
}

# 拼读字母 -> 字母
PHONETIC = {
    "alpha": "A", "alfa": "A", "bravo": "B", "charlie": "C", "delta": "D",
    "echo": "E", "foxtrot": "F", "golf": "G", "hotel": "H", "india": "I",
    "juliet": "J", "juliett": "J", "kilo": "K", "lima": "L", "mike": "M",
    "november": "N", "oscar": "O", "papa": "P", "quebec": "Q", "romeo": "R",
    "sierra": "S", "tango": "T", "uniform": "U", "victor": "V", "whiskey": "W",
    "xray": "X", "x-ray": "X", "yankee": "Y", "zulu": "Z",
}

# 已知三字码全集 (= 映射值 ∪ 名称表), 抽呼号时优先采信这些
KNOWN_ICAO = set(AIRLINE_ICAO.values()) | set(ICAO_NAME)

# 单字母滑行道/点位合并时排除 A / I, 避免误并冠词 "a" 和代词 "I"
_LETTER_MERGE = "B-HJ-Z"

# 预编译
_TELEPHONY_RES = [
    (code, re.compile(rf"\b{re.escape(name)}\s+(\d{{1,4}})\b", re.I))
    for name, code in sorted(AIRLINE_ICAO.items(), key=lambda kv: -len(kv[0]))
]
_PHONETIC_RES = [
    (letter, re.compile(rf"\b{word}\s+(\d{{1,3}})\b", re.I))
    for word, letter in PHONETIC.items()
]
_ICAO_CALLSIGN_RE = re.compile(r"\b([A-Z]{3})\s?(\d{1,4})\b")
_LETTERNUM_SPLIT_RE = re.compile(rf"\b([{_LETTER_MERGE}])\s+(\d{{1,3}})\b")
_LETTERNUM_RE = re.compile(rf"\b([{_LETTER_MERGE}])(\d{{1,3}})\b")


# ----------------------------------------------------------------------------
# 文本规范化: 口语 -> ICAO 缩写
# ----------------------------------------------------------------------------
def normalize_text(text: str) -> str:
    """把一段文本里的口语呼号/点位归一成 ICAO 缩写形式。"""
    out = text
    # 1) 航司电话呼号 + 数字 -> 三字码 + 数字
    for code, rex in _TELEPHONY_RES:
        out = rex.sub(lambda m, c=code: f"{c} {m.group(1)}", out)
    # 2) 拼读字母 + 数字 -> 字母+数字 (lima 4 -> L4)
    for letter, rex in _PHONETIC_RES:
        out = rex.sub(lambda m, l=letter: f"{l}{m.group(1)}", out)
    # 3) 已分开写的单字母点位合并空格 (L 13 -> L13), 排除 A / I
    out = _LETTERNUM_SPLIT_RE.sub(lambda m: f"{m.group(1)}{m.group(2)}", out)
    return re.sub(r"\s+", " ", out).strip()


# ----------------------------------------------------------------------------
# 抽取 (在已规范化或原始文本上都可用)
# ----------------------------------------------------------------------------
def extract_callsigns(text: str) -> set:
    """返回 ICAO 形式的呼号集合, 如 {"CSN 523", "JAL 111"} (小写归一便于去重)。"""
    norm = normalize_text(text)
    found = set()
    for m in _ICAO_CALLSIGN_RE.finditer(norm):
        code = m.group(1)
        if code in NON_CALLSIGN_3:
            continue
        found.add(f"{code} {m.group(2)}".lower())
    return found


def count_callsigns(text: str) -> Counter:
    """统计 ICAO 呼号出现次数 (用大写 CODE NUM 作 key)。"""
    norm = normalize_text(text)
    c = Counter()
    for m in _ICAO_CALLSIGN_RE.finditer(norm):
        code = m.group(1)
        if code in NON_CALLSIGN_3:
            continue
        c[f"{code} {m.group(2)}"] += 1
    return c


def count_waypoints(text: str) -> Counter:
    """统计滑行道/等待点 (字母+数字, 如 L4 / P9 / Y12)。"""
    norm = normalize_text(text)
    c = Counter()
    for m in _LETTERNUM_RE.finditer(norm):
        c[f"{m.group(1)}{m.group(2)}"] += 1
    return c


def airline_codes_seen(text: str) -> Counter:
    """统计出现过的航司三字码 (不含航班号), 给 hotwords.txt 概览用。"""
    c = Counter()
    for cs in count_callsigns(text):
        c[cs.split()[0]] += 1
    return c


__all__ = [
    "AIRLINE_ICAO", "ICAO_NAME", "PHONETIC", "NON_CALLSIGN_3", "KNOWN_ICAO",
    "normalize_text", "extract_callsigns", "count_callsigns",
    "count_waypoints", "airline_codes_seen",
]
