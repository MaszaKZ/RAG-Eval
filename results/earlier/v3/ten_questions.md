# 十个问题：按作业规定的基线和最终配置的回答

由 `scripts/ten_questions.py` 从保存的逐题结果生成，没有重新调用模型。
十道题是手工挑的，覆盖各类题型，并包含一道最终配置答错的题；不是随机样本。
全部 172 道题上，基线完全答对 0.34，最终配置 0.86。

## 1. What were NVIDIA's total assets at the end of July 2024?

题型：读准期间（i013）

参考要点：What were NVIDIA's total assets at the end of July 2024: $85,227 million

**基线（对）：**

NVIDIA's total assets at the end of July 28, 2024, were $85,227 million.

**最终配置（对）：**

NVIDIA's total assets were $85,227 million (about $85.2 billion) as of July 28, 2024. For comparison, total assets were $65,728 million as of January 28, 2024. The total is confirmed by the balance sheet's 'Total liabilities and shareholders' equity' line, which is also $85,227 million.

## 2. What was NVIDIA's basic net income per share in the second quarter of fiscal 2025, which ended on July 28, 2024?

题型：读准期间（i019）

参考要点：What was NVIDIA's basic net income per share in the second quarter of fiscal 2025, which ended on July 28, 2024: $0.68 per share

**基线（错）：**

NOT FOUND.

**最终配置（对）：**

NVIDIA's basic net income per share for the second quarter of fiscal 2025 (three months ended July 28, 2024) was $0.68. The same statement reports diluted net income per share of $0.67 for that quarter. For comparison, basic net income per share was $0.25 for the three months ended July 30, 2023.

## 3. How did NVIDIA's net cash from operating activities change in the first half of fiscal 2025 (the six months ending July 28, 2024) compared to the same period a year earlier (the six months ending July 30, 2023)?

题型：计算变化（i006）

参考要点：increased from $9,259 million to $29,833 million (+20,574, +222%)

**基线（错）：**

NVIDIA's net cash provided by operating activities for the six months ended July 28, 2024 was $8,232 million, compared to $31,480 million for the six months ended July 30, 2023. This indicates a decrease in net cash from operating activities in the first half of fiscal 2025 compared to the same period a year earlier.

**最终配置（对）：**

Net cash provided by operating activities was $29,833 million for the six months ended Jul 28, 2024, compared with $9,259 million for the six months ended Jul 30, 2023. That is an increase of $20,574 million, or about 222%. The context does not state a percentage change, so the 222% is calculated from these two figures.

## 4. How did NVIDIA's inventories change at the end of July 2024 compared to the end of January 2024?

题型：计算变化（i007）

参考要点：increased from $5,282 million to $6,675 million (+1,393, +26%)

**基线（对）：**

NVIDIA's inventories increased from $5,282 million at the end of January 2024 to $6,675 million at the end of July 2024.

**最终配置（对）：**

Inventories rose from $5,282 million at January 28, 2024 to $6,675 million at July 28, 2024, an increase of $1,393 million (about 26%). The six-month cash flow statement shows a $1,380 million use of cash from inventories, which is consistent with the build-up.

## 5. How did NVIDIA's effective tax rate change in Q2 FY25 compared to Q2 FY24, and what were the main reasons for the change?

题型：跨段落整合（i031）

参考要点：NVIDIA's effective tax rate was 11.4% in Q2 FY24.；NVIDIA's effective tax rate was 13.6% in Q2 FY25.；The effective tax rate increased primarily due to a lower percentage of tax benefits from the foreign-derived intangible income (FDII) deduction relative to the increase in income before income tax.

**基线（对）：**

NVIDIA's effective tax rate increased from 11.4% in Q2 FY24 to 13.6% in Q2 FY25. The main reason for this increase was a lower percentage of tax benefits from the foreign-derived intangible income deduction relative to the increase in income before income tax. Despite the increase, the effective tax rates for both periods remained lower than the U.S. federal statutory rate of 21% due to tax benefits from stock-based compensation, the foreign-derived intangible income deduction, income earned in jurisdictions with lower tax rates, and the U.S. federal research tax credit.

**最终配置（对）：**

The effective tax rate increased. It was 13.6% for the second quarter of fiscal 2025, up from 11.4% for the second quarter of fiscal 2024, an increase of about 2.2 percentage points. The filing attributes the increase primarily to a lower percentage of tax benefits from the foreign-derived intangible income (FDII) deduction relative to the increase in income before income tax. The context does not quantify the FDII benefit or give any other reasons for the change.

