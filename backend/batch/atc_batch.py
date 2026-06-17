#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
atc_batch.py  —  ATC 批量转录 + 说话人分离 + 管制员音频/文本切分
================================================================
针对 Apple M2 Pro / 16GB / Ventura, 600+ 文件 / 几十小时设计。

每个文件输出 3 样东西:
  1. <name>_full.txt        完整带 speaker+角色 的时间线
  2. <name>_controller.txt  管制员纯文本 (去标签, 全英文标点)
  3. <name>_controller.wav  只含管制员说话的拼接音频 (16k mono)

特性:
  - 模型只加载一次, 循环处理所有文件 (大幅提速)
  - 断点续跑: 已完成的文件自动跳过 (记录在 _state/done.log)
  - 单文件出错不中断, 错误写入 _state/errors.log
  - 全程进度 + 汇总 index.csv

管制员判定 (升级版):
  不再单靠关键词计数 (飞行员复诵指令会带 climb/descend, 易误判), 而是综合
  四个信号并 z-score 加权:
    1. 交谈对象多样性 — 管制员和每个人都对话, 飞行员只和管制员对话 (最强信号)
    2. 呼号多样性     — 管制员叫很多不同呼号, 飞行员只用自己一个
    3. 指令话术占比   — 管制词 vs 飞行员复诵/请求词 (辅助)
    4. 频道主导度     — 轮次 + 说话时长
  每个说话人的得分和明细写进 index.csv, 决策可审计。

