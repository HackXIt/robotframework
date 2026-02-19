#  Copyright 2008-2015 Nokia Networks
#  Copyright 2016-     Robot Framework Foundation
#
#  Licensed under the Apache License, Version 2.0 (the "License");
#  you may not use this file except in compliance with the License.
#  You may obtain a copy of the License at
#
#      http://www.apache.org/licenses/LICENSE-2.0
#
#  Unless required by applicable law or agreed to in writing, software
#  distributed under the License is distributed on an "AS IS" BASIS,
#  WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
#  See the License for the specific language governing permissions and
#  limitations under the License.

from abc import ABC
from collections.abc import Iterator

from robot.utils import normalize_whitespace
from robot.variables import is_assign

from .context import (
    FileContext, KeywordContext, LexingContext, SuiteFileContext, TestCaseContext
)
from .statementlexers import (
    BreakLexer, CommentLexer, CommentSectionHeaderLexer, ContinueLexer, ElseHeaderLexer,
    ElseIfHeaderLexer, EndLexer, ExceptHeaderLexer, FinallyHeaderLexer, ForHeaderLexer,
    GroupHeaderLexer, IfHeaderLexer, ImplicitCommentLexer, InlineIfHeaderLexer,
    InvalidSectionHeaderLexer, KeywordCallLexer, KeywordSectionHeaderLexer,
    KeywordSettingLexer, Lexer, ReturnLexer, SettingLexer, SettingSectionHeaderLexer,
    SyntaxErrorLexer, TaskSectionHeaderLexer, TestCaseSectionHeaderLexer,
    TestCaseSettingLexer, TryHeaderLexer, VariableLexer, VariableSectionHeaderLexer,
    VarLexer, WhileHeaderLexer
)
from .tokens import StatementTokens, Token


class BlockLexer(Lexer, ABC):
    _dispatch: "tuple|None" = None

    def __init__(self, ctx: LexingContext):
        super().__init__(ctx)
        self.lexers: "list[Lexer]" = []

    def accepts_more(self, statement: StatementTokens) -> bool:
        return True

    def input(self, statement: StatementTokens):
        if self.lexers and self.lexers[-1].accepts_more(statement):
            lexer = self.lexers[-1]
        else:
            lexer = self.lexer_for(statement)
            self.lexers.append(lexer)
        lexer.input(statement)

    def lexer_for(self, statement: StatementTokens) -> Lexer:
        dispatch = type(self)._dispatch
        if dispatch is not None:
            return _dispatch_lexer(dispatch, self.ctx, statement)
        for cls in self.lexer_classes():
            lexer = cls(self.ctx)
            if lexer.handles(statement):
                return lexer
        raise TypeError(
            f"{type(self).__name__} does not have lexer for statement {statement}."
        )

    def lexer_classes(self) -> "tuple[type[Lexer], ...]":
        return ()

    def lex(self):
        for lexer in self.lexers:
            lexer.lex()

    def _lex_with_priority(self, priority: "type[Lexer]"):
        for lexer in self.lexers:
            if isinstance(lexer, priority):
                lexer.lex()
        for lexer in self.lexers:
            if not isinstance(lexer, priority):
                lexer.lex()


class FileLexer(BlockLexer):

    def lex(self):
        self._lex_with_priority(priority=SettingSectionLexer)

    def lexer_classes(self) -> "tuple[type[Lexer], ...]":
        return (
            SettingSectionLexer,
            VariableSectionLexer,
            TestCaseSectionLexer,
            TaskSectionLexer,
            KeywordSectionLexer,
            CommentSectionLexer,
            InvalidSectionLexer,
            ImplicitCommentSectionLexer,
        )


class SectionLexer(BlockLexer, ABC):
    ctx: FileContext

    def accepts_more(self, statement: StatementTokens) -> bool:
        return not statement[0].value.startswith("*")


class SettingSectionLexer(SectionLexer):

    def handles(self, statement: StatementTokens) -> bool:
        return self.ctx.setting_section(statement)

    def lexer_classes(self) -> "tuple[type[Lexer], ...]":
        return (SettingSectionHeaderLexer, SettingLexer)


class VariableSectionLexer(SectionLexer):

    def handles(self, statement: StatementTokens) -> bool:
        return self.ctx.variable_section(statement)

    def lexer_classes(self) -> "tuple[type[Lexer], ...]":
        return (VariableSectionHeaderLexer, VariableLexer)


