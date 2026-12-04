# 十个问题：按作业规定的基线和改进后的系统

由 `scripts/ten_questions.py` 从保存的结果生成。十道题从 93 道测试题里随机抽取（种子 10）：
正文 6 道，附件 2 道，需要从多处汇总的 2 道。回答是否正确由评分模型对照参考要点判定。

## 1. How much were the intangible assets NVIDIA picked up through acquisitions carried at, after amortization, at July 28, 2024, and how does that compare with January 28, 2024?

范围：正文，第 15 页（q320）

参考答案：Net carrying amount of $776 million at July 28, 2024 (gross $2,752 million less $1,976 million accumulated amortization), down from $922 million at January 28, 2024 (gross $2,642 million less $1,720 million).

**基线（错）：**

The intangible assets NVIDIA picked up through acquisitions, carried at net of amortization, were $952 million as of July 28, 2024, compared to $1,112 million as of January 28, 2024. This shows a decrease in the net carrying amount of intangible assets by $160 million over this period.

**改进后的系统（对）：**

Acquisition-related intangible assets were carried at a net amount of $776 million at July 28, 2024, down from $922 million at January 28, 2024, a decrease of $146 million. Gross carrying amount rose from $2,642 million to $2,752 million, while accumulated amortization rose from $1,720 million to $1,976 million. Total amortizable intangible assets, which also include patents and licensed technology, were $952 million net at July 28, 2024, versus $1,112 million at January 28, 2024.

## 2. What was NVIDIA's net income for the quarter ended July 28, 2024, and what did that come to per basic share?

范围：正文，第 3 页（q285）

参考答案：Net income was $16,599 million, or $0.68 per basic share.

**基线（对）：**

NVIDIA's net income for the quarter ended July 28, 2024, was $16,599 million. The net income per basic share for the same quarter was $0.68.

**改进后的系统（对）：**

For the three months ended July 28, 2024 (the second quarter of fiscal 2025), NVIDIA reported net income of $16,599 million (about $16.6 billion) and basic net income per share of $0.68. Basic earnings per share were calculated on 24,578 million weighted average basic shares. Diluted net income per share for the same quarter was $0.67.

## 3. How much did NVIDIA hold in U.S. Treasury debt at the end of July 2024, and how was that holding divided between cash equivalents and marketable securities?

范围：正文，第 12 页（q311）

参考答案：At July 28, 2024, U.S. Treasury debt securities had an estimated fair value of $14,083 million (amortized cost $14,051 million), of which $2,132 million was reported as cash equivalents and $11,951 million as marketable securities.

**基线（错）：**

As of July 28, 2024, NVIDIA held U.S. Treasury debt with an estimated fair value of $7,015 million. This holding was divided between cash equivalents and marketable securities as follows: $3,343 million in cash equivalents and $3,672 million in marketable securities (sum of $1,306 million and $1,078 million plus other related amounts), based on the amortized cost and estimated fair value data provided. The total estimated fair value of U.S. Treasury debt securities was $7,015 million, with $5,319 million classified as cash equivalents and $1,696 million as marketable securities. (Note: The exact split between cash equivalents and marketable securities is inferred from the amortized cost and estimated fair value tables.) [c0022]

**改进后的系统（对）：**

As of July 28, 2024 (the quarter-end, which the question calls the end of July), NVIDIA held $14,083 million (about $14.1 billion) in debt securities issued by the U.S. Treasury, measured at estimated fair value. Of that, $2,132 million was reported as cash equivalents and $11,951 million as marketable securities. The two parts sum to the $14,083 million total. The table also shows an amortized cost of $14,051 million, with unrealized gains of $42 million and unrealized losses of $(10) million.

## 4. Did NVIDIA own any bonds issued by foreign governments at its January 28, 2024 year-end, and if so how much and how were they classified?

范围：正文，第 13 页（q314）

参考答案：Yes: $174 million of foreign government bonds (cost equal to fair value), of which $60 million was reported as cash equivalents and $114 million as marketable securities.

**基线（错）：**