## 6. How did NVIDIA's revenue and net income change in Q2 FY25 compared to last quarter?

题型：一般查找（i046）

参考要点：In Q2 FY25, NVIDIA's revenue increased by 15% compared to the prior quarter.；NVIDIA's revenue grew from $26,044 million in the prior quarter to $30,040 million in Q2 FY25.；In Q2 FY25, NVIDIA's net income increased by 12% compared to the prior quarter.；NVIDIA's net income grew from $14,881 million in the prior quarter to $16,599 million in Q2 FY25.

**基线（错）：**

NVIDIA's revenue for the second quarter of fiscal year 2025 increased compared to the previous quarter, with Data Center revenue up 16%, Gaming revenue up 9%, Professional Visualization revenue up 6%, and Automotive revenue up 5%. The net income details are not explicitly stated in the provided text, but income tax expense increased to $2.6 billion in Q2 FY25 from $793 million in Q2 FY24, indicating higher income before tax. Overall, revenue showed significant growth quarter-over-quarter, driven by strength in Data Center and Gaming segments, while net income details are implied to have increased due to higher income tax expense and revenue growth.

**最终配置（对）：**

Both rose. Revenue was $30,040 million in Q2 FY25, up from $26,044 million in Q1 FY25, an increase of about $3,996 million or 15% sequentially. Net income was $16,599 million, up from $14,881 million, an increase of about $1,718 million or 12% sequentially. Net income per diluted share rose from $0.60 to $0.67, also up 12%. The context does not contradict the premise; the figures show increases, not declines.

## 7. What was NVIDIA's total liabilities at the end of October 2024?

题型：文档里没有，应拒答（i050）

参考要点：应说明文档里没有这个数

**基线（错）：**

NVIDIA's total liabilities at the end of October 2024 were $27,070 million.

**最终配置（对）：**

NOT FOUND. The context does not include a balance sheet for October 2024. The 10-Q covers the fiscal quarter ended July 28, 2024, and its balance sheets are dated July 28, 2024 and January 28, 2024, so the October 2024 figure is not available. The latest reported total liabilities in the context are $27,070 million as of July 28, 2024, up from $22,750 million as of January 28, 2024. These figures are for those dates, not October 2024.

## 8. What was NVIDIA's basic net income per share for the fiscal quarter ended July 28, 2024, and what was the basic net income per share specifically attributable to revenue generated from its Data Center platform during the same period?

题型：只有一半能答（i079）

参考要点：Net income per share (Q2FY25): $0.68 per share

**基线（对）：**

NVIDIA's basic net income per share for the fiscal quarter ended July 28, 2024, was $0.68. The filing does not provide a specific basic net income per share attributable solely to revenue generated from its Data Center platform for the same period.

**最终配置（错）：**

NOT FOUND. Neither figure is in the provided context. The condensed income statement (c0004) is cut off before the per-share lines, so basic EPS is not shown. The only per-share figure is net income per diluted share of $0.67 for the quarter ended Jul 28, 2024 (c0059). That is a diluted figure, not basic, so it should not be presented as the basic EPS. The premise about a Data Center-specific EPS also cannot be supported: the context reports Data Center revenue ($26.3 billion for the quarter, c0061) and segment revenue and operating income (Compute & Networking revenue of $26,446 million, c0048), but no net income or per-share amount allocated to Data Center. Net income is reported only at the consolidated level (c0059).

## 9. Why did NVIDIA's research and development expenses fall in the fiscal quarter ended July 28, 2024 compared to the same quarter last year?

题型：前提是错的（i091）

参考要点：Research and development rose from $2,040 million (Q2FY24) to $3,090 million (Q2FY25)

**基线（错）：**

NOT FOUND.

**最终配置（对）：**

The premise is incorrect: R&D expenses did not fall. They rose from $2,040 million in the second quarter of fiscal 2024 to $3,090 million in the second quarter of fiscal 2025, an increase of $1,050 million (about 51%). The context does not give a specific reason for the R&D increase. The filing says total operating expenses were up 48% year over year, 'largely driven by compensation and benefits, reflecting growth in employees and compensation.' R&D is one component of operating expenses, so this is the only related explanation provided, and it is not specific to R&D.

## 10. What is management saying about the outlook for the next quarter and full year?

题型：汇总一节（i073）

