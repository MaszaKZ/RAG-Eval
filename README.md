# RAG-Eval

作业要求的逐条对照和十个问题的问答见 [REPORT.md](REPORT.md) 的开头两节，现在的结论在它的"结论"一节；完整过程记录见 [RESULTS.md](RESULTS.md)，其中第 22 节是最新的系统和评测。

**现状（2026-12-02）：** 评测重做过一次。新的评测在 PDF 上随机抽位置出题，检索由程序评分，分了开发集和测试集。
第一步的结果是没有哪个配置全面胜出；查清原因并修正之后，新系统在一批从没见过的题上检索全面更好：
80 道单一位置题取到 75 道，早先的配置 52 道，按作业规定的基线 40 道。这是检索的程序评分，没有重新生成回答。
把整份文档交给模型仍然最准。还没有人写的题和人工评分。

三个最常用的入口：

```bash
python scripts/checks.py unstructured tables layout   # 不用题目的部件检查
bash scripts/located_retrieval.sh dev && python scripts/located_retrieval_report.py dev   # 新评测：检索
bash scripts/located_runs.sh dev && python scripts/located_report.py dev                  # 新评测：回答
```

下面的说明写于项目早期，介绍的是基础流程和第一版评测；后来加入的能力评测、事实表和配置实验，以及新的系统和评测，见 REPORT.md。
其中"相似度阈值怎么定"一小节的做法已被取代：固定阈值量的主要是查询长短，见 REPORT.md"作业要求的实现"。

课程作业 4.1 的 PDF 语义搜索 RAG，重点放在评测上。文档是 NVIDIA 截至 2024 年 7 月 28 日的季度 10-Q（80 页），按作业要求：unstructured 解析，tiktoken 切成 300 到 500 token 的块，OpenAI `text-embedding-3-small` 做 embedding，存进 Chroma（cosine），top-K 检索加阈值过滤，再由 LLM 根据检索结果回答。

评测要回答四个问题：

1. 有没有真的搜到：正确的段落是否出现在 top-K 里，排第几。
2. 效果怎么样：回答对不对，有没有编造，不该答的会不会拒答。
3. 怎么规模化：不靠人一条条看，也能对几百上千个问题出数字，并且知道数字可不可信。
4. 怎么做 benchmark：题目和标准答案从哪来，怎么保证题目本身是对的。

## 运行

```powershell
cd "C:\Users\IHAVE\Python Projects\RAG-Eval"
.venv\Scripts\Activate.ps1
$env:OPENAI_API_KEY = "<你的 key>"   # 或者只设 OPENROUTER_API_KEY，会自动走 OpenRouter
python -m rag_eval ingest              # 切块、embedding、写入 Chroma
python -m rag_eval ask "What was Data Center revenue in Q2 fiscal 2025?"
python -m rag_eval bench --n 60 --n-neg 15
python -m rag_eval eval-retrieval
python -m rag_eval eval-generation --retriever hybrid -k 5
python -m rag_eval variants              # 每题改写四种说法
python -m rag_eval eval-semantic         # 按说法、按词重叠度、一致性
python -m pytest tests                 # 离线测试，不需要 key
```

模型可以用环境变量换：`RAG_EMBED_MODEL`、`RAG_CHAT_MODEL`（回答，默认 gpt-4.1-mini）、`RAG_JUDGE_MODEL`（出题和打分，默认 gpt-4.1）。出题和打分用的模型和回答用的模型分开，避免模型给自己的答案打分偏高。所有 API 调用都缓存在 `data/llm_cache.sqlite`，同样的配置重跑不花钱。

## 一、有没有真的搜到：检索评测

检索和生成要分开测。最终答案错了，可能是没搜到，也可能是搜到了但模型没用好，两种问题的修法完全不同。

每道题都标了证据原文（evidence quote）。判断"搜到"就是看证据所在的块有没有出现在检索结果里。指标：

- hit@k：top-k 里至少有一个正确块的题目比例。这是最直观的"搜到率"。
- recall@k：一道题需要多处证据时，按证据条数算召回比例。
- MRR：第一个正确块排名的倒数的平均值。排第 1 得 1 分，排第 3 得 0.33 分。它反映正确内容是不是排在前面，这一点影响 LLM 能不能用上它。
- nDCG@k：同时考虑排名和多个相关块的排序质量。

`eval-retrieval` 同时跑三种检索：BM25（关键词）、dense（embedding）、hybrid（两者用 RRF 融合），输出对比表，并给每个 retriever 写一份 `results/failures_*.md`：没搜到的题、它的证据原文、实际排在前三的块。读这份文件是理解检索为什么失败的最快办法。10-Q 里常见的失败是表格数字被切散、问题用的说法和原文不同（"Q2 FY25" 与 "three months ended July 28, 2024"）、多个季度的同类表格互相干扰。

还会按题型（数字题、事实题、解释题）拆开看 hit@5。财报里数字题通常是 dense 检索最弱的一类，BM25 往往更好，这也是要测 hybrid 的原因。

