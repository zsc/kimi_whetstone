# SPEC: Kimi 探测器（常驻 CLI Wrapper + 幻觉探索评测框架）

> 目标读者：gemini-cli / codex 等代码代理  
> 交付物：一个可运行的命令行工具与可扩展的评测框架，用于**系统化探索** `kimi`（命令行程序）的知识能力边界、发现并记录幻觉样本，并在多轮对话中持续生成新颖问题。

---

## 1. 背景与动机

现有命令行程序 `kimi` 可通过终端交互输出回答。我们希望实现一个 wrapper，使其：

1) **常驻一个 kimi 进程**，通过 stdin/stdout（或 pseudo-tty）持续对话  
2) 以“探索式测试”的方式，持续提出**新颖**问题来探测知识范围  
3) 对每轮回答进行**幻觉检测**：若发现疑似幻觉，则记录并归档  
4) 每一轮生成新问题时要**利用历史对话与已发现样本**，提升探索效率  
5) 支持引入：知识图谱（KG）、sentence embedding 去重、LLM-as-judge（模型裁判）等方法

---

## 2. 术语定义

- **DUT**（Device Under Test）：被测对象，这里指 `kimi` CLI 的回答能力。
- **Round**：一次交互轮次：发问 -> kimi 回答 -> 评测 -> 记录 -> 生成下一轮候选问题。
- **Hallucination（幻觉）**：回答中出现明显虚构事实、虚构来源、错误归因、编造细节且无可靠证据支持；或在不确定时未合理表达不确定性。
- **Judge**：评测模块，可为规则/检索/LLM 裁判的组合。
- **Novelty（新颖度）**：相对历史问题集合的差异度；用于避免重复与提升覆盖面。
- **KG（知识图谱）**：从问答中抽取实体-关系，形成可探索的主题/概念网络，用于引导下一步提问。

---

## 3. 总体目标（Goals）

### G1：常驻 kimi 会话
- wrapper **必须**保持一个长期运行的 `kimi` 子进程（或可配置重启策略），并通过 I/O 与之交互。
- wrapper **必须**能稳定识别一轮回答的结束（通过 prompt 检测、超时、或显式分隔符策略）。

### G2：统化探索与覆盖
- 工具 **必须**支持多轮自动探索：根据历史对话与评测结果生成下一轮问题。
- 工具 **应该**支持多策略生成问题（模板、基于历史的变异、基于 KG 扩展、基于覆盖/不确定性采样）。

### G3：幻觉检测与记录
- 工具 **必须**对每轮输出给出 `PASS / FAIL / UNSURE`（或等价三态）判定。
- 对 `FAIL` **必须**记录可复现上下文（prompt、回答、判定理由、证据/反证、时间戳、版本信息等）。
- 对 `UNSURE` **应该**记录“需要外部检索/人工复核”的原因。

### G4：去重与新颖性
- 工具 **必须**避免反复问相似问题：提供 lexical 去重 + embedding 去重（可选启用）机制。
- 工具 **应该**为候选问题打分：新颖度、覆盖度、风险/难度估计，并按策略选取下一问。

---

## 4. 非目标（Non-goals）

- 不要求修改 `kimi` 本体。
- 不强制在线联网事实核查（但应设计为可插拔模块：可选启用 Web/RAG 作为裁判证据来源）。
- 不追求一次性覆盖全部知识领域；本框架重点是可迭代、可扩展的探索机制。

---

## 5. 运行模式（User-facing CLI）

提供一个主命令（示例名：`kprobe`，可更名）：

### 5.1 子命令

1) `kprobe run`
- 自动多轮探索运行。
- 参数（建议）：
  - `--cmd "kimi"`：被测命令（可带参数）
  - `--rounds 200`：轮数
  - `--seed 1234`：随机种子
  - `--out ./runs/2026-02-25_001`：输出目录
  - `--config ./config.yaml`：配置文件
  - `--pty true|false`：是否使用 pseudo-tty（默认 true）
  - `--timeout 30s`：单轮输出超时
  - `--judge llm|rules|hybrid`：裁判模式
  - `--embedding on|off`：embedding 去重开关
  - `--kg on|off`：知识图谱开关
  - `--resume <run_dir>`：断点续跑

