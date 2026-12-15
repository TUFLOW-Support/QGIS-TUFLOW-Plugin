from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from .temporal_controller_widget import temporal_controller

logger = logging.getLogger('tuflow_viewer')

_DEFAULT_TIME = datetime(1990, 1, 1, tzinfo=timezone.utc)


class TemporalState:
    """The combined start/end time and timestep of all loaded outputs, and syncing them to the QGIS
    temporal controller. Available as `TuflowViewer.temporal`.
    """

    def __init__(self):
        self.start_time = None
        self.end_time = None
        self.timestep = None
        self.initialised = False

    def recalculate(self, outputs: dict):
        """Recalculates the combined temporal properties from `outputs` ([id] = output). Outputs that are
        no longer valid in QGIS are removed from `outputs`.
        """
        if not outputs:
            self.start_time = None
            self.end_time = None
            self.timestep = None
            self.initialised = False
            return

        # first check results that have an explicit reference time
        start_time = None
        start_times = [output.start_time for output in outputs.values() if output.has_reference_time]
        if start_times:
            start_time = min(start_times)

        # else consider all results
        if not start_time:
            start_times = [output.start_time for output in outputs.values() if output.start_time is not None]
            if start_times:
                start_time = min(start_times)

        if start_time is not None:
            self.start_time = start_time
            for key, output in outputs.copy().items():
                if not output.has_reference_time:
                    times = output.times(fmt='relative')
                    if times:
                        output.reference_time = start_time - timedelta(hours=min(times))
                    else:
                        output.reference_time = start_time
                    try:
                        output.init_temporal_properties()
                    except RuntimeError:
                        logger.warning(
                            f'An output is no longer present in QGIS. Most likely it was not removed correctly '
                            f'from TUFLOW Viewer due to a previous warning/error: {output}')
                        outputs.pop(key, None)

        end_time = [output.end_time for output in outputs.values() if output.end_time is not None]
        if end_time:
            self.end_time = max(end_time)
        timestep = [output.timestep for output in outputs.values() if output.timestep is not None]
        if timestep:
            self.timestep = min(timestep) - 0.001  # add a small amount to avoid floating point issues

    @staticmethod
    def init_controller(start_time: datetime, end_time: datetime, timestep: float):
        if not timestep:
            return
        temporal_controller.show()
        temporal_controller.activate_temporal_navigation()
        temporal_controller.start_time = start_time
        temporal_controller.end_time = end_time
        temporal_controller.timestep = timestep
        temporal_controller.units = 'seconds'

    def configure(self, outputs: dict):
        self.recalculate(outputs)
        self.init_controller(self.start_time, self.end_time, self.timestep)

    @staticmethod
    def _qgis_range_time(end: bool) -> datetime:
        from qgis.utils import iface
        if not iface:
            return _DEFAULT_TIME
        date_range = iface.mapCanvas().temporalRange()
        qdt = date_range.end() if end else date_range.begin()
        if not qdt.isValid():
            return _DEFAULT_TIME
        dt = qdt.toPyDateTime()
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt

    @staticmethod
    def qgis_current_time() -> datetime:
        """Returns the current time from the QGIS map canvas temporal range."""
        return TemporalState._qgis_range_time(False)

    @staticmethod
    def qgis_time_range_end() -> datetime:
        """Returns the end time from the QGIS map canvas temporal range."""
        return TemporalState._qgis_range_time(True)
