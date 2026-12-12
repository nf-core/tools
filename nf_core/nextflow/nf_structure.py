"""Extract structure (processes, workflows, includes, params) from Nextflow code.

Works on a :class:`~nf_core.nextflow.nf_ast.NextflowSource` and its ast-grep tree. Every
extractor returns ``None`` when the source cannot be parsed structurally (parser not
installed, or the file has parse errors), so callers can keep a text-based fallback.
Grammar node kinds are only used in this module; callers see the dataclasses below.

Usage::

    src = NextflowSource.from_file(main_nf)
    for process in src.processes() or []:
        for output in process.outputs:
            print(output.emit, [element.value for element in output.elements])
"""

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from ast_grep_py import SgNode

    from nf_core.nextflow.nf_ast import NextflowSource

_COMMENT_KINDS = {"line_comment", "block_comment"}
_CALL_KINDS = {"call_expression", "command_expression"}


@dataclass(frozen=True)
class Element:
    """One qualifier call inside an input/output declaration, e.g. ``val(meta)`` or ``path("*.bam")``.

    ``value`` is the first positional argument as written (identifiers bare, strings with
    their quotes), or ``""`` if there is none (e.g. ``stdout``).
    """

    qualifier: str
    value: str
    options: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Declaration:
    """One input or output declaration (one line in ``input:`` / ``output:``).

    ``tuple`` declarations hold their elements; any other declaration holds itself as its
    only element. ``options`` are the declaration's named arguments (``emit``, ``topic``,
    ``optional``, ...), values as written.
    """

    qualifier: str
    elements: tuple[Element, ...]
    options: dict[str, str]
    line: int

    @property
    def emit(self) -> str | None:
        return self.options.get("emit")

    @property
    def topic(self) -> str | None:
        return self.options.get("topic")

    @property
    def optional(self) -> bool:
        return self.options.get("optional") == "true"


@dataclass(frozen=True)
class Process:
    """A ``process`` definition.

    ``directives`` maps each directive name to the raw argument text of every occurrence
    (``label`` can repeat). ``body`` is the keyword of the script section, ``template`` the
    template file if the script section is ``template '...'``, ``script`` the raw text of the
    script section's statements.
    """

    name: str
    line: int
    directives: dict[str, tuple[str, ...]]
    inputs: tuple[Declaration, ...]
    outputs: tuple[Declaration, ...]
    when: str | None
    body: Literal["script", "shell", "exec"] | None
    template: str | None
    script: str | None
    stub: bool


@dataclass(frozen=True)
class Emit:
    """A workflow ``emit:`` entry: ``name = value`` or a bare ``name`` (``value`` is ``None``)."""

    name: str
    value: str | None


@dataclass(frozen=True)
class Workflow:
    """A ``workflow`` definition; ``name`` is ``None`` for the entry workflow."""

    name: str | None
    line: int
    takes: tuple[str, ...]
    emits: tuple[Emit, ...]


@dataclass(frozen=True)
class Include:
    """One included symbol: ``include { name as alias } from 'source'``."""

    name: str
    alias: str | None
    source: str
    line: int


@dataclass(frozen=True)
class Param:
    """A script parameter: ``params.name = default`` or ``params { name: type = default }``."""

    name: str
    default: str | None
    type: str | None
    line: int


def _named(node: "SgNode") -> list["SgNode"]:
    return [child for child in node.children() if child.is_named() and child.kind() not in _COMMENT_KINDS]


def _line(node: "SgNode") -> int:
    return node.range().start.line + 1


def _text(node: "SgNode | None") -> str | None:
    return node.text() if node is not None else None


def _string_content(node: "SgNode") -> str:
    """Text of a string literal without quotes (the raw text for anything else)."""
    if node.kind() == "string":
        return "".join(child.text() for child in _named(node))
    return node.text()


def _call_parts(node: "SgNode") -> tuple[str, list["SgNode"], dict[str, str]]:
    """``(function name, positional arguments, named arguments)`` of a call/command expression."""
    function = node.field("function")
    arguments = node.field("arguments")
    positional: list[SgNode] = []
    options: dict[str, str] = {}
    for argument in _named(arguments) if arguments is not None else []:
        if argument.kind() == "named_argument":
            options[_text(argument.field("name")) or ""] = _text(argument.field("value")) or ""
        else:
            positional.append(argument)
    return _text(function) or "", positional, options


def _value(positional: list["SgNode"]) -> str:
    """Text of the first positional argument, without wrapping parentheses (``path ("x"), emit: y``)."""
    if not positional:
        return ""
    node = positional[0]
    while node.kind() == "parenthesized_expression" and len(inner := _named(node)) == 1:
        node = inner[0]
    return node.text()


def _element(node: "SgNode") -> Element:
    qualifier, positional, options = _call_parts(node)
    return Element(qualifier, _value(positional), options)


def _declarations(section: "SgNode | None") -> tuple[Declaration, ...]:
    declarations = []
    for statement in _named(section) if section is not None else []:
        if statement.kind() in ("process_input", "process_output") and statement.field("type") is None:
            # bare `stdin` / `stdout`
            name = _text(statement.field("name")) or ""
            declarations.append(Declaration(name, (Element(name, ""),), {}, _line(statement)))
            continue
        call = next((child for child in _named(statement) if child.kind() in _CALL_KINDS), None)
        if call is None:
            continue
        qualifier, positional, options = _call_parts(call)
        if qualifier == "tuple":
            elements = tuple(
                _element(arg) if arg.kind() in _CALL_KINDS else Element(arg.text(), "")
                for arg in positional
                if arg.kind() in _CALL_KINDS or arg.kind() == "identifier"
            )
        else:
            elements = (Element(qualifier, _value(positional)),)
        declarations.append(Declaration(qualifier, elements, options, _line(call)))
    return tuple(declarations)


