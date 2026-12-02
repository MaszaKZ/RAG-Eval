# 十个问题：按作业规定的基线和改进后的系统

由 `scripts/ten_questions.py` 从保存的结果生成。十道题从 93 道测试题里随机抽取（种子 10）：
正文 6 道，附件 2 道，需要从多处汇总的 2 道。回答是否正确由评分模型对照参考要点判定。

## 1. How much were the intangible assets NVIDIA picked up through acquisitions carried at, after amortization, at July 28, 2024, and how does that compare with January 28, 2024?

范围：正文，第 15 页（q320）

参考答案：Net carrying amount of $776 million at July 28, 2024 (gross $2,752 million less $1,976 million accumulated amortization), down from $922 million at January 28, 2024 (gross $2,642 million less $1,720 million).

**基线（错）：**

The intangible assets NVIDIA picked up through acquisitions, carried at net of amortization, were $952 million as of July 28, 2024, compared to $1,112 million as of January 28, 2024. This shows a decrease in the net carrying amount of intangible assets by $160 million over this period.

**改进后的系统（对）：**

Acquisition-related intangible assets were carried at $776 million, net of accumulated amortization, at July 28, 2024. At January 28, 2024 they were carried at $922 million, so the net carrying amount fell by $146 million.

The components were:
- July 28, 2024: gross carrying amount $2,752 million, accumulated amortization $(1,976) million, net $776 million.
- January 28, 2024: gross carrying amount $2,642 million, accumulated amortization $(1,720) million, net $922 million.

The filing does not break out acquisitions as a separate item, so it does not state how much was added through acquisitions during the period. Amortization expense for all intangible assets was $146 million in the second quarter and $289 million in the first half of fiscal 2025.

If you want the total for all amortizable intangibles, which also includes patents and licensed technology, the net figure is $952 million at July 28, 2024, down from $1,112 million at January 28, 2024.

## 2. What was NVIDIA's net income for the quarter ended July 28, 2024, and what did that come to per basic share?

范围：正文，第 3 页（q285）

参考答案：Net income was $16,599 million, or $0.68 per basic share.

**基线（对）：**

NVIDIA's net income for the quarter ended July 28, 2024, was $16,599 million. The net income per basic share for the same quarter was $0.68.

**改进后的系统（对）：**

NVIDIA's net income for the second quarter of fiscal 2025 (three months ended July 28, 2024) was $16,599 million ($16.6 billion). Basic net income per share for that quarter was $0.68, calculated on 24,578 million basic weighted average shares.

## 3. How much did NVIDIA hold in U.S. Treasury debt at the end of July 2024, and how was that holding divided between cash equivalents and marketable securities?

范围：正文，第 12 页（q311）

参考答案：At July 28, 2024, U.S. Treasury debt securities had an estimated fair value of $14,083 million (amortized cost $14,051 million), of which $2,132 million was reported as cash equivalents and $11,951 million as marketable securities.

**基线（错）：**

As of July 28, 2024, NVIDIA held U.S. Treasury debt with an estimated fair value of $7,015 million. This holding was divided between cash equivalents and marketable securities as follows: $3,343 million in cash equivalents and $3,672 million in marketable securities (sum of $1,306 million and $1,078 million plus other related amounts), based on the amortized cost and estimated fair value data provided. The total estimated fair value of U.S. Treasury debt securities was $7,015 million, with $5,319 million classified as cash equivalents and $1,696 million as marketable securities. (Note: The exact split between cash equivalents and marketable securities is inferred from the amortized cost and estimated fair value tables.) [c0022]

**改进后的系统（对）：**

At July 28, 2024, NVIDIA's U.S. Treasury debt securities had an estimated fair value of $14,083 million (about $14.1 billion), with an amortized cost of $14,051 million, a gross unrealized gain of $42 million, and a gross unrealized loss of $10 million. Of the $14,083 million fair value, $2,132 million was reported as cash equivalents and $11,951 million as marketable securities. The Level 2 fair value table also shows $14,083 million for this category.

## 4. Did NVIDIA own any bonds issued by foreign governments at its January 28, 2024 year-end, and if so how much and how were they classified?

范围：正文，第 13 页（q314）

参考答案：Yes: $174 million of foreign government bonds (cost equal to fair value), of which $60 million was reported as cash equivalents and $114 million as marketable securities.

