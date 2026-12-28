"""In the place of jpype, with IBM's driver in it: it starts no Java."""

# The names are those that Java and jpype have.
# ruff: noqa: N802, N803, N815, N818

from typing import Any

BINARY, VARCHAR = -2, 12


class JException(Exception):
    """What went wrong, as a driver of Java says it."""

    def __init__(self, text: str | None, state: str = "") -> None:
        super().__init__(text)
        self.text, self.state = text, state

    def getMessage(self) -> str | None:
        return self.text

    def getSQLState(self) -> str:
        return self.state


class Results:
    """What a read brought.

    `BAD` is a value that the system could not read, `NO_DIGIT` one that the driver
    could not, and `CUT` a text that ends in half of a character.
    """

    BAD, NO_DIGIT, CUT = object(), object(), object()

    def __init__(self, columns: list[Any], rows: Any) -> None:
        self.columns = [(x, VARCHAR) if isinstance(x, str) else x for x in columns]
        self.rows, self.row, self.last = iter(rows), (), None

    def getMetaData(self) -> "Results":
        return self

    def getColumnCount(self) -> int:
        return len(self.columns)

    def getColumnLabel(self, at: int) -> str:
        return self.columns[at - 1][0]

    def getColumnType(self, at: int) -> int:
        return self.columns[at - 1][1]

    def next(self) -> bool:
        self.row = next(self.rows, None)
        return self.row is not None

    def getString(self, at: int) -> Any:
        self.last = self.row[at - 1]
        if self.last is self.NO_DIGIT:
            raise JException("Internal driver error. (Low-order nibble of the byte)")
        if self.last is self.CUT:
            raise UnicodeDecodeError("utf-8", b"\xed", 0, 1, "invalid")
        return None if self.last is self.BAD else self.last

    getBytes = getString

    def wasNull(self) -> bool:
        return self.last is None


class Session:
    """What the driver gives: it writes down what it was asked, and how it ended.

    Attributes:
        brings: for each statement, its columns and its rows, or what goes wrong.
    """

    def __init__(self) -> None:
        self.brings: dict[str, Any] = {}
        self.asked: list[str] = []
        self.ended: list[str] = []
        self.given: dict[str, str] = {}
        self.address = ""
        self.started: tuple[Any, ...] = ()
        self.saves, self.only_reads, self.escapes = True, True, True
        self.seconds = 0

    def isReadOnly(self) -> bool:
        return self.only_reads

    def getAutoCommit(self) -> bool:
        return self.saves

    def setAutoCommit(self, saves: bool) -> None:
        self.saves = saves

    def createStatement(self) -> "Session":
        return self

    def setEscapeProcessing(self, escapes: bool) -> None:
        self.escapes = escapes

    def setQueryTimeout(self, seconds: int) -> None:
        self.seconds = seconds

    def executeQuery(self, sql: str) -> Results:
        self.asked.append(sql)
        brings = self.brings.get(sql, ([], []))
        if isinstance(brings, Exception):
            raise brings
        return Results(*brings)

    def getMetaData(self) -> "Session":
        return self

    def getDatabaseProductVersion(self) -> str:
        return "07.05.0000 V7R5m0"

    def rollback(self) -> None:
        self.ended.append("rollback")

    def close(self) -> None:
        self.ended.append("close")


session = Session()


class Properties(dict):
    """The settings that a driver of Java is given."""

    def setProperty(self, name: str, value: str) -> None:
        self[name] = value


class Driver:
    """IBM's driver."""

    def connect(self, address: str, given: Properties) -> Session:
        session.address, session.given = address, dict(given)
        if isinstance(refuses := session.brings.get("connect"), Exception):
            raise refuses
        return session


def JClass(name: str) -> type:
    return {
        "java.util.Properties": Properties,
        "com.ibm.as400.access.AS400JDBCDriver": Driver,
    }[name]


def startJVM(*given: str, classpath: list[str], convertStrings: bool) -> None:
    assert convertStrings
    session.started = (*given, *classpath)
    if isinstance(refuses := session.brings.get("java"), Exception):
        raise refuses
