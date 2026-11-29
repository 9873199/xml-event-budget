# defusedxml
#
# Copyright (c) 2013-2020 by Christian Heimes <christian@python.org>
# Licensed to PSF under a Contributor Agreement.
# See https://www.python.org/psf/license for licensing details.
"""Defused xml.etree.ElementTree facade
"""
from __future__ import print_function, absolute_import

import sys
import warnings
from collections.abc import Mapping
from xml.etree.ElementTree import ParseError
from xml.etree.ElementTree import TreeBuilder as _TreeBuilder
from xml.etree.ElementTree import parse as _parse
from xml.etree.ElementTree import tostring

import importlib


from .common import (
    BudgetExceeded,
    DTDForbidden,
    EntitiesForbidden,
    ExternalReferenceForbidden,
    ParseBudget,
    ParseBudgetExceeded,
    XMLParseBudget,
    XMLParseBudgetExceeded,
)

__origin__ = "xml.etree.ElementTree"


def _get_py3_cls():
    """Python 3.3 hides the pure Python code but defusedxml requires it.

    The code is based on test.support.import_fresh_module().
    """
    pymodname = "xml.etree.ElementTree"
    cmodname = "_elementtree"

    pymod = sys.modules.pop(pymodname, None)
    cmod = sys.modules.pop(cmodname, None)

    sys.modules[cmodname] = None
    try:
        pure_pymod = importlib.import_module(pymodname)
    finally:
        # restore module
        sys.modules[pymodname] = pymod
        if cmod is not None:
            sys.modules[cmodname] = cmod
        else:
            sys.modules.pop(cmodname, None)
        # restore attribute on original package
        etree_pkg = sys.modules["xml.etree"]
        if pymod is not None:
            etree_pkg.ElementTree = pymod
        elif hasattr(etree_pkg, "ElementTree"):
            del etree_pkg.ElementTree

    _XMLParser = pure_pymod.XMLParser
    _iterparse = pure_pymod.iterparse
    # patch pure module to use ParseError from C extension
    pure_pymod.ParseError = ParseError

    return _XMLParser, _iterparse


_XMLParser, _iterparse = _get_py3_cls()

_sentinel = object()


def _make_parse_budget(budget, limits):
    if budget is None:
        if not limits:
            return None
        return ParseBudget(**limits)

    if isinstance(budget, ParseBudget):
        if not limits:
            return budget
        values = budget.as_dict()
        for key, value in limits.items():
            try:
                name = ParseBudget._ALIASES[key]
            except KeyError:
                raise TypeError("unknown parse budget limit: {!r}".format(key))
            current = values[name]
            if current is not None and value is not None and current != value:
                raise TypeError(
                    "conflicting values for parse budget limit {!r}".format(name)
                )
            if value is not None:
                values[name] = value
        return ParseBudget(**values)

    if isinstance(budget, Mapping):
        values = dict(budget)
        values.update(limits)
        return ParseBudget(**values)

    as_dict = getattr(budget, "as_dict", None)
    if as_dict is not None:
        values = dict(as_dict())
        values.update(limits)
        return ParseBudget(**values)

    values = {}
    for name in (
        "max_depth",
        "max_elements",
        "max_attribute_chars",
        "max_text_chars",
    ):
        if hasattr(budget, name):
            values[name] = getattr(budget, name)
    if values:
        values.update(limits)
        return ParseBudget(**values)

    raise TypeError("parse budget must be a ParseBudget, mapping, or None")


class _ParseBudgetState(object):
    """Mutable counters for one parser and one document."""

    __slots__ = (
        "max_depth",
        "max_elements",
        "max_attribute_chars",
        "max_text_chars",
        "depth",
        "elements",
        "attribute_chars",
        "text_chars",
        "failed",
        "failure",
    )

    def __init__(self, budget):
        self.max_depth = budget.max_depth
        self.max_elements = budget.max_elements
        self.max_attribute_chars = budget.max_attribute_chars
        self.max_text_chars = budget.max_text_chars
        self.depth = 0
        self.elements = 0
        self.attribute_chars = 0
        self.text_chars = 0
        self.failed = False
        self.failure = None

    def reject(self, budget_item, limit, observed):
        self.failed = True
        self.failure = (budget_item, limit, observed)
        raise ParseBudgetExceeded(budget_item, limit, observed)

    def check_start(self, attribute_chars):
        self.depth += 1
        self.elements += 1
        self.attribute_chars += attribute_chars

        if self.max_depth is not None and self.depth > self.max_depth:
            self.reject("depth", self.max_depth, self.depth)
        if self.max_elements is not None and self.elements > self.max_elements:
            self.reject("elements", self.max_elements, self.elements)
        if (
            self.max_attribute_chars is not None
            and self.attribute_chars > self.max_attribute_chars
        ):
            self.reject(
                "attribute_chars",
                self.max_attribute_chars,
                self.attribute_chars,
            )

    def check_end(self):
        if self.depth:
            self.depth -= 1

    def check_text(self, data):
        length = len(data)
        if self.max_text_chars is None:
            self.text_chars += length
            return

        observed = self.text_chars + length
        if observed > self.max_text_chars:
            # Report the first character beyond the limit. This keeps the
            # exception independent of how Expat split the input.
            observed = self.max_text_chars + 1
            self.text_chars = observed
            self.reject("text_chars", self.max_text_chars, observed)
        self.text_chars = observed


