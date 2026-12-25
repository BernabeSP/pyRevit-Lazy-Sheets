# -*- coding: utf-8 -*-
"""Utilidades de Revit: ids, nombres y advertencias.

Copia de lo que el boton usa de lib/Utils, para no depender de esa carpeta."""
from Autodesk.Revit.DB import (BuiltInParameter, Element, ElementId,
                               FailureProcessingResult, FailureSeverity,
                               IFailuresPreprocessor)
from System import Int64


# --- ids ---------------------------------------------------------------------
def eid_int(element_id):
    """Valor entero de un ElementId (o de un elemento). -1 si es None."""
    if element_id is None:
        return -1
    element_id = getattr(element_id, "Id", element_id)
    try:
        return int(element_id.Value)          # Revit 2024+
    except AttributeError:
        return int(element_id.IntegerValue)   # Revit <= 2023


def to_element_id(value):
    """int -> ElementId (usa Int64 cuando la API lo admite)."""
    value = int(value)
    try:
        return ElementId(Int64(value))
    except Exception:
        return ElementId(value)


# --- nombres (element.Name falla en algunos tipos con IronPython) ------------
def get_element_name(element, default=u""):
    """Nombre seguro de cualquier elemento o tipo."""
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
    """Nombre de un ElementType (SYMBOL_NAME_PARAM, luego .Name)."""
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
    """Nombre de familia de un FamilySymbol / ElementType."""
    try:
        return symbol.Family.Name
    except Exception:
        pass
    try:
        return symbol.FamilyName or default
    except Exception:
        return default


def get_family_type_label(symbol, separator=u" : "):
    """'Familia : Tipo' para listas y combos."""
    return u"{}{}{}".format(get_family_name(symbol), separator,
                            get_type_name(symbol))


# --- advertencias ------------------------------------------------------------
class WarningSwallower(IFailuresPreprocessor):
    """Borra las advertencias; los errores reales los gestiona Revit."""

    def PreprocessFailures(self, accessor):
        for failure in accessor.GetFailureMessages():
            if failure.GetSeverity() == FailureSeverity.Warning:
                accessor.DeleteWarning(failure)
        return FailureProcessingResult.Continue


def silence_warnings(transaction):
    """Asigna WarningSwallower a una Transaction ya iniciada."""
    options = transaction.GetFailureHandlingOptions()
    options.SetFailuresPreprocessor(WarningSwallower())
    transaction.SetFailureHandlingOptions(options)
    return transaction