def _implicit_script(node: "SgNode") -> str | None:
    """Script string of a process without a ``script:`` label (the process's last statement)."""
    named = _named(node)
    last = named[-1] if named else None
    if last is not None and last.kind().endswith("_section"):
        statements = _named(last)
        last = statements[-1] if statements else None
    if last is None or last.kind() != "expression_statement":
        return None
    inner = _named(last)
    return last.text() if len(inner) == 1 and inner[0].kind() == "string" else None


def _process(node: "SgNode") -> Process:
    directives: dict[str, list[str]] = {}
    sections: dict[str, SgNode] = {}
    for child in _named(node):
        kind = child.kind()
        if kind == "expression_statement":
            call = next((c for c in _named(child) if c.kind() in _CALL_KINDS), None)
            if call is not None:
                arguments = call.field("arguments")
                directives.setdefault(_text(call.field("function")) or "", []).append(_text(arguments) or "")
        elif kind.endswith("_section"):
            sections.setdefault(kind, child)

    body: Literal["script", "shell", "exec"] | None = None
    template = script = None
    script_section = sections.get("script_section")
    if script_section is not None:
        keyword = script_section.children()[0].kind()
        if keyword in ("script", "shell", "exec"):
            body = keyword  # type: ignore[assignment]
        statements = _named(script_section)
        script = "\n".join(statement.text() for statement in statements)
        for statement in statements:
            call = next((c for c in _named(statement) if c.kind() in _CALL_KINDS), None)
            if call is not None:
                function, positional, _ = _call_parts(call)
                if function == "template" and positional:
                    template = _string_content(positional[0])
    elif (implicit := _implicit_script(node)) is not None:
        body, script = "script", implicit

    when_section = sections.get("when_section")
    return Process(
        name=_text(node.field("name")) or "",
        line=_line(node),
        directives={name: tuple(values) for name, values in directives.items()},
        inputs=_declarations(sections.get("input_section")),
        outputs=_declarations(sections.get("output_section")),
        when=_text(when_section.field("condition")) if when_section is not None else None,
        body=body,
        template=template,
        script=script,
        stub="stub_section" in sections,
    )


def _workflow(node: "SgNode") -> Workflow:
    takes: list[str] = []
    emits: list[Emit] = []
    for section in _named(node):
        if section.kind() == "take_section":
            takes.extend(_text(take.field("name")) or "" for take in _named(section) if take.kind() == "workflow_take")
        elif section.kind() == "emit_section":
            emits.extend(
                Emit(_text(emit.field("name")) or "", _text(emit.field("value")))
                for emit in _named(section)
                if emit.kind() == "workflow_emit"
            )
    return Workflow(_text(node.field("name")), _line(node), tuple(takes), tuple(emits))


def _top_level(source: "NextflowSource", kind: str) -> list["SgNode"] | None:
    if not source.structural:
        return None
    assert source.root is not None
    return [node for node in _named(source.root) if node.kind() == kind]


def processes(source: "NextflowSource") -> list[Process] | None:
    """All ``process`` definitions, or ``None`` if the source cannot be parsed structurally."""
    nodes = _top_level(source, "process_definition")
    return None if nodes is None else [_process(node) for node in nodes]


def workflows(source: "NextflowSource") -> list[Workflow] | None:
    """All ``workflow`` definitions (named and entry), or ``None`` if not parseable."""
    nodes = _top_level(source, "workflow_definition")
    return None if nodes is None else [_workflow(node) for node in nodes]


def includes(source: "NextflowSource") -> list[Include] | None:
    """One :class:`Include` per included symbol, or ``None`` if not parseable."""
    nodes = _top_level(source, "include_declaration")
    if nodes is None:
        return None
    found = []
    for declaration in nodes:
        source_node = declaration.field("source")
        link = _string_content(source_node) if source_node is not None else ""
        for item in _named(declaration):
            if item.kind() == "include_item":
                found.append(Include(_text(item.field("name")) or "", _text(item.field("alias")), link, _line(item)))
    return found


def params(source: "NextflowSource") -> list[Param] | None:
    """Script parameters from ``params.x = ...`` and ``params { ... }`` blocks, or ``None`` if not parseable."""
    if not source.structural:
        return None
    assert source.root is not None
    found = []
    for node in _named(source.root):
        if node.kind() == "param_assignment":
            value = node.field("value")
            value_start = value.range().start.index if value is not None else node.range().end.index
            name = ".".join(
                c.text() for c in _named(node) if c.kind() == "identifier" and c.range().end.index <= value_start
            )
            found.append(Param(name, _text(value), None, _line(node)))
        elif node.kind() == "params_definition":
            for declaration in _named(node):
                if declaration.kind() == "param_declaration":
                    found.append(
                        Param(
                            _text(declaration.field("name")) or "",
                            _text(declaration.field("default")),
                            _text(declaration.field("type")),
                            _line(declaration),
                        )
                    )
    return found