class DefusedXMLParser(_XMLParser):
    def __init__(
        self,
        html=_sentinel,
        target=None,
        encoding=None,
        forbid_dtd=False,
        forbid_entities=True,
        forbid_external=True,
        budget=None,
        **budget_limits
    ):
        super().__init__(target=target, encoding=encoding)
        if html is not _sentinel:
            # the 'html' argument has been deprecated and ignored in all
            # supported versions of Python. Python 3.8 finally removed it.
            if html:
                raise TypeError("'html=True' is no longer supported.")
            else:
                warnings.warn(
                    "'html' keyword argument is no longer supported. Pass "
                    "in arguments as keyword arguments.",
                    category=DeprecationWarning,
                )

        self.forbid_dtd = forbid_dtd
        self.forbid_entities = forbid_entities
        self.forbid_external = forbid_external
        self._parse_budget = None
        self._parse_budget_state = None
        self._parse_budget_failure = None
        self._parse_started = False
        parser = self.parser
        if self.forbid_dtd:
            parser.StartDoctypeDeclHandler = self.defused_start_doctype_decl
        if self.forbid_entities:
            parser.EntityDeclHandler = self.defused_entity_decl
            parser.UnparsedEntityDeclHandler = self.defused_unparsed_entity_decl
        if self.forbid_external:
            parser.ExternalEntityRefHandler = self.defused_external_entity_ref_handler
        if budget is not None or budget_limits:
            self.set_parse_budget(budget, **budget_limits)

    @property
    def budget(self):
        return self._parse_budget

    @property
    def parse_budget(self):
        return self._parse_budget

    @property
    def budget_state(self):
        return self._parse_budget_state

    @property
    def budget_exhausted(self):
        return self._get_budget_failure() is not None

    @property
    def failed(self):
        return self._get_budget_failure() is not None

    @property
    def budget_failure(self):
        return self._get_budget_failure()

    def _get_budget_failure(self):
        if self._parse_budget_failure is not None:
            return self._parse_budget_failure
        state = self._parse_budget_state
        if state is not None and state.failed:
            return state.failure
        return None

    def set_parse_budget(self, budget=None, **budget_limits):
        """Set this parser's budget before parsing starts.

        The returned budget belongs to this parser only. A new parser gets
        new counters even when it is given the same ParseBudget instance.
        """
        if self._parse_started:
            raise ValueError("parse budget cannot be changed after parsing starts")
        if self._get_budget_failure() is not None:
            raise ValueError("parser is no longer usable after a parse budget failure")

        normalized = _make_parse_budget(budget, budget_limits)
        self._parse_budget = normalized
        self._parse_budget_state = (
            _ParseBudgetState(normalized) if normalized is not None else None
        )

        parser = self.parser
        target = self.target
        if hasattr(target, "data"):
            if self._parse_budget_state is None:
                parser.CharacterDataHandler = target.data
            else:
                parser.CharacterDataHandler = self._data
        return normalized

    set_budget = set_parse_budget
    configure_budget = set_parse_budget

    def _ensure_usable(self):
        failure = self._get_budget_failure()
        if failure is not None:
            raise ParseBudgetExceeded(*failure)

    def defused_start_doctype_decl(self, name, sysid, pubid, has_internal_subset):
        raise DTDForbidden(name, sysid, pubid)

    def defused_entity_decl(
        self, name, is_parameter_entity, value, base, sysid, pubid, notation_name
    ):
        raise EntitiesForbidden(name, value, base, sysid, pubid, notation_name)

    def defused_unparsed_entity_decl(self, name, base, sysid, pubid, notation_name):
        # expat 1.2
        raise EntitiesForbidden(name, None, base, sysid, pubid, notation_name)  # pragma: no cover

    def defused_external_entity_ref_handler(self, context, base, sysid, pubid):
        raise ExternalReferenceForbidden(context, base, sysid, pubid)

    def _start(self, tag, attr_list):
        state = self._parse_budget_state
        if state is not None:
            attribute_chars = 0
            if attr_list:
                for i in range(0, len(attr_list), 2):
                    attribute_chars += len(attr_list[i]) + len(attr_list[i + 1])
            state.check_start(attribute_chars)
        return super()._start(tag, attr_list)

    def _end(self, tag):
        state = self._parse_budget_state
        if state is not None:
            state.check_end()
        return super()._end(tag)

    def _data(self, data):
        state = self._parse_budget_state
        if state is not None:
            state.check_text(data)
        return self.target.data(data)

    def _default(self, text):
        prefix = text[:1]
        if prefix == "&":
            try:
                if not hasattr(self.target, "data"):
                    return
                if self._parse_budget_state is not None:
                    data_handler = self._data
                else:
                    data_handler = self.target.data
            except AttributeError:
                return
            try:
                data_handler(self.entity[text[1:-1]])
            except KeyError:
                from xml.parsers import expat

                err = expat.error(
                    "undefined entity %s: line %d, column %d"
                    % (
                        text,
                        self.parser.ErrorLineNumber,
                        self.parser.ErrorColumnNumber,
                    )
                )
                err.code = 11  # XML_ERROR_UNDEFINED_ENTITY
                err.lineno = self.parser.ErrorLineNumber
                err.offset = self.parser.ErrorColumnNumber
                raise err
        else:
            return super()._default(text)

    def feed(self, data):
        """Feed encoded data to parser."""
        self._ensure_usable()
        self._parse_started = True
        return super().feed(data)

    def close(self):
        """Finish feeding data to parser and return element structure."""
        self._ensure_usable()
        self._parse_started = True
        return super().close()

    def flush(self):
        self._ensure_usable()
        self._parse_started = True
        return super().flush()


