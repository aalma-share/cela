"""Looks in a query of the logs for what would take it out of them.

That is every subscription that the login sees, another cluster, a database or an
address of the web. Nothing else of the query is looked at: the logs are only read.
"""

import re

from base.errors import RefusedError

# A comment, or a text in each way of writing one. One that does not end, or not in its
# line, is what a group has.
_PIECE = re.compile(
    r"""//[^\r\n]*+
    |```.*?(?:```|(?P<never>\Z))
    |~~~.*?(?:~~~|(?P<nor>\Z))
    |(?:@"(?:[^"\r\n]|"")*+" | @'(?:[^'\r\n]|'')*+'
       |"(?:[^"\\\r\n]|\\[^\r\n])*+" | '(?:[^'\\\r\n]|\\[^\r\n])*+')
    |(?P<open>["'])
    """,
    re.DOTALL | re.VERBOSE,
)
# What follows one of these in a comment may be of the comment or not.
_MAY_END_A_LINE = re.compile("[\x85\u2028\u2029]")
_LEAVES = re.compile(
    r"\b(arg|adx|cluster|external_?data|external_table|ai_chat_completion(?:_prompt)?"
    r"|ai_embeddings?|ai_embed_text|(?:sql|mysql|postgresql|cosmosdb_sql|http)_request"
    r"|http_request_post|azure_digital_twins_query_request)\s*+\(",
    re.IGNORECASE,
)
# A name in brackets is a text, so by here what it says is gone.
_CALLED_IN_BRACKETS = re.compile(r"\]\s*+\(")


def check(query: str) -> None:
    """Checks that a query stays in the logs.

    Raises:
        RefusedError: it calls what goes out of them, or has a text with no end.
    """
    if _MAY_END_A_LINE.search(query):
        raise RefusedError(
            "the query has a character that some take for the end of a line, and which"
            " may not be seen: leave it out"
        )
    left = _PIECE.sub(_without, query)
    if found := _LEAVES.search(left):
        raise RefusedError(
            f"{found[1]}() takes the query out of the logs of this subscription"
        )
    if _CALLED_IN_BRACKETS.search(left):
        raise RefusedError("a name in brackets is called: write it without them")


def _without(piece: re.Match[str]) -> str:
    if piece.lastgroup:
        raise RefusedError("the query has a text that does not end, or not in its line")
    return " "