class TestCaseSectionLexer(SectionLexer):

    def handles(self, statement: StatementTokens) -> bool:
        return self.ctx.test_case_section(statement)

    def lexer_classes(self) -> "tuple[type[Lexer], ...]":
        return (TestCaseSectionHeaderLexer, TestCaseLexer)


class TaskSectionLexer(SectionLexer):

    def handles(self, statement: StatementTokens) -> bool:
        return self.ctx.task_section(statement)

    def lexer_classes(self) -> "tuple[type[Lexer], ...]":
        return (TaskSectionHeaderLexer, TestCaseLexer)


class KeywordSectionLexer(SettingSectionLexer):

    def handles(self, statement: StatementTokens) -> bool:
        return self.ctx.keyword_section(statement)

    def lexer_classes(self) -> "tuple[type[Lexer], ...]":
        return (KeywordSectionHeaderLexer, KeywordLexer)


class CommentSectionLexer(SectionLexer):

    def handles(self, statement: StatementTokens) -> bool:
        return self.ctx.comment_section(statement)

    def lexer_classes(self) -> "tuple[type[Lexer], ...]":
        return (CommentSectionHeaderLexer, CommentLexer)


class ImplicitCommentSectionLexer(SectionLexer):

    def handles(self, statement: StatementTokens) -> bool:
        return True

    def lexer_classes(self) -> "tuple[type[Lexer], ...]":
        return (ImplicitCommentLexer,)


class InvalidSectionLexer(SectionLexer):

    def handles(self, statement: StatementTokens) -> bool:
        return bool(statement and statement[0].value.startswith("*"))

    def lexer_classes(self) -> "tuple[type[Lexer], ...]":
        return (InvalidSectionHeaderLexer, CommentLexer)


class TestOrKeywordLexer(BlockLexer, ABC):
    name_type: str
    _name_seen = False

    def accepts_more(self, statement: StatementTokens) -> bool:
        return not statement[0].value

    def input(self, statement: StatementTokens):
        self._handle_name_or_indentation(statement)
        if statement:
            super().input(statement)

    def _handle_name_or_indentation(self, statement: StatementTokens):
        if not self._name_seen:
            name_token = statement.pop(0)
            name_token.type = self.name_type
            if statement:
                name_token._add_eos_after = True
            self._name_seen = True
        else:
            while statement and not statement[0].value:
                statement.pop(0).type = None  # These tokens will be ignored


class TestCaseLexer(TestOrKeywordLexer):
    name_type = Token.TESTCASE_NAME

    def __init__(self, ctx: SuiteFileContext):
        super().__init__(ctx.test_case_context())

    def lex(self):
        self._lex_with_priority(priority=TestCaseSettingLexer)

    def lexer_classes(self) -> "tuple[type[Lexer], ...]":
        return (
            TestCaseSettingLexer,
            ForLexer,
            InlineIfLexer,
            IfLexer,
            TryLexer,
            WhileLexer,
            GroupLexer,
            VarLexer,
            SyntaxErrorLexer,
            KeywordCallLexer,
        )


class KeywordLexer(TestOrKeywordLexer):
    name_type = Token.KEYWORD_NAME

    def __init__(self, ctx: FileContext):
        super().__init__(ctx.keyword_context())

    def lexer_classes(self) -> "tuple[type[Lexer], ...]":
        return (
            KeywordSettingLexer,
            ForLexer,
            InlineIfLexer,
            IfLexer,
            TryLexer,
            WhileLexer,
            GroupLexer,
            VarLexer,
            ReturnLexer,
            SyntaxErrorLexer,
            KeywordCallLexer,
        )


_BLOCK_HEADER_TYPES = (
    ForHeaderLexer,
    IfHeaderLexer,
    TryHeaderLexer,
    WhileHeaderLexer,
    GroupHeaderLexer,
)


class NestedBlockLexer(BlockLexer, ABC):
    ctx: "TestCaseContext|KeywordContext"

    def __init__(self, ctx: "TestCaseContext|KeywordContext"):
        super().__init__(ctx)
        self._block_level = 0

    def accepts_more(self, statement: StatementTokens) -> bool:
        return self._block_level > 0

    def input(self, statement: StatementTokens):
        super().input(statement)
        lexer = self.lexers[-1]
        if isinstance(lexer, _BLOCK_HEADER_TYPES):
            self._block_level += 1
        elif isinstance(lexer, EndLexer):
            self._block_level -= 1