# aliases
# XMLParse is a typo, keep it for backwards compatibility
XMLTreeBuilder = XMLParse = XMLParser = DefusedXMLParser


def _build_parser(
    target,
    parser,
    forbid_dtd,
    forbid_entities,
    forbid_external,
    budget,
    budget_limits,
):
    if parser is None:
        return DefusedXMLParser(
            target=target,
            forbid_dtd=forbid_dtd,
            forbid_entities=forbid_entities,
            forbid_external=forbid_external,
            budget=budget,
            **budget_limits
        )

    normalized = _make_parse_budget(budget, budget_limits)
    if normalized is not None:
        if not isinstance(parser, DefusedXMLParser):
            raise TypeError("budget can only be applied to DefusedXMLParser")
        parser.set_parse_budget(normalized)
    return parser


def parse(
    source,
    parser=None,
    forbid_dtd=False,
    forbid_entities=True,
    forbid_external=True,
    budget=None,
    **budget_limits
):
    parser = _build_parser(
        _TreeBuilder(),
        parser,
        forbid_dtd,
        forbid_entities,
        forbid_external,
        budget,
        budget_limits,
    )
    return _parse(source, parser)


def iterparse(
    source,
    events=None,
    parser=None,
    forbid_dtd=False,
    forbid_entities=True,
    forbid_external=True,
    budget=None,
    **budget_limits
):
    parser = _build_parser(
        _TreeBuilder(),
        parser,
        forbid_dtd,
        forbid_entities,
        forbid_external,
        budget,
        budget_limits,
    )
    return _iterparse(source, events, parser)


def fromstring(
    text,
    forbid_dtd=False,
    forbid_entities=True,
    forbid_external=True,
    budget=None,
    parser=None,
    **budget_limits
):
    parser = _build_parser(
        _TreeBuilder(),
        parser,
        forbid_dtd=forbid_dtd,
        forbid_entities=forbid_entities,
        forbid_external=forbid_external,
        budget=budget,
        budget_limits=budget_limits,
    )
    parser.feed(text)
    return parser.close()


XML = fromstring


def fromstringlist(
    sequence,
    forbid_dtd=False,
    forbid_entities=True,
    forbid_external=True,
    budget=None,
    parser=None,
    **budget_limits
):
    parser = _build_parser(
        _TreeBuilder(),
        parser,
        forbid_dtd=forbid_dtd,
        forbid_entities=forbid_entities,
        forbid_external=forbid_external,
        budget=budget,
        budget_limits=budget_limits,
    )
    for text in sequence:
        parser.feed(text)
    return parser.close()


__all__ = [
    "ParseError",
    "XML",
    "XMLParse",
    "XMLParser",
    "XMLTreeBuilder",
    "ParseBudget",
    "ParseBudgetExceeded",
    "BudgetExceeded",
    "XMLParseBudget",
    "XMLParseBudgetExceeded",
    "fromstring",
    "fromstringlist",
    "iterparse",
    "parse",
    "tostring",
]
