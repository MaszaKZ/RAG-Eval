# 十个问题：按作业规定的基线和改进后的系统

由 `scripts/ten_questions.py` 从保存的结果生成。十道题从 93 道测试题里随机抽取（种子 10）：
正文 6 道，附件 2 道，需要从多处汇总的 2 道。回答是否正确由评分模型对照参考要点判定。

## 1. How much were the intangible assets NVIDIA picked up through acquisitions carried at, after amortization, at July 28, 2024, and how does that compare with January 28, 2024?

范围：正文，第 15 页（q320）

参考答案：Net carrying amount of $776 million at July 28, 2024 (gross $2,752 million less $1,976 million accumulated amortization), down from $922 million at January 28, 2024 (gross $2,642 million less $1,720 million).

**基线（错）：**

The intangible assets NVIDIA picked up through acquisitions, carried at net of amortization, were $952 million as of July 28, 2024, compared to $1,112 million as of January 28, 2024. This shows a decrease in the net carrying amount of intangible assets by $160 million over this period.

**改进后的系统（对）：**

Acquisition-related intangible assets were carried at a net amount of $776 million at July 28, 2024, compared with $922 million at January 28, 2024, a decrease of $146 million. The filing does not break out how much was added through acquisitions in the period, so the change cannot be attributed to new acquisitions versus amortization from the balances alone. For context, patents and licensed technology were $176 million net at July 28, 2024 (vs. $190 million at January 28, 2024), and total net intangible assets were $952 million (vs. $1,112 million).

## 2. What was NVIDIA's net income for the quarter ended July 28, 2024, and what did that come to per basic share?

范围：正文，第 3 页（q285）

参考答案：Net income was $16,599 million, or $0.68 per basic share.

**基线（对）：**

NVIDIA's net income for the quarter ended July 28, 2024, was $16,599 million. The net income per basic share for the same quarter was $0.68.

**改进后的系统（对）：**

NVIDIA's net income for the quarter (three months) ended July 28, 2024 was $16,599 million, and basic net income per share was $0.68 (diluted was $0.67). For the six months ended July 28, 2024, net income was $31,480 million and basic net income per share was $1.28.

## 3. How much did NVIDIA hold in U.S. Treasury debt at the end of July 2024, and how was that holding divided between cash equivalents and marketable securities?

范围：正文，第 12 页（q311）

参考答案：At July 28, 2024, U.S. Treasury debt securities had an estimated fair value of $14,083 million (amortized cost $14,051 million), of which $2,132 million was reported as cash equivalents and $11,951 million as marketable securities.

**基线（错）：**

As of July 28, 2024, NVIDIA held U.S. Treasury debt with an estimated fair value of $7,015 million. This holding was divided between cash equivalents and marketable securities as follows: $3,343 million in cash equivalents and $3,672 million in marketable securities (sum of $1,306 million and $1,078 million plus other related amounts), based on the amortized cost and estimated fair value data provided. The total estimated fair value of U.S. Treasury debt securities was $7,015 million, with $5,319 million classified as cash equivalents and $1,696 million as marketable securities. (Note: The exact split between cash equivalents and marketable securities is inferred from the amortized cost and estimated fair value tables.) [c0022]

**改进后的系统（对）：**

NVIDIA reported $14,083 million (about $14.1 billion) in debt securities issued by the U.S. Treasury at July 28, 2024, measured at estimated fair value. Of that, $2,132 million was reported as cash equivalents and $11,951 million as marketable securities (these sum to the total). The amortized cost was $14,051 million, with $42 million of unrealized gains and $10 million of unrealized losses. The figure covers only the Treasury debt reported within cash equivalents and marketable securities, per the Note 6 table.

## 4. Did NVIDIA own any bonds issued by foreign governments at its January 28, 2024 year-end, and if so how much and how were they classified?

范围：正文，第 13 页（q314）

参考答案：Yes: $174 million of foreign government bonds (cost equal to fair value), of which $60 million was reported as cash equivalents and $114 million as marketable securities.

**基线（错）：**

