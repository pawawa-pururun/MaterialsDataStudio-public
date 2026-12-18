"""Shared original row and pair-average preview for measurement editors."""

import numpy as np

from materials_data_studio.core.models import PlotStyle
from materials_data_studio.plotting.plot_spec import CurveSpec, PlotSpec


def branch_preview(root, key, definition):
    values = np.asarray(root.raw_data[key], dtype=float)
    curves = [
        CurveSpec(
            np.arange(len(values), dtype=float),
            values,
            "Raw: " + key,
            PlotStyle(color="#64748B", line_width=1),
        )
    ]
    if root.metadata.get("ppms_kind") == "heat_capacity" and definition is not None:
        try:
            if definition.get("average_pairs"):
                from materials_data_studio.modules.ppms.heat_capacity import (
                    average_adjacent_heat_capacity,
                )

                start, stop = definition["start"], definition["stop"] + 1
                if 0 <= start < stop <= len(values):
                    selection = slice(start, stop)
                    averaged = average_adjacent_heat_capacity(
                        root.raw_data["temperature_k"][selection],
                        {
                            "signal": values[selection],
                            "field_oe": root.raw_data["field_oe"][selection],
                            "source_row_index": np.arange(start, stop, dtype=float),
                        },
                    )
                    curves.append(
                        CurveSpec(
                            (averaged["source_row_start"] + averaged["source_row_stop"]) / 2,
                            averaged["signal"],
                            "Averaged preview",
                            PlotStyle(
                                color="#DC2626", marker="o", line_style="none", marker_size=5
                            ),
                        )
                    )
        except (ValueError, IndexError):
            pass
    return PlotSpec("Original measurement index", key, curves)