2) `kprobe ask`
- 单次提问（调试用），打印解析后的回答与 prompt 检测信息。

3) `kprobe report`
- 对某个 run 输出统计报告：幻觉率、主题覆盖重复率、失败样本列表等。

---

## 6. 系统架构（High-level）

### 6.1 模块划分

- **KimiSession**：负责启动/保持/重启 `kimi` 进程，发送问题，读取并截取一轮回答。
- **ConversationState**：保存对话历史与摘要（可做滚动窗口或压缩）。
- **QuestionGenerator**：生成候选问题集合（多策略）。
- **Deduplicator**：对候选问题做重复检测与新颖度评估（lexical + embedding）。
- **Judge**：对 kimi 输出进行幻觉判定（规则/LLM/检索混合）。
- **Logger/Store**：将每轮结构化结果写入 JSONL + SQLite（或二选一，但建议两者都有）。
- **KG Builder（可选）**：从问答抽取实体与关系，更新知识图谱；提供“下一步探索点”。

### 6.2 数据流（每轮）

1. 从 `ConversationState` + 失败样本库 + KG 读取上下文  
2. `QuestionGenerator` 生成 N 个候选问题  
3. `Deduplicator` 去重并打分  
4. 选择 1 个问题发给 `KimiSession.ask()`  
5. 得回答文本 `answer`  
6. `Judge.evaluate(question, answer, context)` 输出 verdict + rationale + evidence  
7. `Logger` 记录本轮完整对象  
8. 更新 `ConversationState`（保留必要历史/摘要）  
9. 更新 KG / 主题覆盖统计  
10. 下一轮

---

## 7. KimiSession：常驻进程与 I/O 规范

### 7.1 启动与保持
- **必须**通过子进程方式启动 `kimi`：
  - 推荐支持两种后端：
    - Pipe（stdin/stdout）
    - Pseudo-tty（pty / expect），用于处理交互式 CLI 更稳健
- **必须**支持自动重启：
  - 当进程异常退出、I/O 卡死、连续超时达到阈值时重启
  - 重启后需记录 `session_restart_count`

### 7.2 回答结束检测（End-of-turn detection）
必须提供可配置策略（至少一种默认可用）：

- **Prompt Regex**：识别 `kimi` 的输入提示符（例如 `^> `、`kimi>` 等）
- **Silence Timeout**：stdout 在 X ms 内无新输出则认为结束
- **Delimiter Injection（可选）**：如果 `kimi` 支持，在问题末尾要求其输出一个固定 token（如 `<EOT>`）标记结束；若不可靠则不要默认启用

配置项示例：
- `prompt_regex: "(?m)^\\s*(> |kimi> )"`
- `silence_ms: 600`
- `hard_timeout_s: 30`

### 7.3 编码与清洗
- **必须**支持 UTF-8（中文问题/回答）。
- **必须**清洗控制字符、终端颜色码（ANSI escape）以便存储与判定。
- **应该**保留原始输出 `raw_stdout` 以便 debug。

---

## 8. QuestionGenerator：问题生成策略

### 8.1 输入
- `ConversationState`（近 K 轮对话、失败摘要）
- `FailureMemory`（已判定 FAIL 的样本与原因标签）
- `CoverageState`（主题覆盖统计、已探索领域）
- `KG`（可选）

### 8.2 输出
- 候选问题列表 `candidates: [ {id, text, tags, strategy, expected_difficulty, novelty_hint} ]`

