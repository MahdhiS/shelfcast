# Checks that the modelling sample is read with the smaller column types.
# A tiny file with 2 rows and every column is written to a temporary folder, then read back.

import pandas as pd

from shelfcast.data import load_modelling_sample, DECIMAL_COLUMNS, SMALL_NUMBER_COLUMNS, TEXT_COLUMNS


def test_load_modelling_sample_uses_small_types(tmp_path):
    # 1. a tiny table with the same columns as the sample (date as text, like a Spark export)
    tiny = pd.DataFrame({
        'date': ['2017-07-01', '2017-07-02'],
        'store_nbr': [1, 1],
        'item_nbr': [96995, 96995],
        'sales': [2.0, 0.0],
        'item_class': [1093, 1093],
    })
    for column in DECIMAL_COLUMNS:
        tiny[column] = [1.5, 0.0]
    for column in SMALL_NUMBER_COLUMNS:
        tiny[column] = [1, 0]
    for column in TEXT_COLUMNS:
        tiny[column] = ['grocery_i', 'grocery_i']

    # 2. write it as a Parquet file in pytest's temporary folder, then read it back
    path = tmp_path / 'tiny_sample.parquet'
    tiny.to_parquet(path)
    sample = load_modelling_sample(path)

    # 3. the date is a real date, and each group of columns has its smaller type
    assert pd.api.types.is_datetime64_any_dtype(sample['date'])
    for column in DECIMAL_COLUMNS:
        assert sample[column].dtype == 'float32'
    for column in SMALL_NUMBER_COLUMNS:
        assert sample[column].dtype == 'int8'
    for column in TEXT_COLUMNS:
        assert sample[column].dtype == 'category'

    # 4. the real sales keep 8 bytes, because every model is scored against them
    assert sample['sales'].dtype == 'float64'

def test_load_modelling_sample_skips_missing_columns(tmp_path):
    # the final model files have only 22 columns: a column that is not in the file is skipped, not an error

    # 1. a tiny table with only a few of the columns
    tiny = pd.DataFrame({
        'date': ['2017-07-01', '2017-07-02'],
        'store_nbr': [1, 1],
        'item_nbr': [96995, 96995],
        'sales': [2.0, 0.0],
        'sales_capped': [2.0, 0.0],
        'day_of_week': [6, 7],
        'family': ['grocery_i', 'grocery_i'],
    })

    # 2. write it and read it back
    path = tmp_path / 'tiny_final_file.parquet'
    tiny.to_parquet(path)
    sample = load_modelling_sample(path)

    # 3. the columns that are there get their smaller types, and no column is added
    assert sample['sales_capped'].dtype == 'float32'
    assert sample['day_of_week'].dtype == 'int8'
    assert sample['family'].dtype == 'category'
    assert len(sample.columns) == 7