**基线（错）：**

Yes, NVIDIA owned bonds issued by foreign governments at its January 28, 2024 year-end. These bonds were classified as marketable securities and had a carrying value of $4,001 million as of that date.

**改进后的系统（对）：**

Yes. At January 28, 2024, NVIDIA held $174 million of foreign government bonds, all at amortized cost and estimated fair value of $174 million, with no unrealized gains or losses. Of that, $60 million was reported in cash equivalents and $114 million in marketable securities. They were Level 2 fair value assets and were grouped with the debt securities whose fair value changes are recorded in other comprehensive income. The 10-Q does not identify the issuing governments or break out their maturities separately. By July 28, 2024, the foreign government bonds line shows no balance ("—").

## 5. What average price per share did NVIDIA pay for the stock it repurchased between late May and late June 2024, and how many shares did it buy in that period?

范围：正文，第 40 页（q342）

参考答案：From May 27, 2024 to June 23, 2024 NVIDIA purchased 14.7 million shares at an average price of $121.36 per share.

**基线（错）：**

Between late May and late June 2024, NVIDIA repurchased 31.5 million shares for $3.6 billion pursuant to a Rule 10b5-1 trading plan, resulting in an average price per share of approximately $114.29 ($3.6 billion / 31.5 million shares).

**改进后的系统（对）：**

The 10-Q's share repurchase table reports that for the period May 27, 2024 through June 23, 2024, NVIDIA repurchased 14.7 million shares at an average price paid of $121.36 per share. The table's approximate dollar value remaining under the program after that period was $10.6 billion. The filing's period ends June 23, not June 30, and the next reported period (June 24 through July 28, 2024) is outside the window you asked about.

## 6. How much gross profit did NVIDIA report for the three months ended July 28, 2024, and what was its cost of revenue for that quarter?

范围：正文，第 3 页（q283）

参考答案：Gross profit was $22,574 million, after cost of revenue of $7,466 million.

**基线（对）：**

For the three months ended July 28, 2024, NVIDIA reported a gross profit of $22,574 million and a cost of revenue of $7,466 million.

**改进后的系统（对）：**

For the three months ended July 28, 2024, NVIDIA reported gross profit of $22,574 million and cost of revenue of $7,466 million, on revenue of $30,040 million. The gross profit and cost of revenue figures are in the Condensed Consolidated Statements of Income, and the reported gross margin for the quarter was 75.1%.

## 7. If someone holding stock options under NVIDIA's equity incentive plan has to stop working because they become disabled, how long do they have to exercise the options?

范围：附件，第 50 页（q363）

参考答案：Unless an agreement provides otherwise, they may exercise the option or SAR (to the extent exercisable at termination) until the earlier of 12 months after the termination of service or the expiration of the award's term; if not exercised in that time, it terminates.

**基线（错）：**

If a participant holding stock options under NVIDIA's equity incentive plan has to stop working because they become disabled, the option or SAR will become fully vested and exercisable as of the date of termination of Continuous Service due to Disability. The plan text does not specify a separate exercise period after termination due to Disability, implying the participant can exercise the options immediately upon termination due to Disability. This is stated in section 5(f) and referenced in section 5(k) regarding non-exempt employees.

**改进后的系统（对）：**

Under Section 5(i) of the Amended and Restated 2007 Equity Incentive Plan, if a participant's Continuous Service terminates because of Disability, the participant may exercise the option or SAR only to the extent it was exercisable at termination, and only within the period ending on the earlier of (i) 12 months after termination of Continuous Service or (ii) the expiration of the option's term in the Award Agreement. Any option not exercised within that period terminates. This is subject to any different terms in the applicable Award Agreement or other agreement with the Company, which are not included in the excerpt.

## 8. When NVIDIA decides whether the targets attached to a performance award under its equity incentive plan were met, who may adjust how achievement is calculated, and what limit applies to those adjustments?

范围：附件，第 63 页（q372）

参考答案：The Committee (or the Board, for awards not intended to qualify as performance-based compensation under Section 162(m)) may adjust the method of calculating attainment of performance goals, for example to exclude the effects of stock-based compensation or the portion of a legal settlement assigned as past infringement. For awards intended to qualify under Section 162(m), the adjustments must be objectively determinable.

**基线（对）：**

