#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
build_hotwords.py
-----------------
读取你"初步识别的文本"(单个文件或整个文件夹), 自动提取:
  - 呼号 (airline + 数字, 如 China Eastern 523 / Air China 891)
  - 航路点 (5 个大写字母, 如 BEKLA MIHOU)
  - 高频专业词
生成 hotwords.txt (热词表) 和一句可直接粘贴的 initial_prompt。

注意 (相对早期版本的两点修正):
  1. "高频专业词"会剔除已被呼号/航路点/航司名覆盖的词 (如 China / Eastern / Air),
     避免清单里重复冗余。
  2. Whisper 的 initial_prompt 只认 ~224 token, 超了会"静默截断"挤掉后面的真热词。
     这里对 prompt 做去重 + 词数预算 (--max-prompt-words, 默认 180), 优先放呼号。

用法:
    python build_hotwords.py /path/to/初步文本目录_或_文件
    python build_hotwords.py rough_transcripts/  --top 60 --max-prompt-words 180
输出:
    ./hotwords.txt        # 给你看/编辑的清单
    ./aviation_prompt.txt # 一行式 prompt, 复制进 atc_batch.py 的 AVIATION_PROMPT
"""
import re
import sys
import json
import argparse
from pathlib import Path
from collections import Counter

# 常见航司前导词 (可自行增删), 用来识别呼号
AIRLINE_WORDS = [
    "China Eastern", "Air China", "China Southern", "Hainan", "Shenzhen",
    "Xiamen", "Spring", "Juneyao", "Sichuan", "Shandong", "Tianjin",
    "Cathay", "Eva", "Starlux", "Singapore", "Lufthansa", "Emirates",
    "Qatar", "United", "Delta", "Air Canton", "Starwalker",
]

# 明显不是热词的常见英文词, 过滤掉
STOPWORDS = set("""
the a an and or to of in on at for with from is are be will shall please
you your we our roger wilco affirm negative descend climb maintain contact
turn left right cleared report expect heading runway approach tower ground
""".split())


def read_text(path: Path) -> str:
    suf = path.suffix.lower()
    raw = path.read_text(encoding="utf-8", errors="ignore")
    if suf == ".json":
        # 尽量从常见字段里抠文本
        try:
            data = json.loads(raw)
        except Exception:
            return raw
        chunks = []

        def walk(o):
            if isinstance(o, dict):
                for k, v in o.items():
                    if k in ("text", "transcript", "content") and isinstance(v, str):
                        chunks.append(v)
                    else:
                        walk(v)
            elif isinstance(o, list):
                for v in o:
                    walk(v)
        walk(data)
        return "\n".join(chunks) if chunks else raw
    if suf in (".srt", ".vtt"):
        # 去掉时间轴行和序号行
        lines = []
        for ln in raw.splitlines():
            if re.match(r"^\d+$", ln.strip()):
                continue
            if "-->" in ln:
                continue
            lines.append(ln)
        return "\n".join(lines)
    return raw  # txt / csv / 其它当纯文本


def gather_text(target: Path) -> str:
    if target.is_file():
        return read_text(target)
    texts = []
    for p in sorted(target.rglob("*")):
        if p.is_file() and p.suffix.lower() in (".txt", ".srt", ".vtt", ".json", ".csv"):
            texts.append(read_text(p))
    return "\n".join(texts)


def extract(text: str, top: int):
    callsigns = Counter()
    waypoints = Counter()
    caps_terms = Counter()

    # 呼号: 航司词 + 1~4 位数字
    for air in AIRLINE_WORDS:
        for m in re.finditer(rf"{re.escape(air)}\s+(\d{{1,4}})", text, re.IGNORECASE):
            callsigns[f"{air} {m.group(1)}"] += 1
    # 也单独收集航司名本身
    for air in AIRLINE_WORDS:
        if re.search(re.escape(air), text, re.IGNORECASE):
            callsigns[air] += text.lower().count(air.lower())

    # 航路点: 独立出现的 5 个大写字母 (ICAO waypoint 规则)
    for m in re.finditer(r"\b([A-Z]{5})\b", text):
        tok = m.group(1)
        if tok not in ("CLEAR", "DELTA"):  # 个别误命中
            waypoints[tok] += 1

    # 已被呼号/航路点/航司名覆盖的词 (小写), 后面从"专业词"里剔除, 避免冗余
    covered = set()
    for air in AIRLINE_WORDS:
        for w in air.split():
            covered.add(w.lower())
    for w in waypoints:
        covered.add(w.lower())

    # 高频大写开头的专业词 (2 个以上字母, 非停用词, 非已覆盖词)
    for m in re.finditer(r"\b([A-Z][a-zA-Z]{2,})\b", text):
        w = m.group(1)
        wl = w.lower()
        if wl in STOPWORDS or wl in covered:
            continue
        caps_terms[w] += 1

    return (callsigns.most_common(top),
            waypoints.most_common(top),
            caps_terms.most_common(top))


def build_prompt(callsigns, waypoints, terms, max_words: int):
    """组装一行式 prompt: 去重 + 词数预算 (优先呼号 > 航路点 > 专业词)。"""
    seen = set()

    def dedup(items):
        out = []
        for w, _ in items:
            k = w.lower()
            if k in seen:
                continue
            seen.add(k)
            out.append(w)
        return out

    cs = dedup(callsigns)
    wp = dedup(waypoints)
    tm = dedup(terms)

    head = "ATC radio communications between air traffic control and pilots."
    budget = max_words - len(head.split())

    def take(items):
        nonlocal budget
        kept = []
        for w in items:
            n = len(w.split())
            if budget - n < 0:
                break
            budget -= n
            kept.append(w)
        return kept

    cs = take(cs)
    wp = take(wp)
    tm = take(tm)

    parts = [head]
    if cs:
        parts.append("Callsigns: " + ", ".join(cs) + ".")
    if wp:
        parts.append("Waypoints: " + ", ".join(wp) + ".")
    if tm:
        parts.append("Terms: " + ", ".join(tm) + ".")
    return " ".join(parts)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("target", help="初步文本: 单个文件或文件夹")
    ap.add_argument("--top", type=int, default=50)
    ap.add_argument("--max-prompt-words", type=int, default=180,
                    help="prompt 词数上限 (Whisper ~224 token 约 180 词)")
    args = ap.parse_args()

    target = Path(args.target)
    if not target.exists():
        sys.exit(f"找不到: {target}")

    text = gather_text(target)
    if not text.strip():
        sys.exit("没读到任何文本内容, 检查路径/格式。")

    callsigns, waypoints, terms = extract(text, args.top)

    # 写 hotwords.txt
    with open("hotwords.txt", "w", encoding="utf-8") as f:
        f.write("# === 呼号 (出现次数) ===\n")
        for w, c in callsigns:
            f.write(f"{w}\t{c}\n")
        f.write("\n# === 航路点 ===\n")
        for w, c in waypoints:
            f.write(f"{w}\t{c}\n")
        f.write("\n# === 高频专业词 ===\n")
        for w, c in terms:
            f.write(f"{w}\t{c}\n")

    # 写一行式 prompt (去重 + 词数预算)
    prompt = build_prompt(callsigns, waypoints, terms, args.max_prompt_words)
    Path("aviation_prompt.txt").write_text(prompt, encoding="utf-8")

    print(f"完成。呼号 {len(callsigns)} 个 / 航路点 {len(waypoints)} 个 / "
          f"专业词 {len(terms)} 个。")
    print(f"prompt 词数: {len(prompt.split())} (上限 {args.max_prompt_words})")
    print("已生成: hotwords.txt  和  aviation_prompt.txt")
    print("\n下一步: 打开 aviation_prompt.txt, 把整句复制进 atc_batch.py 顶部的 "
          "AVIATION_PROMPT 变量(或用 --prompt-file aviation_prompt.txt)。")


if __name__ == "__main__":
    main()