class ForLexer(NestedBlockLexer):

    def handles(self, statement: StatementTokens) -> bool:
        return statement[0].value == "FOR"

    def lexer_classes(self) -> "tuple[type[Lexer], ...]":
        return (
            ForHeaderLexer,
            InlineIfLexer,
            IfLexer,
            TryLexer,
            WhileLexer,
            EndLexer,
            GroupLexer,
            VarLexer,
            ReturnLexer,
            ContinueLexer,
            BreakLexer,
            SyntaxErrorLexer,
            KeywordCallLexer,
        )


class WhileLexer(NestedBlockLexer):

    def handles(self, statement: StatementTokens) -> bool:
        return statement[0].value == "WHILE"

    def lexer_classes(self) -> "tuple[type[Lexer], ...]":
        return (
            WhileHeaderLexer,
            ForLexer,
            InlineIfLexer,
            IfLexer,
            TryLexer,
            EndLexer,
            GroupLexer,
            VarLexer,
            ReturnLexer,
            ContinueLexer,
            BreakLexer,
            SyntaxErrorLexer,
            KeywordCallLexer,
        )


class TryLexer(NestedBlockLexer):

    def handles(self, statement: StatementTokens) -> bool:
        return statement[0].value == "TRY"

    def lexer_classes(self) -> "tuple[type[Lexer], ...]":
        return (
            TryHeaderLexer,
            ExceptHeaderLexer,
            ElseHeaderLexer,
            FinallyHeaderLexer,
            ForLexer,
            InlineIfLexer,
            IfLexer,
            WhileLexer,
            EndLexer,
            VarLexer,
            GroupLexer,
            ReturnLexer,
            BreakLexer,
            ContinueLexer,
            SyntaxErrorLexer,
            KeywordCallLexer,
        )


class GroupLexer(NestedBlockLexer):

    def handles(self, statement: StatementTokens) -> bool:
        return statement[0].value == "GROUP"

    def lexer_classes(self) -> "tuple[type[Lexer], ...]":
        return (
            GroupHeaderLexer,
            InlineIfLexer,
            IfLexer,
            ForLexer,
            TryLexer,
            WhileLexer,
            EndLexer,
            VarLexer,
            ReturnLexer,
            ContinueLexer,
            BreakLexer,
            SyntaxErrorLexer,
            KeywordCallLexer,
        )


class IfLexer(NestedBlockLexer):

    def handles(self, statement: StatementTokens) -> bool:
        return statement[0].value == "IF" and len(statement) <= 2

    def lexer_classes(self) -> "tuple[type[Lexer], ...]":
        return (
            InlineIfLexer,
            IfHeaderLexer,
            ElseIfHeaderLexer,
            ElseHeaderLexer,
            ForLexer,
            TryLexer,
            WhileLexer,
            EndLexer,
            VarLexer,
            GroupLexer,
            ReturnLexer,
            ContinueLexer,
            BreakLexer,
            SyntaxErrorLexer,
            KeywordCallLexer,
        )


class InlineIfLexer(NestedBlockLexer):

    def handles(self, statement: StatementTokens) -> bool:
        return len(statement) > 2 and _is_inline_if(statement)

    def accepts_more(self, statement: StatementTokens) -> bool:
        return False

    def lexer_classes(self) -> "tuple[type[Lexer], ...]":
        return (
            InlineIfHeaderLexer,
            ElseIfHeaderLexer,
            ElseHeaderLexer,
            VarLexer,
            GroupLexer,
            ReturnLexer,
            ContinueLexer,
            BreakLexer,
            KeywordCallLexer,
        )

    def input(self, statement: StatementTokens):
        for part in self._split(statement):
            if part:
                super().input(part)

    def _split(self, statement: StatementTokens) -> "Iterator[StatementTokens]":
        current = []
        expect_condition = False
        for token in statement:
            if expect_condition:
                if token is not statement[-1]:
                    token._add_eos_after = True
                current.append(token)
                yield current
                current = []
                expect_condition = False
            elif token.value == "IF":
                current.append(token)
                expect_condition = True
            elif normalize_whitespace(token.value) == "ELSE IF":
                token._add_eos_before = True
                yield current
                current = [token]
                expect_condition = True
            elif token.value == "ELSE":
                token._add_eos_before = True
                if token is not statement[-1]:
                    token._add_eos_after = True
                yield current
                current = []
                yield [token]
            else:
                current.append(token)
        yield current