Yes, NVIDIA owned bonds issued by foreign governments at its January 28, 2024 year-end. These bonds were classified as marketable securities and had a carrying value of $4,001 million as of that date.

**改进后的系统（对）：**

Yes. At January 28, 2024, NVIDIA held foreign government bonds with an amortized cost and estimated fair value of $174 million, with no unrealized gains or losses. Of that amount, $60 million was reported in cash equivalents and $114 million in marketable securities. The bonds were Level 2 fair value assets and were part of the total marketable securities with fair value changes recorded in other comprehensive income. The fair value table shows no foreign government bonds at July 28, 2024.

## 5. What average price per share did NVIDIA pay for the stock it repurchased between late May and late June 2024, and how many shares did it buy in that period?

范围：正文，第 40 页（q342）

参考答案：From May 27, 2024 to June 23, 2024 NVIDIA purchased 14.7 million shares at an average price of $121.36 per share.

**基线（错）：**

Between late May and late June 2024, NVIDIA repurchased 31.5 million shares for $3.6 billion pursuant to a Rule 10b5-1 trading plan, resulting in an average price per share of approximately $114.29 ($3.6 billion / 31.5 million shares).

**改进后的系统（对）：**

NVIDIA's repurchase table reports that for the period May 27, 2024 to June 23, 2024, it bought 14.7 million shares at an average price paid of $121.36 per share. All 14.7 million shares were purchased as part of the publicly announced program. The filing's period is May 27 to June 23, 2024, the closest match to 'late May to late June'.

## 6. How much gross profit did NVIDIA report for the three months ended July 28, 2024, and what was its cost of revenue for that quarter?

范围：正文，第 3 页（q283）

参考答案：Gross profit was $22,574 million, after cost of revenue of $7,466 million.

**基线（对）：**

For the three months ended July 28, 2024, NVIDIA reported a gross profit of $22,574 million and a cost of revenue of $7,466 million.

**改进后的系统（对）：**

For the three months ended July 28, 2024, NVIDIA reported gross profit of $22,574 million. Its cost of revenue for that quarter was $7,466 million. These figures are in millions, as stated in the income statement header, and they reconcile to revenue of $30,040 million ($30,040 - $7,466 = $22,574).

## 7. If someone holding stock options under NVIDIA's equity incentive plan has to stop working because they become disabled, how long do they have to exercise the options?

范围：附件，第 50 页（q363）

参考答案：Unless an agreement provides otherwise, they may exercise the option or SAR (to the extent exercisable at termination) until the earlier of 12 months after the termination of service or the expiration of the award's term; if not exercised in that time, it terminates.

**基线（错）：**

If a participant holding stock options under NVIDIA's equity incentive plan has to stop working because they become disabled, the option or SAR will become fully vested and exercisable as of the date of termination of Continuous Service due to Disability. The plan text does not specify a separate exercise period after termination due to Disability, implying the participant can exercise the options immediately upon termination due to Disability. This is stated in section 5(f) and referenced in section 5(k) regarding non-exempt employees.

**改进后的系统（对）：**

Under Section 5(i) of NVIDIA's Amended and Restated 2007 Equity Incentive Plan, if a participant's Continuous Service terminates because of Disability, the participant may exercise the Option or SAR only to the extent it was exercisable as of the termination date, and only until the earlier of (i) 12 months after the termination of Continuous Service or (ii) the expiration of the option's term in the Award Agreement. If the option is not exercised in that window, it terminates. This default applies except where the Award Agreement or another agreement between the participant and the Company provides otherwise. The excerpt does not define "Disability." If the participant dies after a disability-related termination, Section 5(j) generally allows the estate or designated person to exercise within 18 months of death, subject to the option's term, which can extend the period past 12 months.

## 8. When NVIDIA decides whether the targets attached to a performance award under its equity incentive plan were met, who may adjust how achievement is calculated, and what limit applies to those adjustments?

范围：附件，第 63 页（q372）

