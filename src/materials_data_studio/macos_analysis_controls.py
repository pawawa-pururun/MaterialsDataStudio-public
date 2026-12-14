"""Describe the shared MPMS and PPMS analysis controls for the native Mac inspector."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from materials_data_studio.macos_analysis import CustomPlot, Heat, Magnetization, Transport
from materials_data_studio.macos_fields import Choice, Flag, Integer, Scalar, Text


@dataclass(frozen=True)
class Section:
    label: str
    fields: dict[str, str]
    buttons: tuple[tuple[str, str], ...] = ()
    results: tuple[str, ...] = ()


EXPORT = Section("Figure", {"figure_width": "Width (cm)", "figure_height": "Height (cm)",
                             "figure_dpi": "DPI", "transparent": "Transparent background"})
SAMPLE = {"formula": "Formula", "molar_mass": "Molar mass (g/mol)"}
FIT_RANGE = {"fit_min": "Minimum T (K)", "fit_max": "Maximum T (K)"}
REPORT_ERRORS = {"_calculate_mass", "_calculate_formula", "_create_column", "_recalculate_columns",
                 "_run_fit", "_run_low_fit", "_run_debye_fit", "_run_entropy"}
SECTIONS = {
    Magnetization: (
        Section("Sample", {"sample_weight": "Sample weight (mg)", **SAMPLE},
                (("_calculate_mass", "Calculate Molar Mass"), ("_apply_sample_information", "Apply Sample Information"))),
        Section("Display", {"legend_enabled": "Show Legend"}),
        Section("M–T / Curie–Weiss", {"mt_mode": "Plot Mode", "fit_t_min": "Minimum T (K)", "fit_t_max": "Maximum T (K)",
                                      "mu_eff": "Initial μ_eff", "chi0": "Initial χ₀", "fix_c": "Fix C", "fix_chi0": "Fix χ₀"},
                (("_run_fit", "Run Curie–Weiss Fit"), ("_clear_fit", "Clear Fit")), ("fit_result",)),
        Section("M–H", {"field_unit": "Field unit", "magnetization_unit": "Vertical unit", "center_zero": "Center field around zero"}),
        EXPORT,
    ),
    Heat: (
        Section("Sample", {"mass": "Sample mass (mg)", **SAMPLE, "atoms": "Atoms / formula unit"},
                (("_calculate_formula", "Calculate Formula Values"), ("_save_sample", "Apply Sample Information"),
                 ("_reset_header", "Reset to Header Values"))),
        Section("Plot", {"unit": "Heat-capacity unit", "log_y": "Logarithmic vertical axis", "legend": "Show Legend"}),
        Section("Low-Temperature Fit", {"low_min": "Minimum T (K)", "low_max": "Maximum T (K)",
                                        "low_weighted": "Weight by uncertainty", "fix_low_gamma": "Fix γ at zero"},
                (("_run_low_fit", "Run Low-Temperature Fit"), ("_clear_low_fit", "Clear Fit")), ("low_result",)),
        Section("Debye–Einstein Fit", {"de_min": "Minimum T (K)", "de_max": "Maximum T (K)",
                                     "excluded_ranges": "Excluded ranges", "einstein_terms": "Einstein terms",
                                     "de_weighted": "Weight by uncertainty", "constrain_atoms": "Constrain total atom count",
                                     "gamma": "γ", "theta_d": "Debye temperature (K)", "weight_d": "Debye weight",
                                     "theta_e1": "First Einstein temperature (K)", "weight_e1": "First Einstein weight",
                                     "theta_e2": "Second Einstein temperature (K)", "weight_e2": "Second Einstein weight",
                                     "fix_gamma": "Fix γ at zero", "fix_theta_d": "Fix Debye temperature", "fix_weight_d": "Fix Debye weight",
                                     "fix_theta_e1": "Fix first Einstein temperature", "fix_weight_e1": "Fix first Einstein weight",
                                     "fix_theta_e2": "Fix second Einstein temperature", "fix_weight_e2": "Fix second Einstein weight"},
                (("_run_debye_fit", "Run Debye–Einstein Fit"), ("_clear_debye_fit", "Clear Fit")), ("de_result",)),
        Section("Residual Entropy", {"entropy_min": "Minimum T (K)", "entropy_max": "Maximum T (K)"},
                (("_run_entropy", "Integrate Residual Entropy"),), ("entropy_result",)),
        EXPORT,
    ),
    Transport: (
        Section("Bridge Geometry", {"bridge": "Bridge", "source": "Source column", "sample_width": "Width (cm)",
                                    "thickness": "Thickness (cm)", "length": "Contact length (cm)"},
                (("_save_bridge", "Apply Bridge Geometry"),), ("geometry_status",)),
        Section("Plot", {"vertical_unit": "Vertical unit", "display_mode": "Display Mode", "arrhenius_x": "Arrhenius x axis",
                         "field_unit": "Field unit", "log_y": "Logarithmic vertical axis", "legend": "Show Legend"}),
        Section("Transport Fit", {**FIT_RANGE, "vrh_dimension": "VRH dimensionality", "fit_weighted": "Weight by uncertainty"},
                (("_run_fit", "Run Transport Fit"), ("_reset_fit", "Clear Fit")), ("fit_result",)),
        EXPORT,
    ),
    CustomPlot: (
        Section("Sample", {"sample_weight": "Sample weight (mg)", "formula": "Formula"},
                (("_calculate_formula", "Calculate Formula Values"),), ("molar_mass_label", "moles_label")),
        Section("Plot", {"x_axis": "X Column", "y_axis": "Y Column", "log_y": "Logarithmic vertical axis", "legend": "Show Legend"}),
        Section("Calculated Columns", {"new_name": "New Column Name", "expression": "Expression"},
                (("_create_column", "Create Column"), ("_recalculate_columns", "Recalculate Columns")), ("variables_label",)),
        Section("Expression Fit", {"fit_formula": "Fit Expression", "fit_min": "Minimum X", "fit_max": "Maximum X"},
                (("_run_fit", "Run Expression Fit"), ("_clear_fit", "Clear Fit")), ("fit_result",)),
        EXPORT,
    ),
}


def sections(widget: Any) -> tuple[Section, ...]:
    groups = SECTIONS.get(type(widget), ())
    if not groups:
        return ()
    return (*groups, Section("Stacking", {"stack_mode": "Stacking", "stack_step": "Stack offset"}))


def option(widget: Any, name: str, label: str) -> dict[str, Any] | None:
    control = getattr(widget, name)
    if not control.isEnabled() or (isinstance(control, Choice) and not control.count()):
        return None
    field: dict[str, Any] = {"id": name, "label": label}
    if isinstance(control, Choice):
        field.update(index=control.currentIndex(), choices=[control.itemText(i) for i in range(control.count())])
    elif isinstance(control, Flag):
        field["enabled"] = control.isChecked()
    elif isinstance(control, Scalar):
        field.update(number=control.value(), minimum=control.minimum(), maximum=control.maximum())
    elif isinstance(control, Text):
        field["text"] = control.text()
    return field


def describe(widget: Any) -> list[dict[str, Any]]:
    has_dataset = bool(sections(widget)) and widget.dataset_list.current_dataset() is not None
    view = []
    for section in sections(widget):
        results = []
        for key in section.results:
            results.extend(getattr(widget, key).rows)
        view.append({"id": section.label, "options": [field for key, label in section.fields.items()
                         if (field := option(widget, key, label)) is not None],
                     "buttons": [{"id": key, "name": label} for key, label in section.buttons if has_dataset],
                     "results": [getattr(widget, key).toPlainText() for key in section.results
                                 if getattr(widget, key).rows], "rows": results})
    return view


def set_option(widget: Any, name: str, value: Any) -> None:
    if not any(name in section.fields for section in sections(widget)):
        raise ValueError("This analysis setting is unavailable.")
    set_field(widget, name, value)


def set_field(widget: Any, name: str, value: Any) -> None:
    control = getattr(widget, name)
    if not control.isEnabled():
        raise ValueError("This analysis setting is disabled.")
    if isinstance(control, Choice) and type(value) is int and 0 <= value < control.count():
        control.setCurrentIndex(value)
    elif isinstance(control, Flag) and isinstance(value, bool):
        control.setChecked(value)
    elif (isinstance(control, Scalar) and type(value) in {float, int}
          and control.minimum() <= value <= control.maximum()):
        control.setValue(round(value) if isinstance(control, Integer) else value)
    elif isinstance(control, Text) and isinstance(value, str):
        control.setText(value)
    else:
        raise ValueError("Enter a value within the supported range.")
    widget.changed(name)
