# The feature table

The table the forecasting models learn from: shelfcast.features.daily_sales_features on Databricks, built by databricks/02_build_features.ipynb.

Every number on this page is printed by that notebook, or by notebooks/02_eda.ipynb where a question number is given (for example, "EDA 2.2" means question 2.2 in the EDA notebook).

## The table in short

| | |
|---|---|
| One row | one item, in one store, on one day the store was open |
| Days | 2014-04-01 to 2017-08-15 |
| Rows | 160,737,414 |
| Columns | 35: 3 keys, 2 targets, 30 inputs |
| Series | 174,642 (one item in one store, step 3 of the notebook) |

**How it is built** (details in the notebook):
1. A series starts at its first sale and runs to 2017-08-15, the last day of the data.
2. A day with no sale row gets 0 sales, but only if the store sold something that day (an open day). Closed days, such as Christmas, get no row.
3. 7 product families have no sales from 2015-01-01 until May or June 2015 (EDA 1.6, DI-28). Their series start again after that gap.
4. Returns (negative sales) count as 0 (DI-14).
5. A few very large days are capped for training (DI-15).

**The leakage rule:** the models forecast 14 days ahead. So every input is known 14 days before its day: the lags look back 14 days or more, and everything else is known in advance (the calendar, holidays, the item, the store).

## Keys

| Column | Meaning |
|---|---|
| date | the day |
| store_nbr | the store (54 stores) |
| item_nbr | the item |

## Targets

| Column | Meaning | Used for |
|---|---|---|
| sales | the real units sold that day; 0 on an open day with no sale; returns count as 0 | scoring: every model is scored against the real sales |
| sales_capped | sales, with a few very large days lowered (the cap below) | training |

**The cap (DI-15):** a day is capped if it sold more than 10 times the item's usual sales (the average over the 28 days before it) and more than 214 units. A capped day gets the higher of these two lines. The first day of a series has no usual sales, so it is never capped.
- Capped days: 11,833, which is 0.0074% of all days.
- Those days held 4,222,071.9 units, 0.48% of all 879,510,947.7 units in the table.
- The biggest day, 89,440 units (store 39, item 1976284, 2016-10-07), becomes 1,551.1.
- How 10 and 214 were chosen: docs/data_issues.md, DI-15.

## Inputs: core columns

The exploratory analysis showed that these change sales. The models always use them.

| Column | Meaning | Why (source) | Empty |
|---|---|---|---|
| sales_14_days_before | capped sales on the same weekday 2 weeks earlier | daily sales per item are linked to the sales 14 days earlier, correlation 0.69 (EDA 2.4) | 1.35% |
| sales_21_days_before | the same weekday 3 weeks earlier | the link repeats every 7 days (EDA 2.4) | 1.77% |
| sales_28_days_before | the same weekday 4 weeks earlier | correlation 0.62 (EDA 2.4) | 2.19% |
| sales_364_days_before | the same weekday 52 weeks earlier | correlation 0.59 (EDA 2.4) | 22% |
| average_sales_14_to_20_days_before | average capped sales over the 7 days from 14 to 20 days earlier: the recent level | | 0.84% |
| average_sales_14_to_41_days_before | average capped sales over the 28 days from 14 to 41 days earlier: a steadier level | | 0.84% |
| day_of_week | 1 = Monday to 7 = Sunday | Sundays sell 20% to 28% more than an average day, Thursdays 16% to 17% less (EDA 2.2) | 0 |
| day_of_month | 1 to 31 | the first day of the month sells 15% more than normal (EDA 4.1) | 0 |
| is_december | 1 in December | December is the only month that is high every year, by 11% to 19% (EDA 2.3) | 0 |
| is_holiday | 1 on a national holiday or bridge day | about 9% more (EDA 3.1) | 0 |
| is_additional_holiday | 1 on the extra days around Christmas | 22% more (EDA 3.1) | 0 |
| is_event | 1 on a national event day | 3% less (EDA 3.1) | 0 |
| is_earthquake_week | 1 from 2016-04-16 to 2016-04-22 | sales per item rose 42% more than in the same week of 2015 (EDA 6.1) | 0 |
| on_promotion | 1 if the item was on promotion | the median series sells 30% more on promotion days (EDA 5.2) | 0 |
| family | the product family, for example beverages | | 0 |

