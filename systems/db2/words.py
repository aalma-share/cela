"""What a read of Db2 does not have, and what it may call of the server's modules."""

from systems.sql.guard import Dialect, Names, words

DB2 = Dialect(
    # It takes no second statement without a `;`, so these are the ones that change
    # something inside a read, or that could only begin another.
    words=words("""
        INSERT UPDATE DELETE MERGE TRUNCATE INTO
        CREATE ALTER DROP RENAME GRANT REVOKE
        CALL EXEC EXECUTE DECLARE SET BEGIN COMMIT ROLLBACK SAVEPOINT LOCK
        NEXTVAL EXTERNAL
    """),
    names=(
        Names(
            "may have the password of another server",
            words("USEROPTIONS SYSUSEROPTIONS"),
        ),
        Names(
            "opens what a password protects, or says the hint of it",
            words("DECRYPT_BIN DECRYPT_CHAR DECRYPT_DATAKEY GETHINT"),
        ),
        Names(
            "moves the log of the audit to another place",
            words("AUDIT_ARCHIVE"),
        ),
        Names(
            "sends a message of a queue, or takes it out of there: MQREAD only reads",
            starting=("MQSEND", "MQPUBLISH", "MQRECEIVE", "MQSUBSCRIBE", "MQUNSUB"),
        ),
        # In quotes too, which the word alone is not looked for in.
        Names("takes a number of the sequence", words("NEXTVAL")),
        Names(
            "goes to a web address",
            words("TO_EMBEDDING TEXT_GENERATION"),
            starting=(
                *("HTTPGET", "HTTPPUT", "HTTPPOST", "HTTPDELETE", "HTTPHEAD"),
                *("HTTPBLOB", "HTTPCLOB", "SOAPHTTP"),
            ),
        ),
    ),
    quoted='"NAME"',
    letters=True,
    begins=words("SELECT WITH VALUES"),
    joins=words("UNION EXCEPT INTERSECT MINUS ALL DISTINCT"),
    # Two functions, and how long a lock is waited for.
    reads=r"(?i)\b(?:INSERT|TRUNCATE)\s*\(|\bCURRENT\s+LOCK\s+TIMEOUT\b",
    # The rest write files, send mails or run what they are given.
    are_modules=("DBMS_", "UTL_"),
    modules={
        "DBMS_LOB": words("COMPARE GETLENGTH INSTR SUBSTR GET_STORAGE_LIMIT"),
        "DBMS_RANDOM": words("NORMAL RANDOM STRING VALUE"),
        "DBMS_UTILITY": words("GET_HASH_VALUE GET_TIME"),
        "UTL_ENCODE": words("BASE64_DECODE BASE64_ENCODE"),
        "UTL_RAW": words("CAST_TO_VARCHAR2 CAST_TO_RAW CONCAT LENGTH SUBSTR"),
    },
    patterns=(
        (
            r"(?i)\bNEXT\s+VALUE\s+FOR\b",
            "NEXT VALUE FOR takes a number of the sequence, which nothing gives back:"
            " PREVIOUS VALUE FOR only reads",
        ),
        (
            r"(?i)\bUSE\s+AND\s+KEEP\b",
            "it keeps a lock that stops others: take out USE AND KEEP ... LOCKS",
        ),
        # A name of a WITH may be called like one.
        (
            r"(?i)\bWITH\s+R[RS]\b(?!\s*(?:\(|AS\b))",
            "WITH RR and WITH RS keep locks that stop others: use WITH UR, or nothing",
        ),
        (r"\{", "a { outside a text can call a procedure: write it another way"),
    ),
    raw=(
        (
            r"(?i)(?<![\w$#@])u&['\"]",
            "U& writes letters by their number, which is not read here: write them",
        ),
    ),
)