Yes, NVIDIA owned bonds issued by foreign governments at its January 28, 2024 year-end. These bonds were classified as marketable securities and had a carrying value of $4,001 million as of that date.

**改进后的系统（对）：**

Yes. At January 28, 2024, NVIDIA held foreign government bonds with an amortized cost and estimated fair value of $174 million, with no unrealized gains or losses. Of this, $60 million was reported as cash equivalents and $114 million as marketable securities. The bonds were classified as Level 2 in the fair value hierarchy and were included in the total marketable securities with fair value changes recorded in other comprehensive income, which was $25,724 million at fair value. The 10-Q shows no foreign government bonds at July 28, 2024, where the fair value is shown as a dash.

## 5. What average price per share did NVIDIA pay for the stock it repurchased between late May and late June 2024, and how many shares did it buy in that period?

范围：正文，第 40 页（q342）

参考答案：From May 27, 2024 to June 23, 2024 NVIDIA purchased 14.7 million shares at an average price of $121.36 per share.

**基线（错）：**

Between late May and late June 2024, NVIDIA repurchased 31.5 million shares for $3.6 billion pursuant to a Rule 10b5-1 trading plan, resulting in an average price per share of approximately $114.29 ($3.6 billion / 31.5 million shares).

**改进后的系统（对）：**

The 10-Q's share repurchase table shows that for the period May 27, 2024 through June 23, 2024, NVIDIA repurchased 14.7 million shares at an average price of $121.36 per share. All 14.7 million shares were bought as part of the publicly announced program, and about $10.6 billion remained available under the program at the end of that period. The table's periods are May 27 to June 23 and June 24 to July 28, so the June 23 cutoff is the nearest match to 'late June.'

## 6. How much gross profit did NVIDIA report for the three months ended July 28, 2024, and what was its cost of revenue for that quarter?

范围：正文，第 3 页（q283）

参考答案：Gross profit was $22,574 million, after cost of revenue of $7,466 million.

**基线（对）：**

For the three months ended July 28, 2024, NVIDIA reported a gross profit of $22,574 million and a cost of revenue of $7,466 million.

**改进后的系统（对）：**

For the three months ended July 28, 2024, NVIDIA reported gross profit of $22,574 million and cost of revenue of $7,466 million. Revenue for the quarter was $30,040 million, and $30,040 million less $7,466 million equals the reported gross profit of $22,574 million. The figures are in millions, as stated in the income statement.

## 7. If someone holding stock options under NVIDIA's equity incentive plan has to stop working because they become disabled, how long do they have to exercise the options?

范围：附件，第 50 页（q363）

参考答案：Unless an agreement provides otherwise, they may exercise the option or SAR (to the extent exercisable at termination) until the earlier of 12 months after the termination of service or the expiration of the award's term; if not exercised in that time, it terminates.

**基线（错）：**

If a participant holding stock options under NVIDIA's equity incentive plan has to stop working because they become disabled, the option or SAR will become fully vested and exercisable as of the date of termination of Continuous Service due to Disability. The plan text does not specify a separate exercise period after termination due to Disability, implying the participant can exercise the options immediately upon termination due to Disability. This is stated in section 5(f) and referenced in section 5(k) regarding non-exempt employees.

**改进后的系统（对）：**

Under Section 5(i) of the Amended and Restated 2007 Equity Incentive Plan, if a participant's Continuous Service terminates because of Disability, they may exercise the option (only to the extent it was exercisable as of the termination date) for up to 12 months after the termination of Continuous Service. The exercise window ends on the earlier of that 12-month date or the expiration of the option's term as set forth in the Award Agreement. Any options not exercised within that period terminate. This applies "except as otherwise provided in the applicable Award Agreement or other agreement between the Participant and the Company," so an individual's grant terms could differ. The context does not include any NVIDIA award agreements, so it cannot confirm what a specific grant provides.

## 8. When NVIDIA decides whether the targets attached to a performance award under its equity incentive plan were met, who may adjust how achievement is calculated, and what limit applies to those adjustments?