参考答案：The Committee (or the Board, for awards not intended to qualify as performance-based compensation under Section 162(m)) may adjust the method of calculating attainment of performance goals, for example to exclude the effects of stock-based compensation or the portion of a legal settlement assigned as past infringement. For awards intended to qualify under Section 162(m), the adjustments must be objectively determinable.

**基线（对）：**

When NVIDIA decides whether the targets attached to a performance award under its equity incentive plan were met, the Committee (or, if the Award is not intended to qualify as “performance-based compensation” under Section 162(m) of the Code, the Board) may adjust how achievement is calculated. Any such adjustments must be objectively determinable to the extent that the Award is intended to qualify as “performance-based compensation” under Section 162(m) of the Code. The adjustments may include exclusions such as the effects of stock-based compensation, portions of legal settlements assigned as past infringement, and other specified items.

**改进后的系统（对）：**

The Committee (a committee of one or more Directors to whom the Board has delegated authority) may make these adjustments. For awards not intended to qualify as performance-based compensation under Section 162(m) of the Code, the Board holds this authority instead. The Plan's definition of Performance Goals authorizes it to 'appropriately make adjustments in the method of calculating the attainment of Performance Goals.' The limit is that any such adjustments 'must be objectively determinable' to the extent the award is intended to qualify as performance-based compensation under Section 162(m). The adjustments are also confined to 18 listed categories (e.g., excluding stock-based compensation, restructuring charges, exchange rate effects). The catch-all category (18), allowing 'any other adjustments selected by the Board,' applies only to awards not intended to qualify under Section 162(m). The context states no further limit.

## 9. What does NVIDIA say could stop it from selling to its customers, from its reliance on a small number of buyers to regulation and export controls, and what effects of these has it already seen?

范围：正文，多处汇总，第 36 页（v043）

参考答案：NVIDIA gets a significant amount of revenue from a limited number of partners and distributors: four direct customers made up 14%, 11%, 11% and 10% of second-quarter fiscal 2025 revenue, and two indirect customers buying through system integrators and distributors are each estimated at 10% or more, all in Compute & Networking. Because sales are mostly on purchase orders, customers can cancel or delay with little notice, and losing a large customer or being barred from selling to one by trade restrictions would hurt results. It is also subject to a wide range of laws, and its position in AI has drawn regulators' attention worldwide, including information requests from the French Competition Authority and regulators in the EU, U.S., U.K., China and South Korea, and AI rules such as the EU AI Act adopted in June 2024. U.S. export controls on AI chips have been tightened repeatedly: licensing requirements from the third quarter of fiscal 2023 covering A100 and H100 for China and Russia, extended in October 2023 to China and Country Groups D1, D4 and D5 for products including A100, A800, H100, H800, L4, L40, L40S and RTX 4090. NVIDIA has not received licenses to ship these restricted products to China, has moved some testing, validation, supply and distribution operations out of China and Hong Kong, and has added products that do not require a license; further controls could reduce demand, leave excess inventory and put it at a competitive disadvantage.

**基线（错）：**

NVIDIA states that its ability to sell to customers could be stopped or negatively impacted by several factors including reliance on a small number of buyers, regulatory changes, and export controls. Specifically, the U.S. government (USG) has imposed and may further impose export control rules that restrict the sale and export of NVIDIA's products, particularly GPUs and AI-related semiconductors, to certain countries such as China and regions including the Middle East. These controls may include licensing requirements, restrictions on product use, resale, repair, or transfer, and conditions such as chip tracking and throttling mechanisms that could disable or impair GPUs. Such export controls have already led NVIDIA to transition some operations out of China and Hong Kong, which is costly and time-consuming. The licensing process for exports is slow, uncertain, and may impose onerous conditions, disadvantaging NVIDIA compared to competitors not subject to similar restrictions. Excessive or shifting export controls have already encouraged customers outside China to design out U.S. semiconductors to reduce compliance risks, and overseas governments to favor competitors' products, harming NVIDIA's market position and financial results. Additionally, restrictions by the Chinese government on gaming activities and digital platforms have adversely affected NVIDIA's Gaming and Data Center revenues. The company has also experienced mismatches between supply and demand due to long manufacturing lead times and reliance on third-party manufacturers, which has harmed financial results. Overall, these regulatory and export control challenges have already negatively impacted NVIDIA's business, supply chain, and competitive position, and may continue to do so in the future. (c0069, c0082, c0085, c0087, c0088)

