# RAG-Eval

课程作业 4.1：对一份 PDF 做语义检索问答（RAG），并评测它。文档是 NVIDIA 截至 2024 年 7 月 28 日的季度 10-Q，共 80 页。

仓库里有两个系统和一套评测：

- **基线**：按作业规定实现。unstructured 解析，tiktoken 切成 300–500 token，text-embedding-3-small，
  Chroma（余弦），取前 5 段并过滤相似度低于 0.5 的段落，由 LLM 根据检索结果作答。
- **改进后的系统**：表格行保持完整并带着列标题，每个段落带上它在文档里的位置，检索到一段就读它所在的小节。
  embedding 和切块大小不变。
- **评测**：不用题目的检查、程序生成的探针、按位置抽样的书面问题。

在 80 道此前没有用过的测试题上，改进后的系统取回答案所在段落的有 75 道，基线 40 道；回答完全正确的有 76 道。
方法、全部结果和局限见 [REPORT.md](REPORT.md)，逐步的实验记录见 [RESULTS.md](RESULTS.md)。

## 安装和运行

```powershell
cd "C:\Users\IHAVE\Python Projects\RAG-Eval"
.venv\Scripts\Activate.ps1
$env:OPENROUTER_API_KEY = "<key>"     # 或 OPENAI_API_KEY
python -m pytest tests                # 离线测试，不需要 key
```

基线：

```powershell
python -m rag_eval ingest
python -m rag_eval ask "What was Data Center revenue in Q2 fiscal 2025?" --retriever dense
```

改进后的系统：

```powershell
$env:RAG_PARSER = "layout"; $env:RAG_CONTEXT = "1"; $env:RAG_PROMPT_SET = "general"
$env:RAG_TRANSLATE = "1"; $env:RAG_CHAT_MODEL = "anthropic/claude-haiku-5.5"
python -m rag_eval ingest
python -m rag_eval ask "数据中心收入是多少？" --retriever expanded --system general
```

`layout` 解析的结果已缓存在 `data/unstructured_tables_elements.json`；重新解析需要 Poppler 和 Tesseract。
所有模型调用缓存在 `data/llm_cache.sqlite`，重跑已有的结果不花钱。

## 评测

```bash
python scripts/checks.py unstructured layout       # 不用题目的检查：解析、分块、小节、标题检索
python -m rag_eval.probes auto                     # 从 PDF 生成探针（表格单元格、句子填空）
python -m rag_eval.probes auto-retrieve expanded   # 探针：检索，程序评分
python -m rag_eval.probes auto-answers expanded    # 探针：回答，按数字是否原样给出评分
bash scripts/located_retrieval.sh test2            # 书面测试题：各系统的检索，程序评分
python scripts/located_retrieval_report.py test2
python scripts/ten_questions.py                    # 作业要求的十个问题，两个系统的回答对照
```

书面问题的抽样、出题和复核流程写在 `rag_eval/located.py` 的开头，给出题者和复核者的说明在 `benchmark_located/` 里。

## 环境变量

| 变量 | 作用 | 默认 |
|---|---|---|
| `RAG_PARSER` | 解析方式：`unstructured`（基线）或 `layout`（改进后的系统） | `unstructured` |
| `RAG_CONTEXT` | `1`：给每个段落加位置标签，并建双重索引 | 关 |
| `RAG_PROMPT_SET` | 回答提示：`general` 是只讲一条原则的版本 | `tuned` |
| `RAG_TRANSLATE` | `1`：问题用了文档里没有的文字系统时先翻译 | 关 |
| `RAG_CHAT_MODEL`、`RAG_EMBED_MODEL` | 回答模型和 embedding 模型 | `gpt-4.1-mini`、`text-embedding-3-small` |
| `RAG_THRESHOLD` | 基线的固定相似度阈值 | `0.5` |
| `RAG_PDF`、`RAG_DATA_DIR` | 换一份文档运行，产物放在另一个目录 | `data/source.pdf`、`data` |

## 目录

| 路径 | 内容 |
|---|---|
| `rag_eval/ingest.py` | 解析、表头、位置标签、分块、建索引 |
| `rag_eval/retrieve.py`、`rag_eval/sections.py` | 检索、双重索引、相对阈值、按小节读取 |
| `rag_eval/answer.py` | 回答 |
| `rag_eval/located.py` | 书面问题：抽样、组装、程序评分 |
| `rag_eval/probes.py` | 程序生成的探针和按数字评分 |
| `scripts/` | 检查、运行和汇总结果的脚本 |
| `benchmark_located/` | 书面问题、探针、出题和复核的说明、规程 |
| `results_located/` | 逐题结果，十个问题的问答对照 |
| `data/` | PDF、解析和分块的产物 |
| `tests/` | 离线测试 |

仓库里还有更早的一套评测（`benchmark/`、`benchmark_v2/`、`benchmark_v3/`、`results*/`、`pipelines/`）和相应的代码，
记录在 RESULTS.md 的第 1 到 21 节。
