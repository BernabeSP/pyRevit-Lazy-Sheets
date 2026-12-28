# -*- coding: utf-8 -*-
"""Revit helpers: ids, names and warnings.

Copy of what the button uses from lib/Utils, to avoid that dependency."""
from Autodesk.Revit.DB import (BuiltInParameter, Element, ElementId,
                               FailureProcessingResult, FailureSeverity,
                               IFailuresPreprocessor)
from System import Int64


# --- ids ---------------------------------------------------------------------
def eid_int(element_id):
    """Integer value of an ElementId (or of an element). -1 if None."""
    if element_id is None:
        return -1
    element_id = getattr(element_id, "Id", element_id)
    try:
        return int(element_id.Value)          # Revit 2024+
    except AttributeError:
        return int(element_id.IntegerValue)   # Revit <= 2023


def to_element_id(value):
    """int -> ElementId (uses Int64 when the API supports it)."""
    value = int(value)
    try:
        return ElementId(Int64(value))
    except Exception:
        return ElementId(value)


# --- names (element.Name fails on some types in IronPython) ------------------
def get_element_name(element, default=u""):
    """Safe name of any element or type."""
    if element is None:
        return default
    try:
        return Element.Name.GetValue(element) or default
    except Exception:
        pass
    try:
        return element.Name or default
    except Exception:
        return default


def get_type_name(element_type, default=u""):
    """Name of an ElementType (SYMBOL_NAME_PARAM, then .Name)."""
    if element_type is None:
        return default
    try:
        param = element_type.get_Parameter(BuiltInParameter.SYMBOL_NAME_PARAM)
        if param is not None and param.HasValue:
            value = param.AsString()
            if value:
                return value
    except Exception:
        pass
    return get_element_name(element_type, default)


def get_family_name(symbol, default=u""):
    """Family name of a FamilySymbol / ElementType."""
    try:
        return symbol.Family.Name
    except Exception:
        pass
    try:
        return symbol.FamilyName or default
    except Exception:
        return default


def get_family_type_label(symbol, separator=u" : "):
    """'Family : Type' for lists and combo boxes."""
    return u"{}{}{}".format(get_family_name(symbol), separator,
                            get_type_name(symbol))


# --- warnings ----------------------------------------------------------------
class WarningSwallower(IFailuresPreprocessor):
    """Deletes the warnings; Revit handles the real errors."""

    def PreprocessFailures(self, accessor):
        for failure in accessor.GetFailureMessages():
            if failure.GetSeverity() == FailureSeverity.Warning:
                accessor.DeleteWarning(failure)
        return FailureProcessingResult.Continue


def silence_warnings(transaction):
    """Assigns WarningSwallower to a Transaction that has started."""
    options = transaction.GetFailureHandlingOptions()
    options.SetFailuresPreprocessor(WarningSwallower())
    transaction.SetFailureHandlingOptions(options)
    return transaction
