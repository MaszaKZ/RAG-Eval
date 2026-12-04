# RAG-Eval

课程作业 4.1：对一份 PDF 做语义检索问答（RAG），并评测它。文档是 NVIDIA 截至 2024 年 7 月 28 日的季度 10-Q，共 80 页。

仓库里有两个系统和一套评测：

- **基线**：按作业规定实现。unstructured 解析，tiktoken 切成 300–500 token，text-embedding-3-small，
  Chroma（余弦），取前 5 段并过滤相似度低于 0.5 的段落，由 LLM 根据检索结果作答。
- **改进后的系统**：表格行保持完整并带着列标题，每个段落带上它在文档里的位置；相似度最高的 20 个段落由一个小模型挑出写着答案的那些，再读它们所在的小节。
  embedding 和切块大小不变。
- **评测**：不用题目的检查、程序生成的探针、按位置抽样的书面问题。

在 80 道此前没有用过的测试题上，改进后的系统取回答案所在段落的有 75 道，基线 40 道；回答完全正确的有 76 道。
方法、全部结果和局限见 [REPORT.md](REPORT.md)，逐步的实验记录见 [RESULTS.md](RESULTS.md)。

## 安装

```powershell
.venv/Scripts/Activate.ps1
pip install -e .                      # 安装 rag-eval 命令；依赖见 pyproject.toml
$env:OPENROUTER_API_KEY = "<key>"     # 或 OPENAI_API_KEY
python -m pytest tests                # 离线测试，不需要 key
```

改进后的系统要用 unstructured 的高精度解析，需要另外安装 Poppler 和 Tesseract，
并用 `RAG_POPPLER_BIN`、`RAG_TESSERACT_DIR` 指出它们的位置。作业这份 PDF 的解析结果已经缓存在 `data/` 里，不装也能运行。
`requirements-lock.txt` 是开发时那台机器上的完整版本清单。

## 命令行

提问：

```powershell
rag-eval                                        # 进入提问：之后每输入一行就是一个问题
rag-eval ask What was Data Center revenue?      # 一个问题，可以不加引号
rag-eval ask "第一个问题" "第二个问题"          # 几个问题，各自加引号
rag-eval ask -f questions.txt                   # 文件里每行一个问题，# 开头的行跳过
rag-eval ask --compare ...                      # 同一个问题，基线和改进后的系统各答一次
rag-eval ask --sources ...                      # 同时打印回答引用的段落原文
rag-eval ask --json ...                         # 结果以 JSON 输出，供脚本使用
```

问题和操作是分开的。直接运行 `rag-eval` 之后，输入的每一行都当作问题原样处理，索引只加载一次；
以 `/` 开头的行是操作：`/compare`、`/sources` 开关对照和引用段落，`/info`、`/help`、`/quit`。
在命令行上不加引号时，命令之后的词合成一个问题；问题里有 `$`、`&`、`|`、`;`、括号这些终端自己会解释的符号时，
加引号，或者进入提问之后再输入。

每个回答后面一行是它引用的页码和这次读了多少个段落。

其他命令：

```powershell
rag-eval info                                   # 当前是哪份文档、哪个系统，索引建了没有
rag-eval build                                  # 解析、分块、建索引
rag-eval check                                  # 不用题目的检查
rag-eval probes --answers 30                    # 生成探针，评检索，并抽 30 个评回答
rag-eval probes --short                         # 另外生成短问题探针并评检索
```

换一份文档：

```powershell
rag-eval --pdf report.pdf --doc "某公司 2024 年年报" build
rag-eval --pdf report.pdf ask "员工有多少人？"
rag-eval --pdf report.pdf check
```

索引默认放在 `data_other/<文件名>`，要放在别处用 `--data-dir DIR`。
`--doc` 只在 `build` 时需要：这句说明写在数据目录的 `description.txt` 里，之后的命令会读它。

`--preset`、`--pdf`、`--data-dir`、`--doc` 写在命令前后都可以。`--preset` 选系统：`improved`（默认）或 `baseline`。
命令行选项只是替你设好"环境变量"一节里的变量，已经设置的变量不会被覆盖。
文档不存在、索引没建、没有 API key 时，命令给出一行说明和下一步该运行的命令；加 `--debug` 看完整的错误。
所有模型调用缓存在 `data/llm_cache.sqlite`，重跑已有的结果不花钱。
`python -m rag_eval` 下还保留着早期实验用的命令。

## 评测

```bash
python scripts/checks.py unstructured layout       # 不用题目的检查，几种解析并排比较
python -m rag_eval.probes auto                     # 从 PDF 生成探针（表格单元格、句子填空）
python -m rag_eval.probes auto-retrieve picked     # 探针：检索，程序评分
python -m rag_eval.probes auto-answers picked      # 探针：回答，按数字是否原样给出评分
python -m rag_eval.probes short                    # 由句子填空生成不超过 15 个词的短问题
python -m rag_eval.probes short-retrieve picked    # 短问题：检索，程序评分
python -m rag_eval.probes typos                    # 带错别字的短问题：由短问题生成
python -m rag_eval.probes typo-retrieve picked     # 检索，程序评分
python -m rag_eval.probes absent                   # 文档答不了的问题：取自其他文件的表格探针
python -m rag_eval.probes absent-answers picked _improved   # 作答，看是否说明文档里没有
python -m rag_eval.probes premise                  # 问题里带着错的数字：由句子填空生成
python -m rag_eval.probes premise-answers picked _improved  # 作答，看是否给出文档印着的数字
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
| `RAG_UNITS` | `paragraph`：段落里的每个自然段、每张表的各行另建一个向量，段落凭其中最高的分数被找到（`part`：只在标题处切开） | 关 |
| `RAG_PROMPT_SET` | 回答提示：`general` 是只讲一条原则的版本 | `tuned` |
| `RAG_TRANSLATE` | `1`：问题用了文档里没有的文字系统时先翻译 | 关 |
| `RAG_CHAT_MODEL`、`RAG_EMBED_MODEL` | 回答模型和 embedding 模型 | `gpt-4.1-mini`、`text-embedding-3-small` |
| `RAG_PICK_MODEL` | 改进后的系统里从前 20 个段落中挑选的模型 | `google/gemini-3.8-flash` |
| `RAG_THRESHOLD` | 基线的固定相似度阈值 | `0.5` |
| `RAG_PDF`、`RAG_DATA_DIR` | 换一份文档运行，产物放在另一个目录 | `data/source.pdf`、`data` |

## 目录

| 路径 | 内容 |
|---|---|
| `rag_eval/ingest.py` | 解析、表头、位置标签、分块、段内检索单元、建索引 |
| `rag_eval/retrieve.py`、`rag_eval/sections.py` | 检索、双重索引、相对阈值、挑选、按小节读取 |
| `rag_eval/answer.py` | 回答 |
| `rag_eval/located.py` | 书面问题：抽样、组装、程序评分 |
| `rag_eval/probes.py` | 程序生成的探针和按数字评分 |
| `rag_eval/checks.py` | 不用题目的检查 |
| `rag_eval/cli.py` | `rag-eval` 命令 |
| `scripts/` | 运行和汇总结果的脚本 |
| `benchmark_located/` | 书面问题、探针、出题和复核的说明、规程 |
| `results_located/` | 逐题结果，十个问题的问答对照 |
| `data/` | PDF、解析和分块的产物 |
| `tests/` | 离线测试 |

仓库里还有更早的一套评测（`benchmark/`、`benchmark_v2/`、`benchmark_v3/`、`results*/`、`pipelines/`）和相应的代码，
记录在 RESULTS.md 的第 1 到 21 节。
