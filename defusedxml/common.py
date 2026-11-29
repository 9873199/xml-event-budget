# defusedxml
#
# Copyright (c) 2013-2020 by Christian Heimes <christian@python.org>
# Licensed to PSF under a Contributor Agreement.
# See https://www.python.org/psf/license for licensing details.
"""Common constants, exceptions and helper functions
"""
from collections.abc import Mapping

import sys
import xml.parsers.expat

PY3 = True

# Fail early when pyexpat is not installed correctly
if not hasattr(xml.parsers.expat, "ParserCreate"):
    raise ImportError("pyexpat")  # pragma: no cover


class DefusedXmlException(ValueError):
    """Base exception"""

    def __repr__(self):
        return str(self)


class DTDForbidden(DefusedXmlException):
    """Document type definition is forbidden"""

    def __init__(self, name, sysid, pubid):
        super().__init__()
        self.name = name
        self.sysid = sysid
        self.pubid = pubid

    def __str__(self):
        tpl = "DTDForbidden(name='{}', system_id={!r}, public_id={!r})"
        return tpl.format(self.name, self.sysid, self.pubid)


class EntitiesForbidden(DefusedXmlException):
    """Entity definition is forbidden"""

    def __init__(self, name, value, base, sysid, pubid, notation_name):
        super().__init__()
        self.name = name
        self.value = value
        self.base = base
        self.sysid = sysid
        self.pubid = pubid
        self.notation_name = notation_name

    def __str__(self):
        tpl = "EntitiesForbidden(name='{}', system_id={!r}, public_id={!r})"
        return tpl.format(self.name, self.sysid, self.pubid)


class ExternalReferenceForbidden(DefusedXmlException):
    """Resolving an external reference is forbidden"""

    def __init__(self, context, base, sysid, pubid):
        super().__init__()
        self.context = context
        self.base = base
        self.sysid = sysid
        self.pubid = pubid

    def __str__(self):
        tpl = "ExternalReferenceForbidden(system_id='{}', public_id={})"
        return tpl.format(self.sysid, self.pubid)


