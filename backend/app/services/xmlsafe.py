"""Hardened XML parsing: no DTDs, no external entities, no network, no entity expansion."""
from __future__ import annotations

from lxml import etree


class XMLError(ValueError):
    pass


class _NoResolve(etree.Resolver):
    def resolve(self, url, pubid, context):  # noqa: D401
        raise XMLError("External references (xs:import/xs:include/DTD) are not allowed.")


def _parser() -> etree.XMLParser:
    p = etree.XMLParser(
        resolve_entities=False,
        no_network=True,
        load_dtd=False,
        dtd_validation=False,
        huge_tree=False,
        remove_comments=False,
    )
    p.resolvers.add(_NoResolve())
    return p


def parse(text: str) -> etree._ElementTree:
    if "<!DOCTYPE" in text or "<!ENTITY" in text:
        raise XMLError("DOCTYPE and ENTITY declarations are not allowed.")
    try:
        root = etree.fromstring(text.encode("utf-8"), parser=_parser())
    except etree.XMLSyntaxError as e:
        raise XMLError(f"Line {e.lineno}: {e.msg}") from None
    return etree.ElementTree(root)


def validate_xsd(xml: str, xsd: str) -> list[dict]:
    schema_doc = parse(xsd)
    try:
        schema = etree.XMLSchema(schema_doc)
    except (etree.XMLSchemaParseError, XMLError) as e:
        raise XMLError(f"Invalid XSD: {e}") from None
    doc = parse(xml)
    if schema.validate(doc):
        return []
    return [{"line": e.line, "column": e.column, "message": e.message} for e in list(schema.error_log)[:200]]