范围：附件，第 63 页（q372）

参考答案：The Committee (or the Board, for awards not intended to qualify as performance-based compensation under Section 162(m)) may adjust the method of calculating attainment of performance goals, for example to exclude the effects of stock-based compensation or the portion of a legal settlement assigned as past infringement. For awards intended to qualify under Section 162(m), the adjustments must be objectively determinable.

**基线（对）：**

When NVIDIA decides whether the targets attached to a performance award under its equity incentive plan were met, the Committee (or, if the Award is not intended to qualify as “performance-based compensation” under Section 162(m) of the Code, the Board) may adjust how achievement is calculated. Any such adjustments must be objectively determinable to the extent that the Award is intended to qualify as “performance-based compensation” under Section 162(m) of the Code. The adjustments may include exclusions such as the effects of stock-based compensation, portions of legal settlements assigned as past infringement, and other specified items.

**改进后的系统（对）：**

The Committee (or, for an award not intended to qualify as "performance-based compensation" under Section 162(m) of the Code, the Board) may make adjustments to the method of calculating attainment of Performance Goals. Adjustments must be "appropriately" made. For an award intended to qualify under Section 162(m), any such adjustment must be objectively determinable. The plan lists 18 permitted types of adjustment, such as excluding stock-based compensation, restructuring charges, and acquisition-related amortization. Item (18), which allows "any other adjustments selected by the Board," applies only to awards not intended to qualify under Section 162(m). Separately, the Committee (or the Board, for non-162(m) awards) defines, in its sole discretion, the manner of calculating the Performance Criteria for a Performance Period.

## 9. What does NVIDIA say could stop it from selling to its customers, from its reliance on a small number of buyers to regulation and export controls, and what effects of these has it already seen?

范围：正文，多处汇总，第 36 页（v043）

参考答案：NVIDIA gets a significant amount of revenue from a limited number of partners and distributors: four direct customers made up 14%, 11%, 11% and 10% of second-quarter fiscal 2025 revenue, and two indirect customers buying through system integrators and distributors are each estimated at 10% or more, all in Compute & Networking. Because sales are mostly on purchase orders, customers can cancel or delay with little notice, and losing a large customer or being barred from selling to one by trade restrictions would hurt results. It is also subject to a wide range of laws, and its position in AI has drawn regulators' attention worldwide, including information requests from the French Competition Authority and regulators in the EU, U.S., U.K., China and South Korea, and AI rules such as the EU AI Act adopted in June 2024. U.S. export controls on AI chips have been tightened repeatedly: licensing requirements from the third quarter of fiscal 2023 covering A100 and H100 for China and Russia, extended in October 2023 to China and Country Groups D1, D4 and D5 for products including A100, A800, H100, H800, L4, L40, L40S and RTX 4090. NVIDIA has not received licenses to ship these restricted products to China, has moved some testing, validation, supply and distribution operations out of China and Hong Kong, and has added products that do not require a license; further controls could reduce demand, leave excess inventory and put it at a competitive disadvantage.

**基线（错）：**

NVIDIA states that its ability to sell to customers could be stopped or negatively impacted by several factors including reliance on a small number of buyers, regulatory changes, and export controls. Specifically, the U.S. government (USG) has imposed and may further impose export control rules that restrict the sale and export of NVIDIA's products, particularly GPUs and AI-related semiconductors, to certain countries such as China and regions including the Middle East. These controls may include licensing requirements, restrictions on product use, resale, repair, or transfer, and conditions such as chip tracking and throttling mechanisms that could disable or impair GPUs. Such export controls have already led NVIDIA to transition some operations out of China and Hong Kong, which is costly and time-consuming. The licensing process for exports is slow, uncertain, and may impose onerous conditions, disadvantaging NVIDIA compared to competitors not subject to similar restrictions. Excessive or shifting export controls have already encouraged customers outside China to design out U.S. semiconductors to reduce compliance risks, and overseas governments to favor competitors' products, harming NVIDIA's market position and financial results. Additionally, restrictions by the Chinese government on gaming activities and digital platforms have adversely affected NVIDIA's Gaming and Data Center revenues. The company has also experienced mismatches between supply and demand due to long manufacturing lead times and reliance on third-party manufacturers, which has harmed financial results. Overall, these regulatory and export control challenges have already negatively impacted NVIDIA's business, supply chain, and competitive position, and may continue to do so in the future. (c0069, c0082, c0085, c0087, c0088)

