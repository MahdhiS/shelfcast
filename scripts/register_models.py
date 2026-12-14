# Registers the two final models in the MLflow model registry, so batch scoring can load them by name.
# Each model is added to the run that made it, so the registry can link every version back to its settings and its test score.
# Safe to run again: a model that is already registered from its run is skipped.
# Run from the repo root: uv run python scripts/register_models.py

import lightgbm as lgb
import mlflow
import pandas as pd
from mlflow import MlflowClient
from mlflow.models import infer_signature

# the same tracking store as the notebooks (they point to it as sqlite:///../mlflow.db from notebooks/)
mlflow.set_tracking_uri('sqlite:///mlflow.db')
client = MlflowClient()


def register_model(model_name, run_id, model_file, data_file):
    # 1. skip the model if a version made from this run already exists
    filter_text = f"name = '{model_name}' and run_id = '{run_id}'"
    existing_versions = client.search_model_versions(filter_text)
    if len(existing_versions) > 0:
        version = existing_versions[0].version
        print(model_name, ': already registered as version', version)
        return version

    # 2. the trained model, from its LightGBM text file
    model = lgb.Booster(model_file=model_file)

    # 3. a few rows with the model's own columns, in the order the model stores them (used only for the signature)
    #    MLflow has no category type, so the name columns are recorded as text or numbers, as they are in the file
    model_columns = model.feature_name()
    data_rows = pd.read_parquet(data_file, columns=model_columns)
    example_rows = data_rows.head(5)
    signature = infer_signature(example_rows)

    # 4. reopen the original run and log the model there in the MLflow Model format, then register it
    with mlflow.start_run(run_id=run_id):
        logged_model = mlflow.lightgbm.log_model(model, name='model', signature=signature,
                                                 registered_model_name=model_name)
    version = logged_model.registered_model_version

    print(model_name, ': registered as version', version)
    print('columns in the signature: ', len(model_columns))
    return version


# the final forecaster: notebooks/06_final_models.ipynb, run final_lightgbm_100_percent
forecaster_version = register_model('shelfcast_forecaster',
                                    'd5e655c8fe4f4b78a216aabd5b9558af',
                                    'data/processed/final_lightgbm_all_series.txt',
                                    'data/processed/test_window_all_series.parquet')

# the spike classifier: notebooks/08_spike_classifier.ipynb, run lightgbm_final_every_series_test
classifier_version = register_model('shelfcast_spike_classifier',
                                    '9791e94a505f4645a82c459bb86bdab1',
                                    'data/processed/spike_classifier_all_series.txt',
                                    'data/processed/classifier_test_window_all_series.parquet')

# the spike threshold (chosen on the validation folds in notebook 08, section 8) travels with its model version
threshold_table = pd.read_csv('data/processed/spike_classifier_threshold.csv')
threshold = threshold_table['chosen_threshold'][0]
client.set_model_version_tag('shelfcast_spike_classifier', classifier_version, 'threshold', str(threshold))

# the alias champion points to the version in use
client.set_registered_model_alias('shelfcast_forecaster', 'champion', forecaster_version)
client.set_registered_model_alias('shelfcast_spike_classifier', 'champion', classifier_version)

print()
print('champion versions: ')
for model_name in ['shelfcast_forecaster', 'shelfcast_spike_classifier']:
    champion = client.get_model_version_by_alias(model_name, 'champion')
    print(model_name, ': version', champion.version, ', run', champion.run_id, ', tags', champion.tags)