class ParseBudget(object):
    """Immutable limits for a defensive XML parse.

    A budget only describes limits. Each parser gets a separate mutable
    counter state, so one budget instance can safely be reused for multiple
    independent documents.

    ``max_attribute_chars`` counts decoded attribute names and values.
    ``max_text_chars`` counts decoded Unicode character data.
    """

    __slots__ = (
        "max_depth",
        "max_elements",
        "max_attribute_chars",
        "max_text_chars",
    )

    _ALIASES = {
        "depth": "max_depth",
        "max_depth": "max_depth",
        "max_nesting_depth": "max_depth",
        "elements": "max_elements",
        "max_elements": "max_elements",
        "max_element_count": "max_elements",
        "attributes": "max_attribute_chars",
        "attribute_chars": "max_attribute_chars",
        "attribute_characters": "max_attribute_chars",
        "max_attr_chars": "max_attribute_chars",
        "attributes_chars": "max_attribute_chars",
        "max_attributes": "max_attribute_chars",
        "max_attribute_chars": "max_attribute_chars",
        "max_attributes_chars": "max_attribute_chars",
        "max_attribute_characters": "max_attribute_chars",
        "text": "max_text_chars",
        "text_chars": "max_text_chars",
        "text_characters": "max_text_chars",
        "chars": "max_text_chars",
        "max_text": "max_text_chars",
        "max_text_chars": "max_text_chars",
        "max_text_characters": "max_text_chars",
    }

    def __init__(
        self,
        max_depth=None,
        max_elements=None,
        max_attribute_chars=None,
        max_text_chars=None,
        **limits
    ):
        values = {
            "max_depth": max_depth,
            "max_elements": max_elements,
            "max_attribute_chars": max_attribute_chars,
            "max_text_chars": max_text_chars,
        }
        for key, value in limits.items():
            try:
                name = self._ALIASES[key]
            except KeyError:
                raise TypeError("unknown parse budget limit: {!r}".format(key))
            current = values[name]
            if current is not None and value is not None and current != value:
                raise TypeError("conflicting values for parse budget limit {!r}".format(name))
            if value is not None:
                values[name] = value

        for name, value in values.items():
            if value is None:
                continue
            if isinstance(value, bool) or not isinstance(value, int):
                raise TypeError("parse budget limit {!r} must be an integer or None".format(name))
            if value < 0:
                raise ValueError("parse budget limit {!r} must not be negative".format(name))

        object.__setattr__(self, "max_depth", values["max_depth"])
        object.__setattr__(self, "max_elements", values["max_elements"])
        object.__setattr__(self, "max_attribute_chars", values["max_attribute_chars"])
        object.__setattr__(self, "max_text_chars", values["max_text_chars"])

    def __setattr__(self, name, value):
        raise AttributeError("{} is immutable".format(type(self).__name__))

    def __repr__(self):
        values = self.as_dict()
        parts = []
        for name, value in values.items():
            if value is not None:
                parts.append("{}={!r}".format(name, value))
        return "{}({})".format(type(self).__name__, ", ".join(parts))

    def as_dict(self):
        return {
            "max_depth": self.max_depth,
            "max_elements": self.max_elements,
            "max_attribute_chars": self.max_attribute_chars,
            "max_text_chars": self.max_text_chars,
        }

    @property
    def limits(self):
        return self.as_dict()

    @classmethod
    def from_mapping(cls, mapping):
        if not isinstance(mapping, Mapping):
            raise TypeError("parse budget must be a mapping or ParseBudget instance")
        return cls(**dict(mapping))

    @property
    def max_attributes(self):
        return self.max_attribute_chars

    @property
    def max_text(self):
        return self.max_text_chars

    @property
    def depth(self):
        return self.max_depth

    @property
    def elements(self):
        return self.max_elements

    @property
    def attributes(self):
        return self.max_attribute_chars

    @property
    def attribute_chars(self):
        return self.max_attribute_chars

    @property
    def text(self):
        return self.max_text_chars

    @property
    def text_chars(self):
        return self.max_text_chars


# Common alternative spellings, kept as aliases for discoverability.
XMLParseBudget = ParseBudget


class ParseBudgetExceeded(DefusedXmlException):
    """An XML parse exceeded one of its configured resource limits.

    The exception only carries metadata about the limit. It intentionally
    does not retain document text or any other attacker-controlled content.
    """

    def __init__(self, budget_item, limit, observed):
        super().__init__()
        self.budget_item = budget_item
        self.limit = limit
        self.observed = observed

        # Aliases for callers that prefer different terminology.
        self.budget = budget_item
        self.item = budget_item
        self.field = budget_item
        self.resource = budget_item
        self.kind = budget_item
        self.budget_name = budget_item
        self.maximum = limit
        self.max_value = limit
        self.actual = observed
        self.observed_value = observed
        self.value = observed

    def __str__(self):
        tpl = "ParseBudgetExceeded(budget_item={!r}, limit={!r}, observed={!r})"
        return tpl.format(self.budget_item, self.limit, self.observed)


BudgetExceeded = ParseBudgetExceeded
XMLParseBudgetExceeded = ParseBudgetExceeded


class NotSupportedError(DefusedXmlException):
    """The operation is not supported"""


def _apply_defusing(defused_mod):
    assert defused_mod is sys.modules[defused_mod.__name__]
    stdlib_name = defused_mod.__origin__
    __import__(stdlib_name, {}, {}, ["*"])
    stdlib_mod = sys.modules[stdlib_name]
    stdlib_names = set(dir(stdlib_mod))
    for name, obj in vars(defused_mod).items():
        if name.startswith("_") or name not in stdlib_names:
            continue
        setattr(stdlib_mod, name, obj)
    return stdlib_mod