**改进后的系统（错）：**

**Could stop NVIDIA from selling to customers (concentration):** NVIDIA says its revenue depends on a limited number of partners, distributors and customers, and its revenue "could be adversely affected if we lose or are prevented from selling to any of these customers." For Q2 FY2025, direct Customers A, B, C and D represented 14%, 11%, 11% and 10% of total revenue. Indirect Customers B and E were each estimated at 10% or more. NVIDIA also notes that most sales are on a purchase-order basis, so customers can cancel, change or delay orders with little notice and no penalty. Other risks it names include changes in partners' business models or ownership, customers developing their own solutions or buying from competitors, and "our inability to sell to a customer due to U.S. or other countries' trade restrictions."

**Could stop NVIDIA from selling (regulation and export controls):** NVIDIA says U.S. and other governments' export controls, licensing requirements, sanctions and trade restrictions could prevent it from shipping products or serving customers in China, the Middle East and other markets. It also warns that the U.S. government may change export rules at any time, that it may be unable to sell inventory of newly restricted products, and that it could be "effectively excluded from all or part of the China market." Possible further measures include chip tracking and throttling requirements, and controls on networking products. China's government may also restrict sales or use of NVIDIA products.

**Effects NVIDIA says it has already seen:**
- It has not received licenses to ship the restricted A100, A800, H100, H800 and L40S products to China, and the NAC process has not resulted in approvals for exports to Chinese customers.
- It stopped direct sales to Russia and closed its Russian business operations in fiscal 2023. The war in Ukraine has also affected EMEA sales.
- It transitioned some operations, including certain testing, validation, and supply and distribution operations, out of China and Hong Kong.
- Export controls and the possibility of more have negatively impacted demand for its products, and benefit competitors.
- It says its competitive position "has been harmed" by export controls and that licensing requirements have disadvantaged it against certain competitors.
- Export controls have encouraged some customers outside China to design out U.S. semiconductors, and overseas governments have encouraged customers to buy from competitors.

The excerpts do not quantify these effects in revenue or dollar terms.

## 10. Once an award has been granted under NVIDIA's equity incentive plan, what does the company owe the holder and what can it require of or do to the holder, for example on keeping shares available, shareholder rights, job security, reduced working hours and taxes?

范围：附件，多处汇总，第 53 页（v046）

参考答案：The company must keep available at all times the shares needed to satisfy outstanding stock awards and seek the regulatory authority needed to issue them, but it need not register the plan or shares under the Securities Act and is relieved of liability if it cannot obtain that authority at reasonable cost. It has no duty to advise a holder about when or how to exercise, to warn of an expiring award, or to minimize the holder's taxes. A participant has no stockholder rights in award shares until all requirements for exercise or issuance are met and the issuance has been entered into the company's books, and the plan gives no right to continue in service or limits the company's right to terminate. If a participant's time commitment is reduced, such as moving from full-time to part-time, the board may reduce the unvested shares or cash or extend the vesting schedule. Incentive stock options first exercisable in a calendar year above $100,000 of fair market value are treated as nonstatutory stock options. The company may require investment assurances, may satisfy tax withholding by a cash payment, withholding shares (not above the maximum tax required by law), withholding cash or withholding from other amounts payable, and under Section 409A must delay payments due on separation to a specified employee for six months. Other stock awards vest fully if service ends because of death.

**基线（错）：**

Once an award has been granted under NVIDIA's equity incentive plan, the company owes the holder the shares or cash as specified by the award once the participant satisfies all requirements for exercise or issuance and the shares are recorded in the company's books. However, the participant is not deemed a holder with shareholder rights until these conditions are met. The company does not owe the holder any employment or service rights and may terminate employment or service at any time, with or without cause, in compliance with applicable laws and contracts. If the participant's time commitment is reduced (e.g., from full-time to part-time), the company may reduce the number of shares or cash payable or extend the vesting/payment schedule at its sole discretion. Regarding taxes, the company may satisfy withholding obligations by requiring cash payment, withholding shares (up to the maximum required by law), withholding cash from awards, or other methods specified in the award agreement. There is no obligation to keep shares available beyond the terms of the award, no guaranteed job security, no guaranteed shareholder rights before issuance, and no guaranteed protection against reduced working hours. These terms are subject to the specific award agreements and applicable laws.

