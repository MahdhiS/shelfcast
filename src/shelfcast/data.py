# Reads the modelling sample with smaller column types, so it takes less memory.
# The files come from databricks/03_export_modelling_data.ipynb: the 10% modelling sample (all 35 columns)
# and the final model files (22 columns). A column that is not in the file is skipped.

import pandas as pd

# decimals that 4 bytes hold well enough: the capped sales and the inputs built from it
# (sales, the real sales, stays at 8 bytes: every model is scored against it)
DECIMAL_COLUMNS = [
    'sales_capped',
    'sales_14_days_before',
    'sales_21_days_before',
    'sales_28_days_before',
    'sales_364_days_before',
    'average_sales_14_to_20_days_before',
    'average_sales_14_to_41_days_before',
    'store_transactions_14_days_before',
    'family_sales_14_days_before',
]

# small whole numbers (yes/no flags, day and month numbers, clusters 1 to 17): 1 byte each
SMALL_NUMBER_COLUMNS = [
    'day_of_week',
    'day_of_month',
    'month',
    'store_cluster',
    'is_december',
    'is_holiday',
    'is_additional_holiday',
    'is_event',
    'is_earthquake_week',
    'on_promotion',
    'is_perishable',
    'is_payday',
    'is_work_day',
    'is_day_before_holiday',
    'is_day_after_holiday',
    'is_local_holiday',
    'is_regional_holiday',
]

# text columns: a category stores each word once, and each row keeps only a small code
TEXT_COLUMNS = ['family', 'city', 'state', 'store_type']


def load_modelling_sample(path):
    # 1. read the file
    sample = pd.read_parquet(path)

    # 2. a Spark date can arrive as text, so make it a pandas date
    sample['date'] = pd.to_datetime(sample['date'])

    # 3. decimals: 4 bytes instead of 8
    for column in DECIMAL_COLUMNS:
        if column in sample.columns:
            sample[column] = sample[column].astype('float32')

    # 4. small whole numbers: 1 byte instead of 4
    for column in SMALL_NUMBER_COLUMNS:
        if column in sample.columns:
            sample[column] = sample[column].astype('int8')

    # 5. text: category instead of one string per row
    for column in TEXT_COLUMNS:
        if column in sample.columns:
            sample[column] = sample[column].astype('category')

    return sample