When NVIDIA decides whether the targets attached to a performance award under its equity incentive plan were met, the Committee (or, if the Award is not intended to qualify as “performance-based compensation” under Section 162(m) of the Code, the Board) may adjust how achievement is calculated. Any such adjustments must be objectively determinable to the extent that the Award is intended to qualify as “performance-based compensation” under Section 162(m) of the Code. The adjustments may include exclusions such as the effects of stock-based compensation, portions of legal settlements assigned as past infringement, and other specified items.

**改进后的系统（对）：**

The Committee may adjust how achievement of Performance Goals is calculated. For awards not intended to qualify as "performance-based compensation" under Section 162(m), the Board may do so instead. The Plan says the Committee (or the Board, for non-162(m) awards) is "authorized to appropriately make adjustments in the method of calculating the attainment of Performance Goals" for a Performance Period. The adjustments are limited to the listed categories, such as excluding stock-based compensation, restructuring charges, and the effects of acquisitions, and so on. The limit is that any such adjustment "must be objectively determinable to the extent that the Award is intended to qualify as 'performance-based compensation' under Section 162(m)." Separately, the Committee (or the Board, for non-162(m) awards) conclusively determines the measure of whether and to what degree Performance Goals were attained, in its sole discretion. The context does not state a dollar or share cap on these adjustments.

## 9. What does NVIDIA say could stop it from selling to its customers, from its reliance on a small number of buyers to regulation and export controls, and what effects of these has it already seen?

范围：正文，多处汇总，第 36 页（v043）

参考答案：NVIDIA gets a significant amount of revenue from a limited number of partners and distributors: four direct customers made up 14%, 11%, 11% and 10% of second-quarter fiscal 2025 revenue, and two indirect customers buying through system integrators and distributors are each estimated at 10% or more, all in Compute & Networking. Because sales are mostly on purchase orders, customers can cancel or delay with little notice, and losing a large customer or being barred from selling to one by trade restrictions would hurt results. It is also subject to a wide range of laws, and its position in AI has drawn regulators' attention worldwide, including information requests from the French Competition Authority and regulators in the EU, U.S., U.K., China and South Korea, and AI rules such as the EU AI Act adopted in June 2024. U.S. export controls on AI chips have been tightened repeatedly: licensing requirements from the third quarter of fiscal 2023 covering A100 and H100 for China and Russia, extended in October 2023 to China and Country Groups D1, D4 and D5 for products including A100, A800, H100, H800, L4, L40, L40S and RTX 4090. NVIDIA has not received licenses to ship these restricted products to China, has moved some testing, validation, supply and distribution operations out of China and Hong Kong, and has added products that do not require a license; further controls could reduce demand, leave excess inventory and put it at a competitive disadvantage.

**基线（错）：**

NVIDIA states that its ability to sell to customers could be stopped or negatively impacted by several factors including reliance on a small number of buyers, regulatory changes, and export controls. Specifically, the U.S. government (USG) has imposed and may further impose export control rules that restrict the sale and export of NVIDIA's products, particularly GPUs and AI-related semiconductors, to certain countries such as China and regions including the Middle East. These controls may include licensing requirements, restrictions on product use, resale, repair, or transfer, and conditions such as chip tracking and throttling mechanisms that could disable or impair GPUs. Such export controls have already led NVIDIA to transition some operations out of China and Hong Kong, which is costly and time-consuming. The licensing process for exports is slow, uncertain, and may impose onerous conditions, disadvantaging NVIDIA compared to competitors not subject to similar restrictions. Excessive or shifting export controls have already encouraged customers outside China to design out U.S. semiconductors to reduce compliance risks, and overseas governments to favor competitors' products, harming NVIDIA's market position and financial results. Additionally, restrictions by the Chinese government on gaming activities and digital platforms have adversely affected NVIDIA's Gaming and Data Center revenues. The company has also experienced mismatches between supply and demand due to long manufacturing lead times and reliance on third-party manufacturers, which has harmed financial results. Overall, these regulatory and export control challenges have already negatively impacted NVIDIA's business, supply chain, and competitive position, and may continue to do so in the future. (c0069, c0082, c0085, c0087, c0088)

**改进后的系统（错）：**

**What could stop NVIDIA from selling to customers:**