注意: numpy / soundfile / mlx_whisper / pyannote 都是惰性导入, 只有真正用到时
才加载, 所以纯逻辑部分 (角色判定/对齐/切分参数) 无需重型依赖即可被测试。
"""

import os
os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")

import re
import gc
import sys
import csv
import time
import argparse
import statistics
import subprocess
import traceback
from pathlib import Path

# ============================================================
# 配置区
# ============================================================
MODEL_LARGE = "mlx-community/whisper-large-v3-mlx"      # 高精度(默认)
MODEL_TURBO = "mlx-community/whisper-large-v3-turbo"    # 快 4x, 精度略低
DIARIZE_MODEL = "pyannote/speaker-diarization-3.1"

AUDIO_EXTS = (".wav", ".mp3", ".m4a", ".flac", ".ogg", ".aac", ".wma", ".mp4")
SR = 16000  # 统一采样率

# 默认热词(建议用 build_hotwords.py 生成后替换, 或用 --prompt-file)
DEFAULT_PROMPT = (
    "ATC radio communications between air traffic control and pilots. "
    "Waypoints: BEKLA, MIHOU. Callsigns: Starwalker, Eva, Air Canton, "
    "China Eastern, Air China. Terms: Pilot Incapacitation, squawk, QNH, "
    "flight level, cleared, contact, radar identified, descend, climb, maintain."
)

TERM_FIXES = {
    r"\bPilot Incapacitated\b": "Pilot Incapacitation",
}

# 用于从文本里抽呼号 (与 build_hotwords.py 保持一致, 可自行增删)
AIRLINE_WORDS = [
    "China Eastern", "Air China", "China Southern", "Hainan", "Shenzhen",
    "Xiamen", "Spring", "Juneyao", "Sichuan", "Shandong", "Tianjin",
    "Cathay", "Eva", "Starlux", "Singapore", "Lufthansa", "Emirates",
    "Qatar", "United", "Delta", "Air Canton", "Starwalker",
]

CONTROLLER_KEYWORDS = [
    "climb", "descend", "cleared", "contact", "maintain", "turn left",
    "turn right", "radar", "identified", "squawk", "expect", "report",
    "fly heading", "reduce", "increase", "hold", "vectors", "approach",
    "tower", "departure", "frequency", "qnh", "altimeter", "traffic",
    "wind", "runway", "taxi", "line up", "takeoff", "go around",
]
PILOT_KEYWORDS = [
    "wilco", "roger", "affirm", "negative", "with you", "request",
    "good day", "leaving", "passing", "ready for", "mayday", "pan pan",
]

# 角色判定各信号权重 (交谈对象多样性最可靠, 故权重最高)
ROLE_WEIGHTS = {
    "diversity": 1.0,    # 交谈对象多样性
    "callsigns": 0.9,    # 呼号多样性
    "cue_ratio": 0.8,    # 指令话术占比
    "dominance": 0.6,    # 频道主导度
}

# 切音频时的参数
PAD = 0.15          # 每段前后各留 0.15s, 防切掉词头词尾
MERGE_GAP = 0.6     # 相邻管制员段间隔 < 0.6s 就合并
SILENCE = 0.3       # 拼接时段间插入的静音秒数


# ============================================================
# 音频预处理: -> 16k mono wav (内存里直接拿 numpy)
# ============================================================
def load_audio_16k(src: str):
    """用 ffmpeg 解码成 16k mono 的 float32 numpy 数组。"""
    import numpy as np
    cmd = ["ffmpeg", "-nostdin", "-i", src, "-f", "f32le",
           "-ac", "1", "-ar", str(SR), "-loglevel", "error", "pipe:1"]
    proc = subprocess.run(cmd, capture_output=True, check=True)
    audio = np.frombuffer(proc.stdout, dtype=np.float32).copy()
    return audio


def write_wav_16k(path, audio):
    import soundfile as sf
    sf.write(path, audio, SR, subtype="PCM_16")


# ============================================================
# 转录 (mlx-whisper)  —  模型由 mlx_whisper 内部缓存, 只下/载一次
# ============================================================
def transcribe(audio_np, model_repo, prompt, language="en"):
    import mlx_whisper
    result = mlx_whisper.transcribe(
        audio_np,                       # 直接喂 numpy, 不重复解码
        path_or_hf_repo=model_repo,
        language=language,
        initial_prompt=prompt,
        word_timestamps=True,
        condition_on_previous_text=False,
    )
    words = []
    for seg in result.get("segments", []):
        sw = seg.get("words")
        if sw:
            for w in sw:
                t = w["word"].strip()
                if t:
                    words.append({"start": float(w["start"]),
                                  "end": float(w["end"]), "word": t})
        else:
            words.append({"start": float(seg["start"]),
                          "end": float(seg["end"]), "word": seg["text"].strip()})
    return words


# ============================================================
# 说话人分离 (pyannote) —  pipeline 只加载一次, 外面传进来复用
# ============================================================
def load_diarizer(hf_token):
    import torch
    from pyannote.audio import Pipeline
    try:
        pipe = Pipeline.from_pretrained(DIARIZE_MODEL, use_auth_token=hf_token)
    except TypeError:
        pipe = Pipeline.from_pretrained(DIARIZE_MODEL, token=hf_token)
    if pipe is None:
        raise RuntimeError(
            "分离模型加载失败: 请先在网页接受 "
            "pyannote/speaker-diarization-3.1 条款, 并确认 HF token 有效。")
    if torch.backends.mps.is_available():
        pipe.to(torch.device("mps"))
        dev = "MPS"
    else:
        dev = "CPU"
    return pipe, dev


def diarize(pipe, audio_np, min_spk, max_spk):
    import torch
    # pyannote 接受 {"waveform","sample_rate"}; waveform shape = (channel, time)
    wav = torch.from_numpy(audio_np).unsqueeze(0)
    kwargs = {}
    if min_spk:
        kwargs["min_speakers"] = min_spk
    if max_spk:
        kwargs["max_speakers"] = max_spk
    diar = pipe({"waveform": wav, "sample_rate": SR}, **kwargs)
    turns = [{"start": t.start, "end": t.end, "speaker": s}
             for t, _, s in diar.itertracks(yield_label=True)]
    return turns


# ============================================================
# 对齐 / 合并 / 角色判定
# ============================================================
def _ov(a0, a1, b0, b1):
    return max(0.0, min(a1, b1) - max(a0, b0))


def assign_speakers(words, turns):
    if not turns:
        for w in words:
            w["speaker"] = "SPEAKER_00"
        return words
    for w in words:
        best, bo = None, 0.0
        for t in turns:
            o = _ov(w["start"], w["end"], t["start"], t["end"])
            if o > bo:
                bo, best = o, t["speaker"]
        if best is None:
            mid = (w["start"] + w["end"]) / 2
            best = min(turns, key=lambda t: min(abs(mid - t["start"]),
                                                abs(mid - t["end"])))["speaker"]
        w["speaker"] = best
    return words


def group_utterances(words):
    utts, cur = [], None
    for w in words:
        if cur is None or w["speaker"] != cur["speaker"]:
            if cur:
                utts.append(cur)
            cur = {"speaker": w["speaker"], "start": w["start"],
                   "end": w["end"], "text": w["word"]}
        else:
            cur["end"] = w["end"]
            cur["text"] += " " + w["word"]
    if cur:
        utts.append(cur)
    for u in utts:
        u["text"] = re.sub(r"\s+", " ", u["text"]).strip()
    return utts


def extract_callsigns(text):
    """从一段文本里抽呼号 (航司词+数字, 以及 N 注册号)。返回小写集合。"""
    found = set()
    low = text.lower()
    for air in AIRLINE_WORDS:
        for m in re.finditer(rf"{re.escape(air.lower())}\s+(\d{{1,4}})", low):
            found.add(f"{air.lower()} {m.group(1)}")
    for m in re.finditer(r"\bN\d{1,5}[A-Z]{0,2}\b", text):
        found.add(m.group(0).upper())
    return found


def _zscores(d):
    vals = list(d.values())
    if len(vals) < 2:
        return {k: 0.0 for k in d}
    mean = statistics.fmean(vals)
    sd = statistics.pstdev(vals)
    if sd == 0:
        return {k: 0.0 for k in d}
    return {k: (v - mean) / sd for k, v in d.items()}


def identify_controller(utts):
    """综合多信号判定哪个说话人是管制员。返回 (controller_label, stats)。

    stats[speaker] 含: turns/speech/ctrl/pilot/callsigns/interlocutors, 以及
    判定后的 score/diversity/n_callsigns, 便于写进 index.csv 审计。
    """
    if not utts:
        return None, {}

    stats = {}

    def get(sp):
        return stats.setdefault(sp, {
            "ctrl": 0, "pilot": 0, "turns": 0, "speech": 0.0,
            "words": 0, "callsigns": set(), "interlocutors": set(),
        })

    for u in utts:
        s = get(u["speaker"])
        txt = u["text"].lower()
        s["turns"] += 1
        s["speech"] += max(0.0, u["end"] - u["start"])
        s["words"] += len(u["text"].split())
        s["callsigns"] |= extract_callsigns(u["text"])
        for kw in CONTROLLER_KEYWORDS:
            s["ctrl"] += txt.count(kw)
        for kw in PILOT_KEYWORDS:
            s["pilot"] += txt.count(kw)

    # 交谈对象多样性: 时间线上相邻、且换了人, 互相记一次
    for prev, cur in zip(utts, utts[1:]):
        if prev["speaker"] != cur["speaker"]:
            get(prev["speaker"])["interlocutors"].add(cur["speaker"])
            get(cur["speaker"])["interlocutors"].add(prev["speaker"])

    speakers = list(stats.keys())
    if len(speakers) == 1:
        sp = speakers[0]
        stats[sp].update(score=1.0, diversity=0, n_callsigns=len(stats[sp]["callsigns"]))
        return sp, stats

    diversity = {s: float(len(stats[s]["interlocutors"])) for s in speakers}
    callsigns = {s: float(len(stats[s]["callsigns"])) for s in speakers}
    dominance = {s: stats[s]["turns"] + stats[s]["speech"] for s in speakers}
    cue_ratio = {
        s: (stats[s]["ctrl"] + 0.5) / (stats[s]["ctrl"] + stats[s]["pilot"] + 1.0)
        for s in speakers
    }

    zd, zc, zdom, zq = (_zscores(diversity), _zscores(callsigns),
                        _zscores(dominance), _zscores(cue_ratio))

    score = {}
    for s in speakers:
        score[s] = (ROLE_WEIGHTS["diversity"] * zd[s]
                    + ROLE_WEIGHTS["callsigns"] * zc[s]
                    + ROLE_WEIGHTS["cue_ratio"] * zq[s]
                    + ROLE_WEIGHTS["dominance"] * zdom[s])

    controller = max(score, key=score.get)
    for s in speakers:
        stats[s].update(score=round(score[s], 2),
                        diversity=int(diversity[s]),
                        n_callsigns=int(callsigns[s]))
    return controller, stats


# ============================================================
# 切管制员音频
# ============================================================
def cut_controller_audio(audio_np, turns, controller):
    """从 diarization 结果里取管制员的时间段, 合并+加 pad, 拼成一段音频。"""
    import numpy as np
    ctrl_turns = [(t["start"], t["end"]) for t in turns
                  if t["speaker"] == controller]
    if not ctrl_turns:
        return np.zeros(0, dtype=np.float32), []
    ctrl_turns.sort()
    dur = len(audio_np) / SR
    # 加 pad
    padded = [(max(0, s - PAD), min(dur, e + PAD)) for s, e in ctrl_turns]
    # 合并相邻
    merged = [list(padded[0])]
    for s, e in padded[1:]:
        if s - merged[-1][1] <= MERGE_GAP:
            merged[-1][1] = max(merged[-1][1], e)
        else:
            merged.append([s, e])
    # 切片拼接
    sil = np.zeros(int(SILENCE * SR), dtype=np.float32)
    pieces = []
    for s, e in merged:
        i0, i1 = int(s * SR), int(e * SR)
        pieces.append(audio_np[i0:i1])
        pieces.append(sil)
    out = np.concatenate(pieces) if pieces else np.zeros(0, dtype=np.float32)
    return out, merged


# ============================================================
# 文本清洗
# ============================================================
def clean_controller_text(utts, controller):
    parts = [u["text"] for u in utts if u["speaker"] == controller]
    text = " ".join(parts)
    for pat, rep in TERM_FIXES.items():
        text = re.sub(pat, rep, text, flags=re.IGNORECASE)
    for z, e in {"，": ",", "。": ".", "？": "?", "！": "!", "：": ":",
                 "；": ";", "（": "(", "）": ")", "、": ","}.items():
        text = text.replace(z, e)
    return re.sub(r"\s+", " ", text).strip()


def fmt_ts(sec):
    m, s = divmod(int(sec), 60)
    return f"{m:02d}:{s:02d}"


# ============================================================
# 单文件处理
# ============================================================
def process_one(audio_path, diarizer, model_repo, prompt, outdir,
                language, min_spk, max_spk):
    stem = audio_path.stem
    audio = load_audio_16k(str(audio_path))
    dur = len(audio) / SR

    words = transcribe(audio, model_repo, prompt, language)
    turns = diarize(diarizer, audio, min_spk, max_spk)

    words = assign_speakers(words, turns)
    utts = group_utterances(words)
    controller, stats = identify_controller(utts)
    if controller is None:        # 没识别到任何文本
        controller = turns[0]["speaker"] if turns else "SPEAKER_00"

    # 输出 1: 完整时间线
    with open(outdir / f"{stem}_full.txt", "w", encoding="utf-8") as f:
        for u in utts:
            role = "CONTROLLER" if u["speaker"] == controller else "PILOT"
            f.write(f"[{fmt_ts(u['start'])}] {u['speaker']} ({role}): {u['text']}\n")

    # 输出 2: 管制员纯文本
    ctrl_text = clean_controller_text(utts, controller)
    (outdir / f"{stem}_controller.txt").write_text(ctrl_text + "\n", encoding="utf-8")

    # 输出 3: 管制员音频
    ctrl_audio, merged = cut_controller_audio(audio, turns, controller)
    ctrl_secs = round(len(ctrl_audio) / SR, 1)
    if len(ctrl_audio) > 0:
        write_wav_16k(str(outdir / f"{stem}_controller.wav"), ctrl_audio)

    n_spk = len(set(t["speaker"] for t in turns)) if turns else 1
    cstat = stats.get(controller, {})
    return {
        "file": audio_path.name, "duration_s": round(dur, 1),
        "n_speakers": n_spk, "controller": controller,
        "ctrl_score": cstat.get("score", ""),
        "ctrl_diversity": cstat.get("diversity", ""),
        "ctrl_callsigns": cstat.get("n_callsigns", ""),
        "controller_audio_s": ctrl_secs, "controller_chars": len(ctrl_text),
        "status": "ok",
    }


# ============================================================
# 批量主流程
# ============================================================
INDEX_FIELDS = [
    "file", "duration_s", "n_speakers", "controller",
    "ctrl_score", "ctrl_diversity", "ctrl_callsigns",
    "controller_audio_s", "controller_chars", "status",
]


def main():
    ap = argparse.ArgumentParser(description="ATC 批量处理 (Apple Silicon)")
    ap.add_argument("indir", help="输入音频文件夹 (会递归查找)")
    ap.add_argument("--outdir", default="./atc_out")
    ap.add_argument("--hf-token", default=os.environ.get("HF_TOKEN"))
    ap.add_argument("--model", default="large", choices=["large", "turbo"],
                    help="large=高精度(默认), turbo=快4倍")
    ap.add_argument("--prompt-file", default=None,
                    help="热词 prompt 文件 (build_hotwords.py 生成的 aviation_prompt.txt)")
    ap.add_argument("--language", default="en")
    ap.add_argument("--min-speakers", type=int, default=2)
    ap.add_argument("--max-speakers", type=int, default=None)
    args = ap.parse_args()

    if not args.hf_token:
        sys.exit("需要 HuggingFace token: --hf-token 或环境变量 HF_TOKEN")

    indir = Path(args.indir)
    outdir = Path(args.outdir)
    state = outdir / "_state"
    outdir.mkdir(parents=True, exist_ok=True)
    state.mkdir(exist_ok=True)
    done_log = state / "done.log"
    err_log = state / "errors.log"
    index_csv = outdir / "index.csv"

    prompt = DEFAULT_PROMPT
    if args.prompt_file and Path(args.prompt_file).exists():
        prompt = Path(args.prompt_file).read_text(encoding="utf-8").strip()
        print(f"已载入热词 prompt ({len(prompt)} 字符)")

    model_repo = MODEL_LARGE if args.model == "large" else MODEL_TURBO

    # 收集文件
    files = sorted(p for p in indir.rglob("*")
                   if p.is_file() and p.suffix.lower() in AUDIO_EXTS)
    if not files:
        sys.exit(f"在 {indir} 没找到音频文件")

    # 断点续跑
    done = set()
    if done_log.exists():
        done = set(done_log.read_text(encoding="utf-8").splitlines())
    todo = [f for f in files if f.name not in done]
    print(f"共 {len(files)} 个文件, 已完成 {len(done)}, 待处理 {len(todo)}")
    if not todo:
        print("全部已处理完。")
        return

    # 加载分离模型 (一次)
    print("加载说话人分离模型 ...", flush=True)
    diarizer, dev = load_diarizer(args.hf_token)
    print(f"分离模型就绪 ({dev})。转录模型: {model_repo}\n", flush=True)

    new_index = not index_csv.exists()
    idx_f = open(index_csv, "a", newline="", encoding="utf-8")
    writer = csv.DictWriter(idx_f, fieldnames=INDEX_FIELDS)
    if new_index:
        writer.writeheader()

    t_all = time.time()
    for i, f in enumerate(todo, 1):
        t0 = time.time()
        print(f"[{i}/{len(todo)}] {f.name} ...", end=" ", flush=True)
        try:
            row = process_one(f, diarizer, model_repo, prompt, outdir,
                              args.language, args.min_speakers, args.max_speakers)
            writer.writerow(row)
            idx_f.flush()
            with open(done_log, "a", encoding="utf-8") as d:
                d.write(f.name + "\n")
            print(f"OK  时长{row['duration_s']}s 管制员{row['controller_audio_s']}s "
                  f"({time.time()-t0:.0f}s)", flush=True)
        except Exception as e:
            with open(err_log, "a", encoding="utf-8") as el:
                el.write(f"{f}\n{traceback.format_exc()}\n{'-'*40}\n")
            writer.writerow({"file": f.name, "status": f"ERROR: {e}"})
            idx_f.flush()
            print(f"失败: {e}  (已记录, 继续)", flush=True)
        gc.collect()

    idx_f.close()
    print(f"\n全部完成, 用时 {(time.time()-t_all)/60:.1f} 分钟。")
    print(f"汇总: {index_csv}")
    print(f"失败清单(若有): {err_log}")


if __name__ == "__main__":
    main()