### 相似度阈值怎么定

作业让过滤掉低于 0.5 到 0.7 的段落。这个数不该拍脑袋定。benchmark 里有一组"文档答不了"的问题，阈值扫描对每个候选阈值算两个比例：

- gold kept：可回答的题里，正确块的分数高于阈值、没被误删的比例。
- unanswerable rejected：答不了的题里，所有检索结果都低于阈值、被正确清空的比例。

两者的平均值最高的阈值就是推荐值。输出里还有两组分数的分布：如果正确块的分数和无关问题的最高分数大量重叠，说明单靠阈值分不开，拒答要交给 LLM 判断。`text-embedding-3-small` 的 cosine 分数整体偏低，0.7 这样的阈值很可能把大部分正确结果也删掉，扫描结果会显示这一点。

## 二、效果怎么样：生成评测

`eval-generation` 对每道题跑完整 RAG，然后打分：

- 答案正确率：LLM 裁判把系统答案和标准答案对比，打 1 到 5 分，4 分以上算对。
- 数字匹配：把标准答案里的数字抽出来，看系统答案里有没有。这是纯字符串比较，不用 LLM，便宜且确定，财报类问题很有用。
- 忠实度（faithfulness）：把答案拆成一条条事实陈述，逐条判断检索到的上下文是否支持。不被支持的陈述就是幻觉，即使碰巧说对了也算。
- 引用命中：答案引用的块里有没有正确块。
- 误拒率：可回答的题被说成"找不到"的比例。
- 正确拒答率：答不了的题被正确拒答的比例。

最有用的是失败来源矩阵。裁判先判断"检索到的上下文里有没有答案"，再和"答案对不对"交叉：

| | 答对 | 答错或拒答 |
|---|---|---|
| 上下文有答案 | 正常 | 生成问题：改 prompt、换模型 |
| 上下文没答案 | 模型靠自身知识答对，有风险 | 检索问题：改切块、换检索方式、调 k |

这张表告诉你下一步该改哪一层。

## 三、怎么规模化

人工一条条看只能覆盖几十题。规模化靠下面几件事：

- 用 LLM 出题和打分，人只抽查。人的时间花在校准裁判上，不花在每一题上。
- 校准裁判。`judge_review_*.csv` 里填人工判断（1 对 0 错），`calibrate` 算裁判和人的一致率与 Cohen's kappa，并分别统计裁判偏松和偏严的次数。kappa 在 0.6 以上，裁判的数字才值得信；偏低就改评分 prompt 或换更强的裁判模型。抽 30 到 50 题标注通常够看出问题。
- 能不用 LLM 的地方不用。检索指标是纯计算；数字匹配是字符串比较；证据原文是否真在文档里也是字符串查找。这些部分便宜、确定、可以重复。
- 报置信区间。所有指标都带 95% bootstrap 置信区间。60 道题时，hit@5 = 0.80 的区间大约是 0.70 到 0.90；两个配置相差 3 个点，在这个样本量下基本是噪声。比较两个配置用配对 bootstrap（同一批题上比），输出 b 不优于 a 的概率。区间太宽就加题。
- 缓存、并发、配置化。API 调用全部缓存并发执行；切块大小、检索方式、k、阈值都是参数。benchmark 用字符位置标注证据而不是块编号，所以改了切块大小，同一份 benchmark 仍然能用，可以直接对比 `--min-tokens 100 --max-tokens 200` 和默认的 300 到 500。
- 回归测试。benchmark 固定下来之后，每次改 prompt、模型或切块都重跑一遍，和上次结果对比。指标下降就是回归。

## 四、怎么做 benchmark

`bench` 命令的流程：

1. 抽样：在全文上均匀抽块（带随机扰动），保证每一部分都有题，不会全部集中在前几页的财务摘要。
2. 出题：LLM 读一个块，写出一个问题、标准答案和原文证据（最多 50 词，逐字摘抄）。要求问题能脱离原文独立成立，写清指标和期间，不能说"根据这段文字"。
3. 过滤，三层：
   - 证据原文必须真的能在文档里找到。这一步不用 LLM，直接字符串查找，能去掉模型编造或改写的证据。
   - 评审：另一次 LLM 调用从"证据能否完整回答"、"问题是否独立清楚"、"真实用户会不会问"三个维度打 1 到 5 分，任何一项低于 4 就丢掉。
   - 去重：问题 embedding 相似度高于 0.92 的只留一个。
4. 不可回答题：让 LLM 写一些听起来合理但这份 10-Q 答不了的问题（其他季度、其他公司、文件没披露的数字），再用 hybrid 检索取前 5 块，让裁判确认这些块确实答不了，才收进 benchmark。这类题用来测拒答和阈值。
5. 人工抽查：`benchmark/review.csv` 用 Excel 打开，`verified` 列填 1（题目没问题）或 0（题目有问题），然后 `python -m rag_eval import-review`。标 0 的题以后自动排除；加 `--verified-only` 只在人工确认过的子集上评测，作为金标准结果。