- **Concentration:** NVIDIA says it receives a significant amount of revenue from a limited number of partners and distributors, and has a concentration of sales to customers who buy directly or indirectly from it. Its revenue could be adversely affected if it loses or is prevented from selling to any of these customers. It also says that being unable to sell to a customer because of U.S. or other countries' trade restrictions, or difficulties collecting receivables, would likely harm its financial condition and results of operations.
- **Regulation and export controls:** NVIDIA cites government actions such as tariffs, import or export regulations (including deemed export restrictions), trade and economic sanctions, quotas, and restrictions on doing business with entities on the U.S. Entity List. It says these could affect its ability to ship products, serve customers, and fulfill contracts. It also says additional unilateral or multilateral export controls, including on AI technologies, could prohibit exports to any or all customers in one or more markets, including China. It further says new AI-related restrictions could limit downstream customers' ability to acquire, deploy, and use systems containing its products. Separately, it notes that its supply depends on Taiwan, and new restrictions affecting supply from Taiwan would hurt its business.

**Effects NVIDIA says it has already seen:**

- **Russia:** After the war in Ukraine, U.S. and other sanctions and export controls blocked its products, services and support from entering Russia, Belarus, and certain regions of Ukraine. In fiscal 2023 it stopped direct sales to Russia and closed its Russian business operations. The war has also affected EMEA sales.
- **China and other markets:** U.S. licensing requirements restrict exports of certain chips (including A100 and H100) and some networking products to China. NVIDIA says it has not received licenses to ship the restricted products to China. Licensing requirements also apply to certain Country Group D1, D4 and D5 destinations, including Saudi Arabia, the UAE and Vietnam, and to some Middle East customers. NVIDIA says the license process is time-consuming and the NAC process has not resulted in approvals for exports to customers in China. It also says the licensing requirements have already disadvantaged it against certain competitors.
- **Operations:** Following the export controls, NVIDIA moved some testing, validation, and supply and distribution operations out of China and Hong Kong.
- **Demand and competition:** NVIDIA says export controls have negatively impacted demand for its products, which benefits competitors. It says its competitive position has been harmed. It also says excessive or shifting controls have already encouraged customers outside China to design U.S. semiconductors out of their products, and have encouraged overseas governments to ask customers to buy from competitors instead of NVIDIA.
- **Other government actions:** China's government has announced restrictions relating to certain sales of products containing Micron components, a supplier of NVIDIA's. NVIDIA also says regulators in several jurisdictions have sent it requests for information, and China's regulators have inquired about its China sales and its fulfillment of Mellanox acquisition commitments.

NVIDIA also says that additional export controls could lead to excess inventory or related supply charges. It describes this as a possible consequence, not something it has already reported.

## 10. Once an award has been granted under NVIDIA's equity incentive plan, what does the company owe the holder and what can it require of or do to the holder, for example on keeping shares available, shareholder rights, job security, reduced working hours and taxes?

范围：附件，多处汇总，第 53 页（v046）

参考答案：The company must keep available at all times the shares needed to satisfy outstanding stock awards and seek the regulatory authority needed to issue them, but it need not register the plan or shares under the Securities Act and is relieved of liability if it cannot obtain that authority at reasonable cost. It has no duty to advise a holder about when or how to exercise, to warn of an expiring award, or to minimize the holder's taxes. A participant has no stockholder rights in award shares until all requirements for exercise or issuance are met and the issuance has been entered into the company's books, and the plan gives no right to continue in service or limits the company's right to terminate. If a participant's time commitment is reduced, such as moving from full-time to part-time, the board may reduce the unvested shares or cash or extend the vesting schedule. Incentive stock options first exercisable in a calendar year above $100,000 of fair market value are treated as nonstatutory stock options. The company may require investment assurances, may satisfy tax withholding by a cash payment, withholding shares (not above the maximum tax required by law), withholding cash or withholding from other amounts payable, and under Section 409A must delay payments due on separation to a specified employee for six months. Other stock awards vest fully if service ends because of death.

**基线（错）：**