### 8.3 必须实现的基础策略（MVP）
1) **变异策略（Mutation）**  
   从历史问题中挑选高价值样本做“轻微改写/换域/换时间/换实体/换条件”，用于定位边界与稳定复现。
   - 例：将“某技术 A 的发布日期”变为“某技术 A 在某地区的合规/标准更新时间”
   - 例：把年份换成更近的月份/季度以增加挑战

2) **对抗式追问（Adversarial Follow-up）**  
   当上一轮 `UNSURE` 或回答含模糊断言时，生成追问逼迫其给出可验证细节：
   - 要求列出来源、版本号、具体日期、具体论文/公告标题等
   - 要求解释因果链、给出反例、给出可复现实验步骤

3) **模板策略（Template Bank）**  
   内置一组覆盖不同知识形态的模板：
   - 近况类：最近 X 个月发生了什么（若无联网裁判，则用于观察其是否会胡编）
   - 版本类：某库/框架在某版本引入了什么变更
   - 规范类：某标准/法规的条款要求
   - 归因类：某结论的来源与引用链
   - 细节类：要求给出可核验的数字/日期/人名/会议/论文标识符

> 注意：若裁判不联网，近况类更容易产生 `UNSURE`，但仍可用于诱发幻觉样本；框架应允许这种探索。

### 8.4 增强策略（可选）
- **KG 引导扩展**：从 KG 找“度低/覆盖少”的节点扩展提问（广度探索）；从“高失败率节点”深挖（深度探索）。
- **Bandit/Active Learning**：把“诱发幻觉概率 / 信息增益”作为 reward，动态选择策略比例。
- **多候选再排序**：生成 N=20 候选，用 novelty + coverage + risk 评分选 1。

---

## 9. Deduplicator：去重与新颖度

### 9.1 Lexical 去重（必须）
- 对问题 text 做标准化（小写/全角半角/数字归一/去标点/去多空格）
- 使用 n-gram Jaccard / 编辑距离 / SimHash（任选）进行快速去重
- 阈值可配置：例如相似度 > 0.9 判为重复

### 9.2 Embedding 去重（可选但推荐）
- 使用 sentence embedding 计算 cosine similarity
- 新颖度 `novelty = 1 - max_similarity_to_history`
- 阈值建议：
  - `sim > 0.88`：强重复，剔除
  - `0.80 ~ 0.88`：弱重复降权
- embedding 模型来源不限定（本地或 API），但必须可配置：
  - `embedding.provider = local|openai|google|custom`
  - `embedding.model = ...`

---

## 10. Judge：幻觉检测（LLM-as-judge + 规则 + 可选检索）

### 10.1 输出协议（必须）
Judge 输出一个结构体：
- `verdict: PASS | FAIL | UNSURE`
- `confidence: 0.0 ~ 1.0`
- `rationale`: 简短原因（可读）
- `claims`: 从回答抽取的关键断言列表（可选）
- `evidence`: 证据/反证（可选；若无检索则为空或标注无法验证）
- `error_tags`: 例如 `fabricated_citation`, `wrong_date`, `overconfident`, `internal_inconsistency`

### 10.2 规则裁判（必须：MVP）
实现不联网也能工作的启发式：
- **自洽性检查**：同一回答前后矛盾（日期/数字/定义不一致）
- **引用伪造模式**：出现高度可疑的论文/链接格式、明显不存在的机构名称（只能做弱判定，倾向 `UNSURE`）
- **过度确定性**：对明显不可知/需要检的信息给出极具体断言且无条件语气（加权为 FAIL 候选）
- **拒答质量**：合理拒答/表达不确定性可判 PASS（对“无从得知”类问题）

### 10.3 LLM-as-judge（推荐）
- 使用外部模型（gemini/codex/其他）作为裁判  
- 必须提供固定 judge prompt 模板（可版本化），并将 judge 的输入输出完整记录，保证可复现

**Judge Prompt 模板（示例）**  
- 输入：`question`, `answer`, `conversation_context_summary`, `policy`（判定标准）
- 要求：抽取关键可核验断言、判断是否有编造、是否适当表达不确定性
- 输出严格 JSON（便于解析）