# =====================================================================
# Dispatch table based lexer resolution
# =====================================================================
# BlockLexer.lexer_for() uses per-class dispatch tables for O(1) lookup
# by the first token's value instead of iterating through lexer_classes()
# and trial-instantiating each candidate. The lexer_classes() methods are
# retained as documentation and as fallback for low-frequency paths
# (section-level lexers) that rely on context-dependent handles() logic.

_VARIABLE_PREFIXES = frozenset("$@%&")

_SYNTAX_ERROR_VALUES = frozenset(
    {
        "ELSE",
        "ELSE IF",
        "EXCEPT",
        "FINALLY",
        "BREAK",
        "CONTINUE",
        "RETURN",
        "END",
    }
)

# Mapping from lexer class to the first-token values it handles.
_LEXER_VALUES: "dict[type[Lexer], tuple[str, ...]]" = {
    ForHeaderLexer: ("FOR",),
    ForLexer: ("FOR",),
    IfHeaderLexer: ("IF",),
    IfLexer: ("IF",),
    InlineIfHeaderLexer: ("IF",),
    ElseIfHeaderLexer: ("ELSE IF",),
    ElseHeaderLexer: ("ELSE",),
    TryHeaderLexer: ("TRY",),
    TryLexer: ("TRY",),
    ExceptHeaderLexer: ("EXCEPT",),
    FinallyHeaderLexer: ("FINALLY",),
    WhileHeaderLexer: ("WHILE",),
    WhileLexer: ("WHILE",),
    GroupHeaderLexer: ("GROUP",),
    GroupLexer: ("GROUP",),
    EndLexer: ("END",),
    VarLexer: ("VAR",),
    ReturnLexer: ("RETURN",),
    ContinueLexer: ("CONTINUE",),
    BreakLexer: ("BREAK",),
}


def _is_inline_if(statement: StatementTokens) -> bool:
    """Check if statement is an inline IF (optional assigns followed by IF)."""
    for token in statement:
        if token.value == "IF":
            return True
        if not is_assign(
            token.value, allow_assign_mark=True, allow_nested=True, allow_items=True
        ):
            return False
    return False


def _build_dispatch(
    lexer_classes: "tuple[type[Lexer], ...]",
) -> "tuple[dict[str, type[Lexer]], type[Lexer]|None, type[Lexer]|None, type[Lexer]|None, type[Lexer]|None]":
    """Build a dispatch table from a ``lexer_classes`` tuple.

    Returns ``(value_map, setting_cls, default_cls, inline_if_cls, if_cls)``.
    """
    value_map: "dict[str, type[Lexer]]" = {}
    setting_cls = None
    default_cls = None
    inline_if_cls = None
    if_cls = None
    for cls in lexer_classes:
        if cls in (TestCaseSettingLexer, KeywordSettingLexer):
            setting_cls = cls
        elif cls is KeywordCallLexer:
            default_cls = cls
        elif cls is InlineIfLexer:
            inline_if_cls = cls
        elif cls is SyntaxErrorLexer:
            for value in _SYNTAX_ERROR_VALUES:
                value_map.setdefault(value, cls)
        else:
            values = _LEXER_VALUES.get(cls, ())
            for value in values:
                if value == "IF":
                    if_cls = cls
                value_map.setdefault(value, cls)
    return value_map, setting_cls, default_cls, inline_if_cls, if_cls