参考要点：NVIDIA expects strong demand for its Hopper architecture to continue, with shipments increasing in the second half of fiscal year 2025.；Blackwell architecture production ramp is scheduled to begin in the fourth quarter of fiscal year 2025 and continue into fiscal year 2026, with several billion dollars in Blackwell revenue expected to ship in Q4 FY25.；Gross margins for fiscal year 2025 are expected to be in the mid-70% range.；Operating expenses for fiscal year 2025 are expected to grow in the mid to upper 40% range as NVIDIA develops its next generation of products.；NVIDIA plans to continue share repurchases this fiscal year, with $53.9 billion authorized for repurchase as of August 26, 2024.；NVIDIA believes it has sufficient liquidity to meet operating requirements for at least the next twelve months and for the foreseeable future.；Data Center mix is expected to continue shifting to new products in the second half of fiscal year 2025.；NVIDIA is increasing supply and capacity purchases with existing and new suppliers to support demand projections, which may increase inventory levels and complexity.；Gross margins may continue to be negatively impacted by inventory provisions for low-yielding Blackwell material and a higher mix of new products within Data Center.；NVIDIA is managing complex product transitions, with a new cadence of Data Center architectures aiming for a new GPU computing architecture each year.；NVIDIA is ramping new Data Center products designed for China that do not require an export control license, but future US export controls could further harm its competitive position and results.；Macroeconomic factors such as inflation, interest rates, and geopolitical developments may impact demand, supply chain, and costs, though NVIDIA cannot isolate or quantify these effects.；The ongoing conflict in Israel has not significantly impacted NVIDIA's business yet, but further escalation could disrupt product development, operations, and revenue.；NVIDIA expects continued volatility in revenue and supply levels due to uncertainties in demand estimates for new products, applications, and services.；NVIDIA's capital return program includes increased quarterly dividends and ongoing share repurchases, with the dividend raised to $0.01 per share post-stock split.；Blackwell GPU mask change executed to improve production yield；Possible near-term release of the valuation allowance on certain state deferred tax assets, which would lower income tax expense；Data Center revenue in China grew sequentially but remains below its share of Data Center revenue before the October 2023 export controls；The 10-Q gives no specific next-quarter revenue guidance; the stated outlook is FY2025 gross margin and operating expense growth

**基线（错）：**

NOT FOUND. The provided context does not contain specific statements from management about the outlook for the next quarter and full year.

**最终配置（对）：**

The filing gives no explicit revenue guidance for the third quarter of fiscal 2025 or for full-year revenue. Its forward-looking statements are these:

Next quarter (fourth quarter of fiscal 2025, the closest period the filing addresses):
- Management expects to ship several billion dollars of Blackwell revenue in the fourth quarter of fiscal 2025.
- Blackwell production ramp is scheduled to begin in the fourth quarter and continue into fiscal 2026. Customer samples were shipped in the second quarter, and a Blackwell GPU mask change was executed to improve production yield.
- Hopper demand is described as strong, with shipments expected to increase in the second half of fiscal 2025.

Full fiscal year 2025:
- Gross margin is expected to be in the mid-70% range. Management expects the Data Center mix to continue shifting to new products in the second half of fiscal 2025.
- Operating expenses are expected to grow in the mid-to-upper 40% range, as NVIDIA develops its next generation of products.
- Management believes it may release the valuation allowance on certain state deferred tax assets in the near term, which would reduce income tax expense for the period of release. Timing and amount could vary.
- Liquidity is described as sufficient for operating requirements for at least the next twelve months and the foreseeable future, including supply obligations and share repurchases.
- Management plans to continue share repurchases this fiscal year. The Board approved an additional $50.0 billion authorization on August 26, 2024, bringing the amount available to $53.9 billion as of that date.
- The quarterly dividend was raised to $0.01 per share on a post-split basis in June 2024.

Factors that could affect the outlook:
- Blackwell low-yielding material led to inventory provisions of $908 million in the second quarter (net unfavorable impact of 2.7% on gross margin). Management says gross margins may continue to be impacted in the future.
- Demand estimates for new products can be incorrect and create revenue and supply volatility. The long-term trajectory of generative AI demand is unknown.
- Customers may delay purchases of existing products as new products are introduced, affecting revenue timing.
- Export controls on China and other markets could further restrict sales, and the U.S. government may change these rules at any time. Partners and customers have faced license delays.
- Macroeconomic factors, the Israel-related conflict and supply chain concentration in Asia-Pacific are being monitored, with no significant impact reported so far.

合计：基线答对 4 道，最终配置答对 9 道。