**改进后的系统（对）：**

The excerpt gives the company some obligations and many discretionary rights. It does not describe every term, since Award Agreements can vary.

**What the company owes or commits to:**
- **Keeping shares available:** During the terms of Stock Awards, the Company will keep available at all times the number of shares of Common Stock reasonably required to satisfy them.
- **Securities-law efforts:** The Company will seek required regulatory authority to grant awards and issue shares. It is not required to register the Plan or awards under the Securities Act, or to seek approval where the cost is unreasonable relative to the benefit, as the Company determines in its sole discretion. If it cannot obtain authority that its counsel deems necessary after reasonable efforts at reasonable cost, it is relieved of liability for failing to issue shares until that authority is obtained.
- **Death of a holder:** For Performance Stock Awards, if Continuous Service ends by death, the award is deemed earned at 100% of target, fully vested as of the date of death, and shares are issued promptly. Other Stock Awards become fully vested on termination of Continuous Service due to death.

**Shareholder rights:** A participant is not treated as a holder of, or given holder rights in, shares subject to an award until (i) all requirements for exercise or issuance under the award are satisfied and (ii) the issuance is entered in the Company's books and records.

**Job security:** Nothing in the Plan or any award confers a right to continue service in the current capacity. The Company or an Affiliate may still terminate employment with or without notice and with or without cause (subject to applicable local law and any employment contract), and may terminate Consultant or Director service under the applicable agreement or bylaws.

**Reduced working hours:** If a participant's regular time commitment is reduced after grant (for example, full-time to part-time), the Board may in its sole discretion, subject to local law, reduce the unvested shares or cash subject to the award, extend the vesting or payment schedule, or do both. A reduced portion gives the participant no further right.

**Taxes:**
- The Company may, in its sole discretion, satisfy tax withholding by requiring a cash payment, withholding shares (not above the maximum legally required amount, or any amount needed to avoid liability classification for accounting), withholding cash from cash-settled awards, withholding from other amounts payable, or other methods in the award agreement. It may also withhold from any compensation paid. The Company may use these means in combination.
- The Company has no duty to advise on the timing or manner of exercise, or to warn of pending termination or expiration. Neither the Company nor its Affiliates must minimize the holder's tax consequences.
- Deferrals are permitted where the Board allows, and must comply with Section 409A. For a publicly traded company's specified employee, separation-related payments of deferred compensation generally cannot be paid for six months after separation or death, unless the award agreement provides otherwise.

**Other company powers:**
- **Performance awards:** The Committee (or Board, for awards not intended to be performance-based under Section 162(m)) conclusively determines performance periods, goals and attainment in its sole discretion. For 162(m) awards, the Committee may reduce or eliminate the benefit after goals are met.
- **Clawback:** Awards are subject to recoupment under required clawback policies (exchange listing standards, Dodd-Frank, or other law). The Board may also add clawback or recovery terms in an award agreement, including a reacquisition right over previously acquired shares upon Cause.
- **Incentive stock options:** Amounts exceeding the $100,000 annual first-exercisable limit, or otherwise not complying with ISO rules, are treated as nonstatutory options.
- **Investment assurances:** The Company may require knowledge-and-experience assurances or purchaser representatives, and investment-intent assurances, as a condition of exercise or acquisition, unless the shares are registered or counsel determines the requirement is unnecessary. It may also place transfer-restricting legends.
- **Capitalization adjustments:** On a Capitalization Adjustment, the Board adjusts the plan's share limits and outstanding awards' share numbers and prices, and its determination is final and binding.

合计：基线答对 3 道，改进后的系统答对 9 道。
