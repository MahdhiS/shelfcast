from shelfcast.reasons import reason_in_words

# the 25 inputs of the final spike classifier (databricks/03_export_modelling_data.ipynb, section 24,
# plus store_nbr and item_nbr)
CLASSIFIER_INPUTS = [
    'sales_14_days_before', 'sales_21_days_before', 'sales_28_days_before', 'sales_364_days_before',
    'average_sales_14_to_20_days_before', 'average_sales_14_to_41_days_before',
    'day_of_week', 'day_of_month', 'family',
    'is_december', 'is_holiday', 'is_additional_holiday', 'is_event', 'is_earthquake_week', 'on_promotion',
    'store_nbr', 'item_nbr', 'item_class', 'is_perishable',
    'city', 'state', 'store_type', 'store_cluster',
    'store_transactions_14_days_before', 'family_sales_14_days_before',
]


def test_every_classifier_input_has_a_sentence():
    # no input may fall back to the raw "name = value" form
    for input_name in CLASSIFIER_INPUTS:
        sentence = reason_in_words(input_name, '1')
        assert ' = ' not in sentence, input_name


def test_same_weekday_sales():
    assert reason_in_words('sales_14_days_before', '0.0') == 'Sold 0 units on the same weekday 2 weeks earlier'
    assert reason_in_words('sales_364_days_before', '12.5') == 'Sold 12.5 units on the same weekday a year earlier (52 weeks)'


def test_empty_values():
    assert reason_in_words('sales_364_days_before', 'empty') == 'No sales record on the same weekday a year earlier (52 weeks)'
    assert reason_in_words('average_sales_14_to_41_days_before', 'nan') == \
        'Usual sales level: no sales record (the 4 weeks before the last 2)'


def test_average_sales_rounded_to_one_decimal():
    assert reason_in_words('average_sales_14_to_41_days_before', '2.4285714') == \
        'Usual sales level: about 2.4 units a day (the 4 weeks before the last 2)'


def test_big_numbers_get_a_thousands_separator():
    assert reason_in_words('store_transactions_14_days_before', '1250.0') == \
        'Customer visits to the store 2 weeks earlier: 1,250 receipts'


def test_calendar():
    assert reason_in_words('day_of_week', '6') == 'A Saturday'
    assert reason_in_words('day_of_week', '7.0') == 'A Sunday'
    assert reason_in_words('day_of_month', '1') == 'Day 1 of the month'


def test_flags_on_and_off():
    assert reason_in_words('on_promotion', '1') == 'On promotion that day'
    assert reason_in_words('on_promotion', '1.0') == 'On promotion that day'
    assert reason_in_words('on_promotion', '0') == 'Not on promotion that day'
    assert reason_in_words('is_perishable', 'True') == 'A perishable item'


def test_names_and_codes():
    assert reason_in_words('item_nbr', '103665.0') == 'The item itself (its own sales history)'
    assert reason_in_words('family', 'dairy') == 'The product family (dairy)'
    assert reason_in_words('item_class', '2124') == "The item's product class"


def test_unknown_input_is_shown_as_it_is():
    assert reason_in_words('is_payday', '1') == 'is_payday = 1'