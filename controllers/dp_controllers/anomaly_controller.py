from typing import Callable
import pandas as pd

from utils import AppContext, EventBus, EventType
from utils.decorators import require_one_dimensional_dataframe
from services import DataVersionManager, UIMessager
from models import AnomalyProcessor


class AnomalyController:
    """
    Controller for detecting and removing statistical anomalies from the dataset.
    """
    def __init__(self, context: AppContext, anomaly_proc: AnomalyProcessor):
        """    
        Args:
            context: Application context container
            anomaly_proc: Class for anomaly detection operations
        """
        self.context: AppContext = context
        self.event_bus: EventBus = context.event_bus
        self.version_manager: DataVersionManager = context.version_manager
        self.messanger: UIMessager = context.messanger
        self.anomaly_proc: AnomalyProcessor = anomaly_proc

    # @require_one_dimensional_dataframe
    def remove_sigma_anomalies(self, *args, **kwargs) -> None:
        """
        Detect and remove anomalies using the standard deviation threshold method (3 sigma).
        """
        self._remove_anomalies(self.anomaly_proc.detect_sigma_anomalies, "Sigma Filtered")

    # @require_one_dimensional_dataframe
    def remove_asymmetry_anomalies(self, *args, **kwargs) -> None:
        """
        Detect and remove anomalies based on skewness and kurtosis adjustments.
        """
        self._remove_anomalies(self.anomaly_proc.detect_asymmetry_anomalies, "Asymmetry Filtered")

    # @require_one_dimensional_dataframe
    def remove_conf_anomalies(self, gamma: float = 0.95, *args, **kwargs):
        """
        Detect and remove anomalies using confidence interval bounds.
        Confidence level is selected via the gamma spinbox.
        """
        func = lambda data: self.anomaly_proc.detect_conf_anomalies(data, gamma)
        self._remove_anomalies(func, f"Conf. Filtered γ={gamma}")

    def _remove_anomalies(self, detection_func: Callable[[pd.Series], dict], label: str) -> None:
        """
        Detect anomalies in the selected column and drop the corresponding
        rows from the whole dataset (all columns).
        Args:
            detection_func: function that takes a Series and returns a dict with
                            'anomalies' (index labels), 'lower_limit', 'upper_limit'
            label: label used to name the new version of the dataset
        """
        model = self.context.data_model
        if model is None or model.dataframe is None:
            return

        df = model.dataframe.reset_index(drop=True)

        # selected column
        col_idx = model.current_col_idx
        col_name = df.columns[col_idx]
        series = df[col_name]

        if series.isna().any():
            self.messanger.show_error(
                "Missing Values Error",
                "Please handle missing values in the selected column first."
            )
            return

        result = detection_func(series)
        anomalies = result["anomalies"]
        if len(anomalies) == 0:
            self.messanger.show_info("No Anomalies", "No anomalies detected.")
            return

        cleaned = df.drop(index=anomalies).reset_index(drop=True)

        new_model = model.add_version(cleaned, label)
        new_model.anomalies_removed = True

        self.context.data_model = new_model
        self.version_manager.update_current_dataset(new_model)

        self.event_bus.emit_type(EventType.DATA_TRANSFORMED, {
            'model': new_model,
            'series': cleaned.iloc[:, new_model.current_col_idx],
            'label': label,
            'anomalies_count': len(anomalies),
            'bounds': {
                'lower': result['lower_limit'],
                'upper': result['upper_limit']
            }
        })
        self.messanger.show_info(
            "Anomalies Removed",
            f"Removed {len(anomalies)} rows with anomalies in column '{col_name}' "
            f"(applied to all columns).\n"
            f"Lower: {result['lower_limit']:.4f}, Upper: {result['upper_limit']:.4f}"
        )