**改进后的系统（错）：**

Customer concentration: NVIDIA says it receives a significant amount of revenue from a limited number of partners, distributors and customers, and that its revenue could be adversely affected if it loses or is prevented from selling to any of them. For Q2 FY2025, direct Customers A, B, C and D represented 14%, 11%, 11% and 10% of total revenue, and two indirect customers, including through Customer B and Customer E, were each estimated at 10% or more. Most sales are on a purchase order basis, so customers can generally cancel, change or delay purchases with little notice and without penalty. NVIDIA also cites changes in partners' or customers' business models or ownership, customers developing their own solutions, and purchases from competitors. Regulation and export controls: NVIDIA says its ability to ship products and serve customers could be affected by tariffs, import/export regulations, deemed export restrictions, sanctions, and entity-list restrictions. It warns that further U.S. export controls could prohibit exports to any or all customers in one or more markets, including China, and that the U.S. government has changed export control rules and may do so again at any time. It may be unable to sell inventory subject to new licensing requirements, which could effectively exclude it from all or part of the China market and other markets, including the Middle East. Chinese government restrictions on sales to certain customers, and on products containing components from certain suppliers, are also cited. Effects already seen, as stated in the passages: after the war in Ukraine, sanctions and export controls blocked shipments into Russia, Belarus and certain regions of Ukraine; NVIDIA stopped direct sales to Russia and closed its Russian operations in fiscal year 2023, and the war has affected EMEA sales. Following export controls, NVIDIA moved some testing, validation, and supply and distribution operations out of China and Hong Kong. It has not received licenses to ship the restricted A100, A800, H100, H800 and L40S products to China, and the NAC process has not resulted in approvals for exports to China customers. Licensing for D1 and D4 countries has been time-consuming, with onerous conditions. NVIDIA states its competitive position has been harmed, and export controls have negatively impacted demand for its products. Export controls have also led customers to design out U.S. semiconductors and some governments to ask customers to buy from competitors. Regulators in China have inquired about its China sales and about fulfillment of Mellanox acquisition commitments. The passages do not quantify the financial impact of these effects.

## 10. Once an award has been granted under NVIDIA's equity incentive plan, what does the company owe the holder and what can it require of or do to the holder, for example on keeping shares available, shareholder rights, job security, reduced working hours and taxes?

范围：附件，多处汇总，第 53 页（v046）

参考答案：The company must keep available at all times the shares needed to satisfy outstanding stock awards and seek the regulatory authority needed to issue them, but it need not register the plan or shares under the Securities Act and is relieved of liability if it cannot obtain that authority at reasonable cost. It has no duty to advise a holder about when or how to exercise, to warn of an expiring award, or to minimize the holder's taxes. A participant has no stockholder rights in award shares until all requirements for exercise or issuance are met and the issuance has been entered into the company's books, and the plan gives no right to continue in service or limits the company's right to terminate. If a participant's time commitment is reduced, such as moving from full-time to part-time, the board may reduce the unvested shares or cash or extend the vesting schedule. Incentive stock options first exercisable in a calendar year above $100,000 of fair market value are treated as nonstatutory stock options. The company may require investment assurances, may satisfy tax withholding by a cash payment, withholding shares (not above the maximum tax required by law), withholding cash or withholding from other amounts payable, and under Section 409A must delay payments due on separation to a specified employee for six months. Other stock awards vest fully if service ends because of death.

**基线（错）：**

