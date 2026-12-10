# How forecasts are evaluated

How every forecast in Shelfcast is split and scored, from the simplest baseline to the last model. Every modelling notebook follows this page, so all forecasts are compared in the same way.

Question numbers refer to the exploratory analysis in notebooks/02_eda.ipynb (for example, "EDA 2.3" means question 2.3). DI numbers refer to docs/data_issues.md.

## The plan in short

| | |
|---|---|
| Split | by time, never at random |
| Windows | 5: 4 validation folds and 1 test |
| One window | a forecast date and the 14 days after it |
| Main score | WAPE (the total error as a share of the units sold) |
| Also reported | MAE (the error in units) and bias (too high or too low) |
| Scored against | the real sales, never the capped sales |
| Score to beat | the 4-week baseline: WAPE 61.2% on the 4 validation folds (section 9) |
| Code | src/shelfcast/windows.py (the windows) and src/shelfcast/metrics.py (the scores), checked by tests/test_windows.py and tests/test_metrics.py |

## 1. Why the split is by time

A forecast predicts the future from the past. So a model must only learn from days before the days it is tested on.

**Example:** one item sells 10 on Monday, 12 on Tuesday, 11 on Wednesday, 30 on Thursday, 29 on Friday and 31 on Saturday. A random split could put Monday, Wednesday and Friday in training, and Thursday in testing. The model has seen Wednesday and Friday, the days on both sides of Thursday, so forecasting Thursday is easy. In real life, nobody knows Friday's sales on Wednesday evening. The score would be too good to be true. This is called **leakage**: information from the future leaks into training.

So every window trains only on days up to its forecast date, and is scored on the days after it.

## 2. Several windows, not one

One 14-day window could be a lucky or an unlucky fortnight, for example one with a holiday or a wave of promotions. Then the score would describe that fortnight, not the model.

So the forecast is tested at 5 points in time. This is called **rolling-origin cross-validation** (also called backtesting). Each window trains on everything before its forecast date, and is scored on the next 14 days. Then the forecast date moves forward:

```
Fold 1: |== train ==|-- 14 days --|                                        (December 2016)
Fold 2: |============== train ==============|-- 14 days --|
Fold 3: |================ train ================|-- 14 days --|
Fold 4: |================== train ==================|-- 14 days --|
Test:   |==================== train ====================|-- 14 days --|
                                                   the forecast date moves forward
```

The training data grows as the forecast date moves forward, as it would in real use.

Normal k-fold cross-validation does not work here: it shuffles rows into groups, so the future can leak into training.

## 3. The 5 windows

| Window | Role | Forecast date | Scored days |
|---|---|---|---|
| fold_1 | validation | Tuesday 2016-12-13 | 2016-12-14 to 2016-12-27 |
| fold_2 | validation | Tuesday 2017-06-20 | 2017-06-21 to 2017-07-04 |
| fold_3 | validation | Tuesday 2017-07-04 | 2017-07-05 to 2017-07-18 |
| fold_4 | validation | Tuesday 2017-07-18 | 2017-07-19 to 2017-08-01 |
| test | test | Tuesday 2017-08-01 | 2017-08-02 to 2017-08-15 |

**The forecast date** is the day the forecast is made. Picture a store manager on Tuesday 1 August 2017, at closing time. They know every sale up to and including that Tuesday. They want forecasts for Wednesday 2 August to Tuesday 15 August. A model must follow the same rule: every number it uses must be known on the forecast date. docs/features.md explains how the inputs follow this rule.

## 4. How the dates were chosen

Only one date is fixed by the data. The others follow from it.