Once an award has been granted under NVIDIA's equity incentive plan, the company owes the holder the shares or cash as specified by the award once the participant satisfies all requirements for exercise or issuance and the shares are recorded in the company's books. However, the participant is not deemed a holder with shareholder rights until these conditions are met. The company does not owe the holder any employment or service rights and may terminate employment or service at any time, with or without cause, in compliance with applicable laws and contracts. If the participant's time commitment is reduced (e.g., from full-time to part-time), the company may reduce the number of shares or cash payable or extend the vesting/payment schedule at its sole discretion. Regarding taxes, the company may satisfy withholding obligations by requiring cash payment, withholding shares (up to the maximum required by law), withholding cash from awards, or other methods specified in the award agreement. There is no obligation to keep shares available beyond the terms of the award, no guaranteed job security, no guaranteed shareholder rights before issuance, and no guaranteed protection against reduced working hours. These terms are subject to the specific award agreements and applicable laws.

**改进后的系统（对）：**

The excerpts describe the Company's covenants and the holder's position under the plan, but they do not say what an award's vesting or payment terms are, since those sit in individual award agreements.

**What the Company owes the holder**
- **Keeping shares available:** During the terms of the Stock Awards, the Company "will keep available at all times the number of shares of Common Stock reasonably required to satisfy such Stock Awards." This is a covenant to keep shares reasonably required, not a guarantee of any particular share count.
- **Securities law:** The Company "will seek" any regulatory authority needed to grant awards and issue shares. It need not register the plan or awards under the Securities Act, or seek approval where the cost is unreasonable relative to the benefit, as the Company determines in its sole discretion. If it cannot obtain necessary authority after reasonable efforts at reasonable cost, it is relieved of liability for failing to issue shares until that authority is obtained.
- **Certain vesting on death:** For Performance Stock Awards, if service ends due to death, the award is deemed earned at 100% of target and fully vested, with shares issued promptly. For Other Stock Awards, death of the participant causes full vesting as of the termination date.
- **No tax or timing advice:** The Company has no duty to advise on the time or manner of exercise, to warn of pending expiration or termination, or to minimize the holder's tax consequences.

**Shareholder rights**
- A participant is not treated as a holder of, and does not have holder rights in, the underlying shares until (i) all requirements for exercise or issuance under the award are met and (ii) issuance is entered in the Company's books and records.
- Dividends or dividend equivalents may be paid or credited as set in the award agreement, but not before the shares vest. Credited amounts are subject to the award's vesting conditions and are forfeited if the shares are forfeited or repurchased.

**Job security**
- Nothing in the plan or any award gives a participant a right to continue service in the same capacity. It does not affect the Company's or an affiliate's right to terminate employment, consultant service, or director service, with or without notice or cause, subject to applicable law and any employment contract.

**Reduced working hours**
- If a participant's regular time commitment is reduced after grant (for example, full-time to part-time), the Board may, in its sole discretion and subject to local law, reduce the shares or cash subject to the portion of the award scheduled to vest or pay after the change, extend the vesting or payment schedule, or do both. Any reduced portion gives the participant no right.

**What the Company can require or do to the holder**
- **Tax withholding:** The Company may satisfy withholding obligations, unless the award agreement prohibits it, by requiring a cash tender, withholding shares (up to the maximum tax required by law or an amount needed to avoid liability classification), withholding cash from cash-settled awards, withholding from other amounts payable, or other methods in the award agreement. It may also withhold from compensation paid.
- **Investment assurances:** As a condition of exercising or acquiring stock, the Company may require written assurances of the participant's financial knowledge and experience and that the shares are acquired for the participant's own account, unless the issuance is registered or counsel determines the requirement is unnecessary. Transfer-restricting legends may be placed on certificates.
- **Clawback:** Awards are subject to recoupment under any required clawback policy, Dodd-Frank, or other applicable law. The Board may also impose additional clawback or reacquisition rights in an award agreement, including reacquisition of previously acquired shares upon Cause.
- **Deferrals and Section 409A:** The Board may allow deferral of delivery or payment, and the plan is to be interpreted to be exempt from or comply with Section 409A, including a six-month delay for specified employees on separation from service.
- **Forfeiture and reversion:** Shares forfeited or repurchased under vesting conditions revert to the reserve, and awards settled in cash also return shares to the reserve.
- **Board discretion:** Determinations made by the Board in good faith are final and binding. The Board may adjust outstanding awards for capitalization changes. Option or SAR repricing and cash-out of underwater options are restricted unless stockholders approve within 12 months.
- **ISO limit:** Incentive stock options exceeding the $100,000 annual exercisability limit, or otherwise non-compliant, are treated as nonstatutory options.

合计：基线答对 3 道，改进后的系统答对 9 道。
