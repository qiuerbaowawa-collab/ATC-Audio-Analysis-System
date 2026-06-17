# ATC 批量转录 + 管制员音频/文本切分 — 落地运行手册

**目标**：把 600+ 个、共几十小时的 ATC 录音，高精度转成文本，并**只切出管制员的音频和文本**。
**机器**：Apple M2 Pro / 16GB / macOS Ventura 13.2.1，全程本地，不依赖云 API。

> 这是为 Apple Silicon 优化的批量主力版（mlx-whisper）。若你在 NVIDIA/CPU
> 或想以库的方式调用，仓库里还有一套 `../`（faster-whisper）的流水线版。

文件清单：
- `atc_batch.py` —— 主程序（批量、断点续跑、切音频、**多信号管制员判定**）
- `build_hotwords.py` —— 从你的初步文本提取呼号/航路点，生成热词（提精度的关键）
- `icao_abbrev.py` —— **ICAO 缩写规则**（口语航司→三字码、拼读字母点位→缩写），两个脚本共用
- `requirements.txt`
- `examples/` —— 用你这批初识别文本（609 个文件）生成的 `hotwords.txt` / `aviation_prompt.txt`，可直接参考或使用

### ICAO 缩写规则（按你的要求）

`icao_abbrev.py` 把口语形式按 ICAO 规则归一成标准缩写，呼号识别和输出文本都用它：

| 输入（口语/分写） | 输出（ICAO 缩写） |
|---|---|
| china eastern 523 | `CES 523` |
| china southern 648 | `CSN 648` |
| air china 134 / japan 11 / air canada 407 | `CCA 134` / `JAL 11` / `ACA 407` |
| 等待点 lima 4 / papa 9 | `L4` / `P9` |
| 分写的滑行道 L 13 / P 10 | `L13` / `P10` |
| QNH 1013 / ILS 27 | 原样保留（**不**当成呼号） |

航司映射表（china southern→CSN 等）和拼读字母表都在 `icao_abbrev.py` 顶部，
按需增删。`*_controller.txt`、`*_full.txt`、`index.csv` 里的呼号/点位都是缩写形式。

---

## 整体流程（四步）

```
[你的初步文本]──► build_hotwords.py ──► aviation_prompt.txt(热词)
                                              |
[600个音频文件] ──────────────────────────────┼──► atc_batch.py
                                              v
                          每个文件输出 3 样:
                          (1) *_full.txt        全员时间线(带角色)
                          (2) *_controller.txt  管制员纯文本
                          (3) *_controller.wav  管制员音频(只有管制员说话)
                          + index.csv 汇总(含管制员判定得分, 可审计)
```

为什么高精度：`large-v3` 模型 + **把你历史文本里的真实呼号/航路点注入 Whisper**。
呼号识别错误是 ATC 转录最大的痛点，热词注入对这一项提升最明显。

### 管制员是怎么判出来的（升级版，关键）

不再单靠"管制词 vs 飞行员词"计数——**飞行员要复诵指令**（复诵里也带
climb/descend/cleared），单纯计数容易把话多的飞行员误判成管制员。现在综合四个信号、
z-score 加权后取最高分（权重见 `atc_batch.py` 的 `ROLE_WEIGHTS`）：

1. **交谈对象多样性**（最强）：管制员和每个飞行员都对话，飞行员只和管制员对话。
2. **呼号多样性**：管制员叫很多不同呼号，每个飞行员只用自己一个。
3. **指令话术占比**：管制词 vs 飞行员复诵/请求词（辅助）。
4. **频道主导度**：轮次 + 说话时长。

每个说话人的得分、交谈对象数、呼号数都写进 `index.csv`，判错时可直接看为什么。

---

## 一、安装（一次性）

```bash
# 1. ffmpeg(音频解码必需)
brew install ffmpeg
ffmpeg -version

# 2. Python 环境(推荐 miniforge 的 conda)
brew install miniforge
conda init zsh        # 之后重开终端
conda create -n atc python=3.11 -y
conda activate atc

# 3. 依赖
pip install -r requirements.txt

# 4. HuggingFace token + 接受 pyannote 条款(不做会报错)
#    a) 打开 https://huggingface.co/pyannote/speaker-diarization-3.1 点 Agree
#       顺带 https://huggingface.co/pyannote/segmentation-3.0 也 Agree
#    b) https://huggingface.co/settings/tokens 建一个 Read token
export HF_TOKEN="hf_你的token"     # 建议写进 ~/.zshrc
```

---

## 二、第 1 步：用你的初步文本生成热词

把那份初步识别文本（单个 .txt/.srt/.json 或一整个文件夹）交给提取器：

```bash
conda activate atc
python build_hotwords.py /path/to/你的初步文本    # 文件或文件夹都行
```

生成两样东西：
- `hotwords.txt` —— 抽出来的呼号/航路点/高频词清单，**请打开扫一眼，把误抓的删掉、漏的补上**
- `aviation_prompt.txt` —— 一行式 prompt，下一步直接用（已自动去重 + 限制 ~180 词，
  防止超过 Whisper 的 ~224 token 上限把后面的真热词挤掉）