**1. The test is the last 14 days of the data.** The last day with real sales is 2017-08-15. (Kaggle's own test days, 16 to 31 August 2017, have no sales, so they cannot be scored.) So the test scores 2017-08-02 to 2017-08-15, and its forecast date is the day before: 2017-08-01.

**2. The 3 summer folds step back 14 days at a time from the test.** Their forecast dates are 2017-07-18, 2017-07-04 and 2017-06-20. Each fold's scored days end where the next one's begin, so there are no gaps and no overlaps.
- Why right before the test: these weeks are the closest match to the test period, in the same season.
- Why 3: 3 to 5 folds is a common practical number. Each extra fold means one more training run for every choice that is tested, and more folds rarely change which choice wins.

**3. Every forecast date is a Tuesday.** 2017-08-01 is a Tuesday, and stepping back 14 days always lands on the same weekday. So in every window, 1 day ahead is a Wednesday and 7 days ahead is a Tuesday. The windows can then be compared day by day.

**4. One fold is in December.** December is the busiest month: it is the only month that is high every year, by 11% to 19% (EDA 2.3). Ecuador sits on the equator, and weather changes sales by about 1% or less (EDA 7.1, 7.2). So December is different because of Christmas shopping, not because of weather. If every fold were in summer, a choice that works in summer but fails at Christmas would not be caught.
- **Why December 2016:** a fair December fold needs a December in the data, and both training starts (section 6) must have learned from an earlier December.

| December | Training from 2014-04-01 | Training from 2015-07-01 | Usable? |
|---|---|---|---|
| 2014 | no earlier December | not started yet | no |
| 2015 | has December 2014 | no earlier December | no |
| 2016 | has December 2014 and 2015 | has December 2015 | yes |
| 2017 | not in the data (it ends on 2017-08-15) | | no |

- **Why the forecast date is 2016-12-13:** the 14 scored days (14 to 27 December) cover the run-up to Christmas, Christmas, and the days just after. This is the hardest fortnight of the year for a grocery chain. It is a Tuesday, like the other forecast dates.
- **Validation, not test:** with only one usable December, it can do one job. It is used for validation, so that choices are also judged on the peak season. A wrong choice for Christmas is a bigger risk than a slightly optimistic December score.
- **Limitation:** December accuracy comes from a validation fold, because the data holds only one usable December.

## 5. Validation and test

| Part | Its job |
|---|---|
| Validation (folds 1 to 4) | Making choices: which inputs to keep, which settings, which training start. May be looked at many times. |
| Test | The final, honest score. Looked at once, at the end, for every model. If choices were tuned on it, the model would slowly fit those exact days, and the score would no longer be honest. |

**How the folds are combined:** a simple average of the 4 fold scores, so each fortnight counts the same.

**What every model reports:** the score of each fold (so December can be seen on its own), the average of the 4 folds, and the test score.

## 6. The training start: two options, and the folds decide

Promotions were not recorded before 2014-04-01 (EDA 5.1, DI-13). So no model trains on earlier days.

- **From 2014-04-01:** more data (1,205 days up to the last fold's forecast date) and more Decembers to learn from. But the early period has two problems. The number of items selling per day jumps up and down before mid-2015 (EDA 2.1, DI-26). And promotions look under-recorded in the first months: 2.6% of items selling were on promotion in 2014, against 9.9% in 2016 (EDA 5.1, DI-27).
- **From 2015-07-01:** after both problems, so cleaner. But less data: 749 days.

It is not possible to know in advance which matters more. So each model is trained both ways, and the start with the lower average WAPE over the 4 validation folds is kept. The baselines do not train, so this choice only applies to the models.

**Result:** the start was tested with LightGBM, the main model (notebooks/05_lightgbm.ipynb, section 8). Trained from 2015-07-01, it scored 56.74% WAPE on the 4 folds (bias -1.23%), against 57.57% (bias +0.20%) from 2014-04-01, and the later start was better in every fold, December included. So the final model trains from 2015-07-01. Ridge, the linear benchmark, was trained from 2014-04-01 only.

## 7. Which rows are scored

The scored rows come from the feature table (docs/features.md), so every forecast is scored on exactly the same rows.

| Rule | What it means | Basis |
|---|---|---|
| Which days | the 14 days after the forecast date, only on days the store was open (it sold something that day) | a store that sold nothing all day was closed, for example on Christmas Day (DI-11, DI-12) |
| Which series | every series (one item in one store) that had its first sale on or before the forecast date | a series that starts later did not exist on the forecast date, so it has no history to forecast from |
| No sale row | counts as 0 sales | the raw data has no row for a day with no sale (DI-11) |
| Returns | count as 0 | demand cannot be negative (DI-14) |
| Which sales | the real sales (sales), never the capped sales (sales_capped) | the cap is only for training (DI-15), so it cannot make a score look better |

**Series are not dropped for a long break with no sale.** In the exploratory analysis, most long breaks ended with a sale: 88.2% of breaks of 28 days or more (EDA 1.5). So a long break is not a sign that a series has stopped.

The two rules work together:

| Series | Example | Scored? |
|---|---|---|
| On a long break with no sale | it sold in the past, then nothing for 3 months | yes: it existed on the forecast date |
| Not started yet | its first sale is during the scored days | no: it did not exist on the forecast date |

```
on a long break:  first sale .... 0 0 0 0 0 0 0 0 0 0 | forecast date | scored days   -> scored
not started yet:                                      | forecast date | first sale    -> not scored
```

**How this is done in code:** a series is scored in a window if it has at least one row in the 28 days up to and including the forecast date. The feature table gives a series a row on every open day from its first sale on, with 0 sales on the days it sold nothing. So a series on a long break still has rows there, all with 0 sales. A series that has not started yet has none.

**Not covered:** forecasts for brand-new items with no history. This is a different problem, and it is out of scope.

## 8. The scores

| Score | Formula | What it answers |
|---|---|---|
| WAPE (the main score) | sum of the absolute errors, divided by the sum of the real sales, times 100 | How big are the errors, as a share of what was sold? |
| MAE | the average absolute error | How many units wrong, on average, per series per day? |
| Bias | (sum of the forecasts minus sum of the real sales), divided by the sum of the real sales, times 100 | Do the forecasts run too high or too low overall? |

An absolute error is the error without its sign: forecasting 12 when 10 sold and forecasting 8 when 10 sold are both an error of 2.

**Why bias is needed next to WAPE.** One item sells 10 a day for 4 days (40 in total):

| | Day 1 | Day 2 | Day 3 | Day 4 | WAPE | Bias |
|---|---|---|---|---|---|---|
| Real sales | 10 | 10 | 10 | 10 | | |
| Model X | 12 | 12 | 12 | 12 | 8 / 40 = 20% | +20% |
| Model Y | 12 | 8 | 12 | 8 | 8 / 40 = 20% | 0% |

Both models are 2 units off every day, so both have a WAPE of 20%. But Model X is always too high, and the store would throw away food every day. Only bias shows the difference:
- **above 0:** forecasts too high, which means waste, especially for fresh food;
- **below 0:** forecasts too low, which means empty shelves and lost sales.

**Why WAPE and not MAPE.** MAPE divides each day's error by that day's sales, then averages. On a day with 0 sales that is a division by zero, and 33.1% of the days in a series' active period have no sales (EDA 1.1). WAPE adds up all the errors first and divides once, by all the units sold, so zero days cause no problem. WAPE also gives more weight to the items that sell more, where most of the stock is.

**Scores are always in real units.** If a model learns a changed target (for example log1p of the sales), its forecasts are turned back into units before scoring.

**The code:** src/shelfcast/metrics.py has the three functions: mae (from scikit-learn), wape and bias. Every notebook imports them from there, so every forecast is scored by the same code. tests/test_metrics.py checks them on the Model X and Model Y example above (run with uv run pytest).

**Per family (DI-16).** Some families are sold in kilograms and others in pieces, so one overall number mixes the two. notebooks/07_model_analysis.ipynb (section 5) reports the WAPE and the bias of every family, next to the baseline's and each family's share of the units sold. The same notebook splits the scores by sales size, promotion days, city, store and demand type.

## 9. The score to beat

Two baselines set the score that every model must beat (notebooks/03_baselines.ipynb). Both forecast a day from the same weekday in the days up to the forecast date:
- **Baseline 1 (last week):** the sales on the same weekday in the last 7 days.
- **Baseline 2 (4 weeks):** the average sales on the same weekday in the last 28 days.

| Baseline | WAPE, average of 4 folds | WAPE, test | Bias, fold_1 (December) |
|---|---|---|---|
| Baseline 1: last week | 68.7% | 74.4% | -21.0% |
| Baseline 2: 4 weeks | 61.2% | 62.1% | -21.2% |

The rule, set before the scores: the baseline with the lower average WAPE over the 4 folds is the score to beat. So **a model must beat a WAPE of 61.2% on the 4 validation folds**.

Both baselines forecast December too low, by about a fifth. A forecasting model should also bring that bias closer to 0.

**Result:** on the 4 validation folds of the 10% modelling sample, the tuned LightGBM model scored 53.26% WAPE (bias -3.57%), against 61.0% for the 4-week baseline on the same sample (notebooks/05_lightgbm.ipynb). The final model, trained on every series from 2015-07-01, was scored once on the test window: 54.41% WAPE (bias +3.32%), against 62.15% (bias +3.79%) for the 4-week baseline on the same rows (notebooks/06_final_models.ipynb). notebooks/07_model_analysis.ipynb (section 11) explains how to read this number.

## Words used

| Word | Meaning |
|---|---|
| **Series** | The daily sales of one item in one store. |
| **Forecast date** | The day a forecast is made. The forecast covers the next 14 days. |
| **Window** | One forecast date and the 14 days after it, which are scored. |
| **Fold** | A validation window. There are 4. |
| **Validation** | The windows used to make choices. |
| **Test** | The last window, scored once at the end. |
| **Rolling-origin cross-validation** | Testing a forecast at several forecast dates, each trained only on the days before it. Also called backtesting. |
| **Leakage** | Using information that would not be known on the forecast date. It makes a forecast look better than it really is. |
| **WAPE** | Weighted absolute percentage error: the total error as a share of the units sold. |
| **MAE** | Mean absolute error: the average error in units. |
| **Bias** | Whether the forecasts are too high (above 0) or too low (below 0) overall. |