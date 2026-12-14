# Turns one spike reason into a sentence a store manager can read.
# A reason is one input of the spike classifier and its value, from serving.spike_reasons: an input that raised
# the day's chance of a spike the most (SHAP, notebooks/08_spike_classifier.ipynb, section 9; scripts/score_models.py).
# The sentences say what the model used, not what causes a spike.
# The inputs and their meaning: docs/features.md.

WEEKDAYS = {1: 'Monday', 2: 'Tuesday', 3: 'Wednesday', 4: 'Thursday', 5: 'Friday', 6: 'Saturday', 7: 'Sunday'}

# the sales on the same weekday: input name -> how long before
SAME_WEEKDAY_SALES = {
    'sales_14_days_before': '2 weeks earlier',
    'sales_21_days_before': '3 weeks earlier',
    'sales_28_days_before': '4 weeks earlier',
    'sales_364_days_before': 'a year earlier (52 weeks)',
}

# the average daily sales: input name -> [its name for a reader, over which days]
AVERAGE_SALES = {
    'average_sales_14_to_20_days_before': ['Recent sales level', 'the week 2 weeks ago'],
    'average_sales_14_to_41_days_before': ['Usual sales level', 'the 4 weeks before the last 2'],
}

# the yes/no inputs: input name -> [the sentence when it is 1, the sentence when it is 0]
FLAGS = {
    'on_promotion': ['On promotion that day', 'Not on promotion that day'],
    'is_december': ['A day in December', 'Not a day in December'],
    'is_holiday': ['A national holiday', 'Not a national holiday'],
    'is_additional_holiday': ['An extra holiday day around Christmas', 'Not an extra holiday day around Christmas'],
    'is_event': ['A national event day', 'Not a national event day'],
    'is_earthquake_week': ['In the 2016 earthquake week', 'Not in the 2016 earthquake week'],
    'is_perishable': ['A perishable item', 'Not a perishable item'],
}

# the inputs that are names or codes: input name -> the sentence, with {} where the value goes
#     (codes that mean nothing to a reader, like a class number, are left out of the sentence)
NAMES = {
    'store_nbr': 'The store itself (its own sales history)',
    'item_nbr': 'The item itself (its own sales history)',
    'item_class': "The item's product class",
    'family': 'The product family ({})',
    'city': 'The city ({})',
    'state': 'The province ({})',
    'store_type': "The store's type",
    'store_cluster': "The store's group of similar stores",
}


def number_in_words(value):
    # A sales number as text: a whole number without decimals (3, not 3.0), any other number with one decimal (2.4),
    # with a thousands separator (1,250).
    number = round(float(value), 1)
    if number == int(number):
        return '{:,}'.format(int(number))
    return '{:,.1f}'.format(number)


def reason_in_words(input_name, input_value):
    # The sentence for one reason. input_value arrives as text (serving.spike_reasons stores every value as text).
    value = str(input_value)

    # 1. an empty value: score_models.py stores it as the word 'empty' (for example, no sales record a year before)
    is_empty = value in ['empty', 'nan', 'None', '']

    # 2. a whole number can arrive with '.0' at the end (103665.0): drop it
    if value.endswith('.0'):
        value = value[:-2]

    # 3. the sentence for each kind of input
    if input_name in SAME_WEEKDAY_SALES:
        when = SAME_WEEKDAY_SALES[input_name]
        if is_empty:
            return 'No sales record on the same weekday ' + when
        return 'Sold ' + number_in_words(value) + ' units on the same weekday ' + when

    if input_name in AVERAGE_SALES:
        name, period = AVERAGE_SALES[input_name]
        if is_empty:
            return name + ': no sales record (' + period + ')'
        return name + ': about ' + number_in_words(value) + ' units a day (' + period + ')'

    if input_name == 'store_transactions_14_days_before':
        if is_empty:
            return 'Customer visits to the store 2 weeks earlier: no record'
        return 'Customer visits to the store 2 weeks earlier: ' + number_in_words(value) + ' receipts'

    if input_name == 'family_sales_14_days_before':
        if is_empty:
            return 'Sales of this product family in the store 2 weeks earlier: no record'
        return 'Sales of this product family in the store 2 weeks earlier: ' + number_in_words(value) + ' units'

    if input_name == 'day_of_week':
        return 'A ' + WEEKDAYS[int(value)]

    if input_name == 'day_of_month':
        return 'Day ' + value + ' of the month'

    if input_name in FLAGS:
        sentences = FLAGS[input_name]
        if value in ['1', 'True', 'true']:
            return sentences[0]
        return sentences[1]

    if input_name in NAMES:
        return NAMES[input_name].format(value)

    # 4. an input this function does not know: show it as it is, so nothing is hidden
    return input_name + ' = ' + value