Once an award has been granted under NVIDIA's equity incentive plan, the company owes the holder the shares or cash as specified by the award once the participant satisfies all requirements for exercise or issuance and the shares are recorded in the company's books. However, the participant is not deemed a holder with shareholder rights until these conditions are met. The company does not owe the holder any employment or service rights and may terminate employment or service at any time, with or without cause, in compliance with applicable laws and contracts. If the participant's time commitment is reduced (e.g., from full-time to part-time), the company may reduce the number of shares or cash payable or extend the vesting/payment schedule at its sole discretion. Regarding taxes, the company may satisfy withholding obligations by requiring cash payment, withholding shares (up to the maximum required by law), withholding cash from awards, or other methods specified in the award agreement. There is no obligation to keep shares available beyond the terms of the award, no guaranteed job security, no guaranteed shareholder rights before issuance, and no guaranteed protection against reduced working hours. These terms are subject to the specific award agreements and applicable laws.

**改进后的系统（对）：**

The excerpts describe what the company commits to and what it can require or do. They do not describe a full set of obligations, so this summary covers only what they state.

What the company owes or commits to:
- Share availability: during the terms of Stock Awards, the Company will keep available at all times the number of shares reasonably required to satisfy them. The Company will also seek required regulatory authority to grant awards and issue shares, but it need not register the plan or awards under the Securities Act, or seek approval, if the cost or effort is unreasonable relative to the benefit, as the Company determines in its sole discretion. If after reasonable efforts and at reasonable cost it cannot get authority counsel deems necessary, it is relieved of liability for failing to issue shares until that authority is obtained.
- No duty to advise: the Company has no duty to advise on when or how to exercise, to warn of a pending termination or expiration, or to minimize the holder's tax consequences.
- Death: a Performance Stock Award is deemed earned at 100% of target and fully vested as of death, with shares issued promptly. Other Stock Awards become fully vested on termination of service due to death.
- Stockholder rights: a participant is not treated as a holder of, and has no holder's rights in, the shares until the participant has met all exercise or issuance requirements and the issuance is entered in the Company's books and records.

What the company can require or do:
- Performance awards: the Committee (or the Board, for awards not intended to be performance-based compensation under Section 162(m)) sets the performance period and goals and decides attainment in its sole discretion. For 162(m) awards, the Committee may reduce or eliminate the compensation after goals are attained.
- Job security: nothing in the plan or award documents gives a right to continued service. The Company or an affiliate may terminate employment with or without notice and with or without cause, subject to applicable local law and any employment contract.
- Reduced time commitment: if a participant's regular time commitment is reduced after grant (e.g., full-time to part-time), the Board may, in its sole discretion and subject to local law, reduce the unvested shares or cash subject to the award, or extend the vesting or payment schedule, or both. The participant has no right to any reduced portion.
- Investment assurances: the Company may require, as a condition of exercise or acquisition, written assurances about the participant's financial knowledge and experience (or use of a purchaser representative), and that shares are acquired for the participant's own account and not for resale. These do not apply if the issuance is registered or counsel determines they are unnecessary. Stock certificates may carry securities-law legends, including transfer restrictions.
- Taxes: the Company may satisfy any tax withholding obligation by requiring a cash payment, withholding shares (up to the maximum legally required amount, or an amount needed to avoid liability classification), withholding cash from cash-settled awards, withholding from other amounts payable, or other methods in the award agreement. It may also withhold from other compensation.
- Deferrals and Section 409A: the Board may permit deferral of delivery or payment. Plans and awards are to be interpreted to be exempt from or comply with Section 409A, and a six-month delay applies to certain payments to specified employees on separation from service.
- Clawback: awards are subject to recoupment under any required clawback policy (exchange listing standards, Dodd-Frank, or other law). The Board may also impose additional clawback or recovery terms in an award agreement, including a reacquisition right over previously acquired shares upon Cause.
- Adjustments: on a capitalization adjustment, the Board adjusts the plan's share limits and outstanding awards (number of shares and price), and its determination is final and binding.
- Ineligibility: a participant is not eligible for an award or issuance if it would violate applicable securities laws.

合计：基线答对 3 道，改进后的系统答对 9 道。
