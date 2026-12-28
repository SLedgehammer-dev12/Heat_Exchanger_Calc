"""Heat Exchanger Calc public package exports (lazy to avoid early imports before pytest-cov)."""

from importlib import import_module

_LAZY_EXPORTS = {
    "APP_NAME": (".version", "APP_NAME"),
    "VERSION": (".version", "VERSION"),
    "CalcResult": (".model_types", "CalcResult"),
    "ENERGY_BALANCE_WARNING_FRACTION": (".config", "ENERGY_BALANCE_WARNING_FRACTION"),
    "FinTubeHeatExchanger": (".heat_exchanger", "FinTubeHeatExchanger"),
    "Fluid": (".heat_exchanger", "Fluid"),
    "GeometryInput": (".model_types", "GeometryInput"),
    "SUPPORTED_FLOW_TYPES": (".config", "SUPPORTED_FLOW_TYPES"),
    "TUBE_MATERIALS": (".config", "TUBE_MATERIALS"),
    "fluid_report_data": (".engineering_utils", "fluid_report_data"),
    "from_celsius": (".engineering_utils", "from_celsius"),
    "from_celsius_pint": (".units", "from_celsius"),
    "get_fluid_data": (".fluids_db", "get_fluid_data"),
    "get_fluid_list_flat": (".fluids_db", "get_fluid_list_flat"),
    "get_mixture_fluid_data": (".fluids_db", "get_mixture_fluid_data"),
    "materialize_fluid_data": (".fluids_db", "materialize_fluid_data"),
    "result_warnings": (".engineering_utils", "result_warnings"),
    "to_celsius": (".engineering_utils", "to_celsius"),
    "to_celsius_pint": (".units", "to_celsius"),
    "to_kg_s": (".engineering_utils", "to_kg_s"),
    "to_kg_s_pint": (".units", "to_kg_s"),
}

__all__ = list(_LAZY_EXPORTS)


def __getattr__(name: str):
    if name not in _LAZY_EXPORTS:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    mod_name, attr_name = _LAZY_EXPORTS[name]
    value = getattr(import_module(mod_name, __name__), attr_name)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