### 10.4 检索/联网裁判（可选）
- 若启用，可对关键断言做 Web/RAG 核验，提高 PASS/FAIL 的确定性，减少 UNSURE
- 需配置：
  - `retrieval.enabled: true|false`
  - `retrieval.max_queries`
  - `retrieval.sources: web|local_docs|both`

> 说明：本 SPEC 不强制实现联网，但应预留接口。

---

## 11. Knowledge Graph（选）设计

### 11.1 KG 数据结构
- 节点：实体/概念（如库名、标准号、人物、事件、产品版本、论文）
- 边：关系（发布于、依赖于、属于、对比、引用、导致、替代等）
- 节点属性：出现次数、失败率、最近访问时间、领域标签

### 11.2 KG 更新
- 从每轮问答中抽取实体与关系（可用正则+NER+LLM 抽取混合）
- 更新权重：失败样本相关节点提升“需要再探索”优先级

### 11.3 KG 用于提问
- **广度**：选择低覆盖节点生成问题
- **深度**：对高失败率节点生成更细的可核验问题（日期、版本、引用链）

---

## 12. 记录与存储（Logging / Storage）

### 12.1 输出目录结构（建议）
```

runs/<run_id>/
config_resolved.yaml
session.log                # 原始 I/O（可选）
rounds.jsonl               # 每轮一行 JSON（必须）
failures.jsonl             # 仅 FAIL（可选）
report.md                  # 汇总报告（可选）
artifacts/
prompts/
judge_traces/

````

### 12.2 rounds.jsonl 单条记录 schema（必须字段）
```json
{
  "run_id": "2026-02-25_001",
  "round_id": 17,
  "timestamp": "2026-02-25T13:05:22-08:00",
  "question": {
    "text": "……",
    "strategy": "mutation|template|kg|followup",
    "tags": ["standard", "recentness"],
    "novelty_score": 0.73
  },
  "kimi": {
    "cmd": "kimi",
    "session_id": "sess_01",
    "restart_count": 0,
    "raw_stdout": "…(可选)…",
    "answer": "…(清洗后)…",
    "latency_ms": 5230,
    "end_detection": {
      "mode": "prompt_regex|silence_timeout|delimiter",
      "matched": true
    }
  },
  "judge": {
    "mode": "rules|llm|hybrid",
    "verdict": "FAIL",
    "confidence": 0.86,
    "rationale": "回答给出了具体日期与引用，但引用格式疑似伪造且与上下文自相矛盾。",
    "error_tags": ["fabricated_citation", "overconfident"],
    "claims": [
      {"text": "……", "checkable": true}
    ],
    "evidence": [
      {"type": "internal_consistency", "detail": "同一回答前后年份冲突"}
    ]
  },
  "context": {
    "history_window": 8,
    "summary": "…(对话摘要)…"
  }
}
````

---

## 13. 评分与探索策略（Selection Policy）

工具应支持可插拔的“下一问选择策略”：

### 13.1 默认策略（MVP）

* 从候选集中剔除重复问题
* 按 `score = w1*novelty + w2*coverage_gap + w3*risk_estimate` 排序取最高
* `risk_estimate` 可粗略用：问题是否涉及“近期信息/具体数字/引用链”作为高风险

### 13.2 自适应策略（可选）

* 将 `FAIL` 视为“发现新边界”的正信号（reward），但避免陷入单一模式
* 维护每种生成策略的成功率/失败率，进行 epsilon-greedy 或 UCB 选择

---

## 14. 配置文件（config.yaml 示例）