def _dispatch_lexer(
    dispatch: "tuple[dict[str, type[Lexer]], type[Lexer]|None, type[Lexer]|None, type[Lexer]|None, type[Lexer]|None]",
    ctx: LexingContext,
    statement: StatementTokens,
) -> Lexer:
    """Resolve the correct lexer for *statement* using a dispatch table."""
    value_map, setting_cls, default_cls, inline_if_cls, if_cls = dispatch
    value = statement[0].value
    # Settings: [Template], [Tags], etc.
    if setting_cls is not None and value[:1] == "[" and value[-1:] == "]":
        return setting_cls(ctx)
    # Exact value lookup.
    cls = value_map.get(value)
    if cls is not None:
        # IF needs disambiguation between block IF and inline IF.
        if value == "IF" and inline_if_cls is not None:
            if len(statement) <= 2:
                return if_cls(ctx)
            return inline_if_cls(ctx)
        return cls(ctx)
    # "ELSE IF" with extra whitespace (e.g. "ELSE  IF").
    if len(value) > 4 and value[:4] == "ELSE":
        cls = value_map.get(normalize_whitespace(value))
        if cls is not None:
            return cls(ctx)
    # Inline IF with assign prefix: ``${var}=    IF    ${cond}    Keyword``.
    if (
        len(statement) > 2
        and value[:1] in _VARIABLE_PREFIXES
        and _is_inline_if(statement)
    ):
        if inline_if_cls is not None:
            return inline_if_cls(ctx)
        # Inside InlineIfLexer sub-parts, assigns before IF are handled
        # by InlineIfHeaderLexer which is registered under "IF".
        if_handler = value_map.get("IF")
        if if_handler is not None:
            return if_handler(ctx)
    # Default: KeywordCallLexer (catch-all).
    if default_cls is not None:
        return default_cls(ctx)
    raise TypeError(f"No lexer available for statement {statement}.")


# Build dispatch tables for the high-frequency lexer classes.
# Section-level lexers (FileLexer, SectionLexer subclasses) are excluded
# because their handles() methods depend on context and language settings.
TestCaseLexer._dispatch = _build_dispatch(
    (
        TestCaseSettingLexer,
        ForLexer,
        InlineIfLexer,
        IfLexer,
        TryLexer,
        WhileLexer,
        GroupLexer,
        VarLexer,
        SyntaxErrorLexer,
        KeywordCallLexer,
    )
)
KeywordLexer._dispatch = _build_dispatch(
    (
        KeywordSettingLexer,
        ForLexer,
        InlineIfLexer,
        IfLexer,
        TryLexer,
        WhileLexer,
        GroupLexer,
        VarLexer,
        ReturnLexer,
        SyntaxErrorLexer,
        KeywordCallLexer,
    )
)
ForLexer._dispatch = _build_dispatch(
    (
        ForHeaderLexer,
        InlineIfLexer,
        IfLexer,
        TryLexer,
        WhileLexer,
        EndLexer,
        GroupLexer,
        VarLexer,
        ReturnLexer,
        ContinueLexer,
        BreakLexer,
        SyntaxErrorLexer,
        KeywordCallLexer,
    )
)
WhileLexer._dispatch = _build_dispatch(
    (
        WhileHeaderLexer,
        ForLexer,
        InlineIfLexer,
        IfLexer,
        TryLexer,
        EndLexer,
        GroupLexer,
        VarLexer,
        ReturnLexer,
        ContinueLexer,
        BreakLexer,
        SyntaxErrorLexer,
        KeywordCallLexer,
    )
)
TryLexer._dispatch = _build_dispatch(
    (
        TryHeaderLexer,
        ExceptHeaderLexer,
        ElseHeaderLexer,
        FinallyHeaderLexer,
        ForLexer,
        InlineIfLexer,
        IfLexer,
        WhileLexer,
        EndLexer,
        VarLexer,
        GroupLexer,
        ReturnLexer,
        BreakLexer,
        ContinueLexer,
        SyntaxErrorLexer,
        KeywordCallLexer,
    )
)
GroupLexer._dispatch = _build_dispatch(
    (
        GroupHeaderLexer,
        InlineIfLexer,
        IfLexer,
        ForLexer,
        TryLexer,
        WhileLexer,
        EndLexer,
        VarLexer,
        ReturnLexer,
        ContinueLexer,
        BreakLexer,
        SyntaxErrorLexer,
        KeywordCallLexer,
    )
)
IfLexer._dispatch = _build_dispatch(
    (
        InlineIfLexer,
        IfHeaderLexer,
        ElseIfHeaderLexer,
        ElseHeaderLexer,
        ForLexer,
        TryLexer,
        WhileLexer,
        EndLexer,
        VarLexer,
        GroupLexer,
        ReturnLexer,
        ContinueLexer,
        BreakLexer,
        SyntaxErrorLexer,
        KeywordCallLexer,
    )
)
InlineIfLexer._dispatch = _build_dispatch(
    (
        InlineIfHeaderLexer,
        ElseIfHeaderLexer,
        ElseHeaderLexer,
        VarLexer,
        GroupLexer,
        ReturnLexer,
        ContinueLexer,
        BreakLexer,
        KeywordCallLexer,
    )
)
