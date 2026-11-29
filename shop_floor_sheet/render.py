# SPDX-License-Identifier: LGPL-2.1-or-later
"""A small template language for the sheet, in the common Mustache form:

    {{name}}            the value, HTML-escaped
    {{{name}}}          the value as it is (for HTML the sheet builds, a picture say)
    {{#name}}...{{/name}}  a list: the block once per item, the item's names first;
                        a group of names: the block with them; any other value: the block
                        once if it is set (not empty, not 0, not false)
    {{^name}}...{{/name}}  the block only if name is not set or is an empty list
    {{! a comment }}
    {{a.b}}             b inside a;  {{.}} the item itself

A name is looked up in the innermost block first, then outwards.
"""

import html
import re

_TAG = re.compile(r"\{\{(\{|&|#|\^|/|!)?\s*([^}]*?)\s*\}?\}\}")


class TemplateError(ValueError):
    pass


def _parse(text):
    """The template as a tree: strings, ("var", name, raw), ("section", name, inverted, children)."""
    root, stack, pos = [], [], 0
    current = root
    for m in _TAG.finditer(text):
        if m.start() > pos:
            current.append(text[pos : m.start()])
        pos = m.end()
        kind, name = m.group(1), m.group(2)
        if kind == "!":
            continue
        if kind in ("#", "^"):
            node = ("section", name, kind == "^", [])
            current.append(node)
            stack.append((name, current))
            current = node[3]
        elif kind == "/":
            if not stack or stack[-1][0] != name:
                line = text.count("\n", 0, m.start()) + 1
                raise TemplateError("line %d: {{/%s}} closes nothing that is open" % (line, name))
            current = stack.pop()[1]
        else:
            current.append(("var", name, kind in ("{", "&")))
    if pos < len(text):
        current.append(text[pos:])
    if stack:
        raise TemplateError("{{#%s}} is never closed with {{/%s}}" % (stack[-1][0], stack[-1][0]))
    return root


_MISSING = object()


def _lookup(stack, name):
    if name == ".":
        return stack[-1]
    first, *rest = name.split(".")
    for ctx in reversed(stack):
        if isinstance(ctx, dict) and first in ctx:
            value = ctx[first]
            break
    else:
        return _MISSING
    for part in rest:
        if isinstance(value, dict) and part in value:
            value = value[part]
        else:
            return _MISSING
    return value


def _text(value):
    if value is _MISSING or value is None or value is False:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _render(nodes, stack, out):
    for node in nodes:
        if isinstance(node, str):
            out.append(node)
        elif node[0] == "var":
            value = _text(_lookup(stack, node[1]))
            out.append(value if node[2] else html.escape(value))
        else:
            _, name, inverted, children = node
            value = _lookup(stack, name)
            empty = value is _MISSING or not value
            if inverted:
                if empty:
                    _render(children, stack, out)
            elif empty:
                continue
            elif isinstance(value, (list, tuple)):
                for item in value:
                    _render(children, stack + [item], out)
            elif isinstance(value, dict):
                _render(children, stack + [value], out)
            else:
                _render(children, stack, out)


def render(template, data):
    """template (text) filled in from data (dicts, lists and strings)."""
    out = []
    _render(_parse(template), [data], out)
    return "".join(out)


def check(template):
    """Raises TemplateError if template's blocks do not pair up."""
    _parse(template)