> 这一步直接决定精度。花 5 分钟人工校一下 hotwords.txt 很值。

---

## 三、第 2 步：先拿 3~5 个文件试跑，确认效果

**别一上来就跑 600 个。** 先建个小测试文件夹：

```bash
mkdir test_in
cp /你的音频目录/某几个文件.wav test_in/

python atc_batch.py test_in --outdir test_out --prompt-file aviation_prompt.txt
```

打开 `test_out/` 检查：
- `*_controller.wav` 用播放器听一下，是不是只剩管制员的声音
- `*_controller.txt` 看转录准不准、呼号对不对
- `*_full.txt` 看角色判定对不对（谁被标成 CONTROLLER）
- `index.csv` 看 `ctrl_score / ctrl_diversity / ctrl_callsigns`，判错时一眼看出原因

**如果管制员被认错了**：先看 index.csv 的得分；多半是录音里管制员特征不明显，
可调 `atc_batch.py` 顶部的 `ROLE_WEIGHTS`（如提高 diversity 权重）或补充
`CONTROLLER_KEYWORDS`。
**如果说话人切得太碎/太粗**：加 `--max-speakers 6` 之类的上限。

---

## 四、第 3 步：正式批量跑全部 600 个

```bash
python atc_batch.py /你的全部音频目录 \
    --outdir atc_out \
    --prompt-file aviation_prompt.txt
```

- **断点续跑**：中途 Ctrl+C 或断电，重跑同一条命令会自动跳过已完成的，从断点继续。
- **不会因一个坏文件崩**：单文件出错记录到 `atc_out/_state/errors.log`，继续跑下一个。
- **进度**：每个文件实时打印 OK/失败 + 耗时。
- **汇总**：`atc_out/index.csv`（每个文件时长、说话人数、管制员是谁+得分、管制员音频秒数等）。

### 模型选择（速度 vs 精度）
- 默认 `--model large` = `large-v3`，**高精度**，但慢。
- 加 `--model turbo` = `large-v3-turbo`，**快约 4 倍**，英文精度只略低，适合先快速跑一遍全量。

---

## 五、关于运行时间（诚实预期）

几十小时音频 + 600 文件，在 M2 Pro 上是**几个小时到一两天**的量级：
- 转录（large-v3，走 GPU）约 3~6 倍速，1 小时音频约 10~20 分钟。
- 说话人分离（pyannote on MPS）是另一个大头，长音频更慢。

**建议**：
1. 第一遍先用 `--model turbo` 把 600 个全过一遍拿到结果；需要更高精度的再用 large 重跑
   （删掉 `_state/done.log` 里对应行即可重做该文件）。
2. 直接挂着**过夜跑**。有断点续跑，分几晚跑完也没问题。
3. 单文件若超过约 30 分钟，先切短（16GB 内存下长音频做分离会吃紧）：
   ```bash
   ffmpeg -i long.wav -f segment -segment_time 900 -c copy long_%03d.wav
   ```

---

## 六、输出文件说明

| 文件 | 内容 |
|---|---|
| `<名>_controller.wav` | **只含管制员说话的音频**（各段拼接，16k 单声道，段间 0.3s 静音） |
| `<名>_controller.txt` | 管制员纯文本，去标签、融合、全英文标点、术语强制纠正 |
| `<名>_full.txt` | 完整时间线，每行带时间戳 + SPEAKER_xx + 角色(CONTROLLER/PILOT) |
| `index.csv` | 全部文件汇总表（含管制员判定得分/交谈对象数/呼号数） |
| `_state/done.log` | 已完成清单（断点续跑用，别删） |
| `_state/errors.log` | 失败文件 + 报错详情 |

切音频参数在 `atc_batch.py` 顶部可调：`PAD`（补边 0.15s）、`MERGE_GAP`（合并阈值 0.6s）、`SILENCE`（拼接静音 0.3s）。

---

## 七、自检（无需模型 / GPU）

仓库已带离线单元测试，验证管制员判定（含"复诵陷阱"）、呼号抽取、切分参数逻辑：

```bash
cd ..            # 到 backend/
python -m pytest tests/ -v
```

---

## 八、常见问题

- **报 "分离模型加载失败"**：99% 是没在网页点接受 pyannote 条款，或 token 没生效。回安装第 4 步。
- **管制员音频里混进飞行员**：先看 `index.csv` 的得分和 `*_full.txt` 角色对不对；
  管制员特征不明显时调 `ROLE_WEIGHTS` 或补 `CONTROLLER_KEYWORDS`。
- **内存告警/变卡**：关掉 Chrome 等；改用 `--model turbo`；长文件先切段。
- **某些文件失败**：看 `errors.log`，多半是音频损坏，单独处理即可，不影响其余。

---

## 九、想再往上做（可选）

`*_full.txt` 和 index.csv 已是结构化数据，后续要做 ICAO 英语评分 / Readback 正确率 /
标准通话符合率，可再接一层 LLM 分析。需要时告诉我。