合成 benchmark 的已知偏差：题目是看着某一个块写的，用词往往和原文接近，所以检索分数会比真实用户提问偏高。真实用户会用缩写、口语、跨段落的问题。补救办法有三个：从真实使用日志里收集问题；手写一小批跨段落、换说法的难题；让 LLM 把已有问题改写成更口语或换同义词的版本，看分数掉多少。分数掉得越多，检索对措辞越敏感。

## 五、语义测试：检索是靠词还是靠意思

合成 benchmark 有一个结构性问题：LLM 是看着原文出题的，问题会大量沿用原文的词。这时 BM25 光靠关键词就能找到，分数虚高，也测不出 embedding 是否真的理解了意思。`semantic.py` 从三个方向处理这个问题。

### 词重叠度

`lexical_overlap` 计算问题里的实词（去掉停用词、简单去词尾）有多少比例出现在证据原文里。1.0 表示问题的实词全部抄自原文，接近 0 表示两者只在意思上相关。每道题生成时都会记录这个值，出题 prompt 也要求用自己的话提问、不连续沿用原文三个词以上（名称和数字除外）。

评测时按重叠度分三档（低于 0.3、0.3 到 0.6、0.6 以上）报告 hit@k。理想的语义检索在低重叠档也能保持命中率；如果命中率随重叠度下降而骤降，说明检索主要靠字面匹配。

### 改写变体

`python -m rag_eval variants` 把每道可回答的题改写成四种说法：

- paraphrase：完整的英文问题，尽量避开问题和证据共有的词，换同义词或描述。
- casual：非专业用户的随手输入，短、口语化，带 Q2 FY25、rev、YoY 这类缩写。
- chinese：中文问题。文档是英文，所以这一组完全没有字面重叠，测的是跨语言语义检索。BM25 在这一组应该接近 0，这是预期结果，正好作为对照。
- keywords：2 到 5 个词的搜索框查询。

每个变体都由裁判确认"和原题问的是同一件事、同一段证据能回答"，通过的才参与评测，并直接继承原题的证据标注。这样不需要新的人工标注，题量一下变成原来的五倍。被裁判判为不等价的变体会保留在 `benchmark/variants.jsonl` 里，标记 `equivalent: false`，可以抽查裁判有没有判错。

### 一致性（metamorphic testing）

同一个问题换一种说法，检索结果应该基本不变。这个性质本身不需要任何标注，所以可以对任意数量的问题跑。`eval-semantic` 对每个变体报告：

- 相对原题的 hit@k 变化，用同一批题做配对比较，并给出"变体不比原题差"的概率。
- top-k 结果和原题结果的 Jaccard 重合度。重合度低，说明换个说法就搜到别的东西。
- `results/brittle_*.md`：原题能搜到、换说法就搜不到的题，附上原题、变体、证据和实际搜到的块。这份清单是改进检索最直接的材料。

### 怎么读结果

```powershell
python -m rag_eval variants
python -m rag_eval eval-semantic -k 5
```

输出两张表。第一张按说法分组，看 dense 和 hybrid 在 paraphrase、casual、chinese 上掉了多少，BM25 掉了多少。dense 掉得比 BM25 少，说明 embedding 在起作用；hybrid 在所有说法上都不低于两者中较好的一个，说明融合是值得的。第二张按重叠度分组，看低重叠档的命中率。

常见的改进方向和它们分别对应的测试：

- casual 组掉得多：问题里的缩写和文档的正式说法对不上。可以在检索前让 LLM 把问题改写成正式说法（query rewriting），或者用 HyDE（先让 LLM 写一段假设的答案，用它去检索），然后看 casual 组是否回升。
- chinese 组 dense 也很低：embedding 模型的跨语言能力不够，或者需要先把问题翻译成英文。
- keywords 组掉得多：短查询的 embedding 信息太少，hybrid 里 BM25 的权重应该更大。
- 一致性低但命中率还行：top-1 不稳定，加 reranker 往往能改善。

注意：所有变体都由同一类 LLM 生成，覆盖不到真实用户的全部说法。真实查询日志仍然是最好的补充。

## 文件

- `rag_eval/ingest.py`：解析、切块、embedding、写 Chroma
- `rag_eval/retrieve.py`：dense、BM25、hybrid（RRF）
- `rag_eval/answer.py`：作业的 prompt 格式，加上引用和拒答
- `rag_eval/bench.py`：benchmark 生成、过滤、人工审核
- `rag_eval/metrics.py`：hit@k、recall@k、MRR、nDCG、bootstrap、阈值扫描
- `rag_eval/evaluate.py`：检索评测、生成评测、裁判校准
- `rag_eval/semantic.py`：词重叠度、改写变体、语义鲁棒性和一致性评测
- `benchmark/`：`benchmark.jsonl` 和 `review.csv`
- `results/`：每次评测的汇总、逐题结果、失败案例