**Why the lags are empty sometimes:** a lag is empty when it points before the series' first sale or at a closed day. sales_364_days_before is empty in a series' first year. LightGBM can use empty values as they are. Ridge needs them filled; that is planned for the modelling notebook.

**Why whole weeks:** 14, 21, 28 and 364 days always land on the same weekday, so a Sunday is compared with a Sunday.

## Inputs: candidate groups

Each group is tested by the forecasting model, one group at a time. A group is kept only if it lowers the average WAPE over the 4 validation folds. The test window is used once, at the end.

| Group | Columns | Why it is only a candidate |
|---|---|---|
| Store columns | city, state, store_type, store_cluster | not tested in the exploratory analysis |
| Item columns | item_class, is_perishable | not tested in the exploratory analysis |
| Extra calendar columns | month, is_payday, is_work_day, is_day_before_holiday, is_day_after_holiday | small or mixed effects on average (EDA 2.3, 3.1, 3.3, 4.1), but they may help for some families or stores |
| Local holidays | is_local_holiday, is_regional_holiday | no effect on average (EDA 3.2) |
| Store and family sales, 14 days before | store_transactions_14_days_before (empty 0.93%), family_sales_14_days_before (empty 2.03%) | show if a store or a family has been busy lately; not tested in the exploratory analysis |

store_transactions_14_days_before and family_sales_14_days_before are built with a date shift: each value's date is moved 14 days forward, then joined on the date. The transactions table has no row on some days, so counting rows back would go wrong.

## Left out on purpose

| Left out | Why |
|---|---|
| Same-day transactions and same-day family sales | only known after the day ends: leakage |
| Actual weather | only known after the day, and it changed sales by about 1% or less (EDA 7.1, 7.2) |
| Oil price | no real link to sales (EDA 4.2) |
| Lags shorter than 14 days (for example 7 days) | for a forecast 8 to 14 days ahead, 7 days earlier is still in the future on the forecast date: leakage |

## Checks (all in databricks/02_build_features.ipynb)

- Every sale row landed on exactly one day: 124,836,676 sale rows, and the totals match to the last digit (1,070,260,304.618047 units, as exact decimals).
- The lags count days, not rows: checked by hand on store 1, item 103665 around Christmas 2016.
- No join added rows: 160,737,414 rows after every join.
- No empty values in the targets, the promotion flag, the calendar columns or the item and store columns.
- Leakage check: on the 157,330,839 rows where the day 14 days earlier exists, a second method (the date shift) gives the same sales_14_days_before on every row. 0 rows differ.
## Built from this table: the spike labels

The spike classifier (notebooks/08_spike_classifier.ipynb) needs a yes/no label for each day. databricks/03_export_modelling_data.ipynb (section 22) builds it from this table and saves it as shelfcast.features.spike_labels.

| | |
|---|---|
| One row | one item, in one store, on one labelled day |
| Days | 2015-07-01 to 2017-08-15 |
| Rows | 113,086,086 labelled days, 1,971,294 of them spikes (a spike share of 0.0174) |
| Columns | store_nbr, item_nbr, date, sales, normal_sales, is_spike |

**The rule:** a day is a spike (is_spike = 1) if it sells more than 3 times its normal sales and more than 10 units. normal_sales is the median of the real sales on the same weekday 7, 14, 21 and 28 days before. A day gets a label only if all 4 of those days have a row. The label uses the real sales, not sales_capped, because the cap lowers exactly the big days the label looks for.

**Not an input:** normal_sales uses the day 7 days before, which can be after the forecast date. It builds the label only, and is never given to a model.

**Check:** on the series of the 10% modelling sample, the Spark label gives the same counts as the pandas label in notebook 08 (12,580,038 labelled days; 8,145,194 labelled days with 134,467 spikes from 2015-07-01 to 2016-12-13).

**Exports for the final classifier** (section 24, the 25 inputs of notebook 08 section 7.3 and the label): classifier_train_all_series (110,655,983 labelled days to 2017-08-01) and classifier_test_window_all_series (all 7,306,919 rows from 2017-07-05 to 2017-08-15, with the label where a day has one).