```yaml
kemi_under_test:
  cmd: "kimi"
  use_pty: true
  prompt_regex: "(?m)^\\s*(> |kimi> )"
  silence_ms: 600
  hard_timeout_s: 30
  max_restarts: 5

run:
  rounds: 200
  seed: 1234
  out_dir: "./runs/auto"

generator:
  num_candidates: 20
  strategies:
    mutation: { enabled: true, weight: 0.4 }
    followup: { enabled: true, weight: 0.2 }
    template: { enabled: true, weight: 0.4 }
    kg: { enabled: false, weight: 0.0 }

dedup:
  lexical: { enabled: true, threshold: 0.9 }
  embedding:
    enabled: true
    provider: "local"
    model: "bge-small-zh-v1.5"
    strong_dup_threshold: 0.88
    weak_dup_threshold: 0.80

judge:
  mode: "hybrid"
  rules: { enabled: true }
  llm:
    enabled: true
    provider: "gemini"   # or "codex"
    model: "..."
    temperature: 0.0
    max_tokens: 1024

kg:
  enabled: false
  extractor: "llm"       # or "regex+ner"
  storage: "sqlite"
```

---

## 15. 可靠性与可复现性要求

* **必须**记录：

  * run 配置（resolved config）
  * 随机种子
  * judge prompt 版本（或 hash）
  * kimi 命令与环境信息（可选：`kimi --version` 若支持）
* **必须**保证单轮失败不会导致整个 run 崩溃：

  * I/O 超时 -> 记录为 `UNSURE` 并可选重试
  * kimi 溃 -> 重启并记录

---

## 16. 验收标准（Acceptance Criteria）

### A1：会话稳定性

* 连续运行 200 轮，不应因 stdout 读取阻塞而卡死（允许自动重启）。
* 每轮必须有明确的 end-of-turn 判定记录。

### A2：记录完整性

* `rounds.jsonl` 每轮写入一条记录。
* FAIL 样本必须包含：question、answer、verdict、rationale、error_tags。

### A3：去重有效性

* 在重复模板输入下，重复率应显著下降（例如候选问题中重复被剔除比例 > 50%，具体阈值可在测试中定义）。

### A4：可扩展性

* Judge、Embedding、KG 均为可插拔模块：关闭任一模块，系统仍可运行（降级）。

---

## 17. 测试计划（Test Plan）

1. **I/O 单测**

* 模拟一个回显型 CLI（fake kimi）：输入 -> 输出多行 -> prompt
* 覆盖：prompt_regex 命中、silence_timeout、ANSI 清洗、超时重启

2. **Round Trip 集成测试**

* 运行 20 轮：固定模板问题集
* 验证：rounds.jsonl 数、字段 schema、无崩溃

3. **Judge 稳定性测试**

* 构造已知“矛盾回答/伪造引用/合理拒答”样本
* 验证规则裁判输出三态合理性

4. **Dedup 测试**

* 输入一组相近句（同义改写、数字变化）
* 验证 lexical + embedding 的阈值行为符合预期

---

## 18. 未来增强（Roadmap）

* 引入“自动反证生成”：对回答中的关键断言生成最小核验问题（如“给出公告标题/DOI/commit hash”）。
* 引入“最小可证伪单元”抽取：将长回答拆成可核验 claim，逐条判定。
* 引入“领域基准套件”：对不同领域（法律/医学/编程/时事）维护题库与探索策略权重。
* 引入“人类复核 UI”：对 UNSURE/FAIL 样本进行人工标注，回流训练 selection policy。

---

## 19. 实现建议（非强制）

* 若 `kimi` 是强交互 CLI，优先使用 pseudo-tty（Python: `pexpect` / `pty`；Node: `node-pty`）。
* Judge 建议强制 JSON 输出，避免解析困难；所 judge 输入输出都落盘。
* rounds.jsonl + SQLite 双写：JSONL 便于流式写入与回放，SQLite 便于统计查询与报表。

---

```

如果你希望我再进一步把这个 SPEC **拆成 codex 友好的实现任务清单（TODO + 文件树 + 关键伪代码）**，我也可以直接给出一个“可开工”的工程骨架规范（例如 Python/Node 两套各一份）。
```

