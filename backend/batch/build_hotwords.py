#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
build_hotwords.py
-----------------
读取你"初步识别的文本"(单个文件或整个文件夹), 按 ICAO 规则提取并缩写:
  - 呼号    -> 三字码 + 航班号 (china southern 523 -> CSN 523; 已是 CSN 523 的保留)
  - 等待点/滑行道 -> 字母+数字 (lima 4 -> L4; L 13 -> L13)
  - 高频专业词
生成 hotwords.txt (热词表, 含全称便于核对) 和一句可直接粘贴的 initial_prompt。

缩写规则集中在 icao_abbrev.py (与 atc_batch.py 共用), 可在那里增删航司/术语。

要点:
  1. 排除 QNH / ILS 等"看着像三字码"的术语, 不当成呼号。
  2. "高频专业词"剔除已被呼号/航路点/航司名覆盖的词, 避免冗余。
  3. Whisper initial_prompt 只认 ~224 token, 这里对 prompt 去重 + 词数预算
     (--max-prompt-words 默认 180), 优先放呼号。

用法:
    python build_hotwords.py /path/to/初步文本目录_或_文件
    python build_hotwords.py rough_transcripts/  --top 60 --max-prompt-words 180
输出:
    ./hotwords.txt        # 给你看/编辑的清单
    ./aviation_prompt.txt # 一行式 prompt, 复制进 atc_batch.py 或用 --prompt-file
"""
import re
import sys
import json
import argparse
from pathlib import Path
from collections import Counter

import icao_abbrev as ia

# 明显不是热词的常见英文词, 过滤掉
STOPWORDS = set("""
the a an and or to of in on at for with from is are be will shall please
you your we our roger wilco affirm negative descend climb maintain contact
turn left right cleared report expect heading runway approach tower ground
taxi via hold short gate spot good day standby pushback
""".split())


def read_text(path: Path) -> str:
    suf = path.suffix.lower()
    raw = path.read_text(encoding="utf-8", errors="ignore")
    if suf == ".json":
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
        lines = []
        for ln in raw.splitlines():
            if re.match(r"^\d+$", ln.strip()):
                continue
            if "-->" in ln:
                continue
            lines.append(ln)
        return "\n".join(lines)
    return raw


def gather_text(target: Path) -> str:
    if target.is_file():
        return read_text(target)
    texts = []
    for p in sorted(target.rglob("*")):
        if p.is_file() and p.suffix.lower() in (".txt", ".srt", ".vtt", ".json", ".csv"):
            texts.append(read_text(p))
    return "\n".join(texts)


def extract(text: str, top: int):
    # 呼号 / 等待点: 走 icao_abbrev (口语->缩写 + 排除术语词)
    callsigns = ia.count_callsigns(text).most_common(top)
    waypoints = ia.count_waypoints(text).most_common(top)
    airlines = ia.airline_codes_seen(text).most_common(40)

    # 高频专业词: 排除已被呼号/航路点/航司覆盖的词
    covered = set(w.lower() for w in STOPWORDS)
    for code, _ in airlines:
        covered.add(code.lower())
        for w in ia.ICAO_NAME.get(code, "").lower().split():
            covered.add(w)
    for wp, _ in waypoints:
        covered.add(wp.lower())

    caps_terms = Counter()
    norm = ia.normalize_text(text)
    for m in re.finditer(r"\b([A-Za-z][a-zA-Z]{2,})\b", norm):
        w = m.group(1)
        wl = w.lower()
        if wl in covered:
            continue
        caps_terms[wl] += 1
    terms = caps_terms.most_common(top)

    return callsigns, waypoints, airlines, terms


def build_prompt(callsigns, waypoints, terms, max_words: int):
    """组装一行式 prompt: 去重 + 词数预算 (优先呼号 > 航路点 > 专业词)。"""
    seen = set()

    def dedup(items):
        out = []
        for w, _ in items:
            k = str(w).lower()
            if k in seen:
                continue
            seen.add(k)
            out.append(str(w))
        return out

    cs = dedup(callsigns)
    wp = dedup(waypoints)
    tm = dedup(terms)

    head = "ATC ground and tower radio communications. ICAO callsigns and phraseology."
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

    cs, wp, tm = take(cs), take(wp), take(tm)

    parts = [head]
    if cs:
        parts.append("Callsigns: " + ", ".join(cs) + ".")
    if wp:
        parts.append("Taxiways: " + ", ".join(wp) + ".")
    if tm:
        parts.append("Terms: " + ", ".join(tm) + ".")
    return " ".join(parts)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("target", help="初步文本: 单个文件或文件夹")
    ap.add_argument("--top", type=int, default=80)
    ap.add_argument("--max-prompt-words", type=int, default=180,
                    help="prompt 词数上限 (Whisper ~224 token 约 180 词)")
    args = ap.parse_args()

    target = Path(args.target)
    if not target.exists():
        sys.exit(f"找不到: {target}")

    text = gather_text(target)
    if not text.strip():
        sys.exit("没读到任何文本内容, 检查路径/格式。")

    callsigns, waypoints, airlines, terms = extract(text, args.top)

    with open("hotwords.txt", "w", encoding="utf-8") as f:
        f.write("# === 航司 (三字码  全称  出现呼号数) ===\n")
        for code, n in airlines:
            f.write(f"{code}\t{ia.ICAO_NAME.get(code, '?')}\t{n}\n")
        f.write("\n# === 呼号 ICAO 形式 (出现次数) ===\n")
        for w, c in callsigns:
            f.write(f"{w}\t{c}\n")
        f.write("\n# === 等待点 / 滑行道 (字母+数字) ===\n")
        for w, c in waypoints:
            f.write(f"{w}\t{c}\n")
        f.write("\n# === 高频专业词 ===\n")
        for w, c in terms:
            f.write(f"{w}\t{c}\n")

    prompt = build_prompt(callsigns, waypoints, terms, args.max_prompt_words)
    Path("aviation_prompt.txt").write_text(prompt, encoding="utf-8")

    print(f"完成。航司 {len(airlines)} 家 / 呼号 {len(callsigns)} 个 / "
          f"等待点 {len(waypoints)} 个 / 专业词 {len(terms)} 个。")
    print(f"prompt 词数: {len(prompt.split())} (上限 {args.max_prompt_words})")
    print("已生成: hotwords.txt  和  aviation_prompt.txt")
    print("\n下一步: 用 --prompt-file aviation_prompt.txt 传给 atc_batch.py。")


if __name__ == "__main__":
    main()
