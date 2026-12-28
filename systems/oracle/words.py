"""What a read of Oracle does not have, and what it may call of its packages."""

from systems.sql.guard import Dialect, Names, words

ORACLE = Dialect(
    # It takes no second statement without a `;`, so these are the ones that change
    # something inside a read, or that could only begin another.
    words=words("""
        INSERT UPDATE DELETE MERGE INTO
        CREATE ALTER DROP TRUNCATE GRANT REVOKE
        CALL EXEC EXECUTE DECLARE BEGIN COMMIT ROLLBACK SAVEPOINT LOCK
        EXTERNAL
    """),
    names=(
        Names(
            "has the hash of the passwords, or says which ones are known: DBA_USERS has"
            " the rest",
            words("""
                USER$ _BASE_USER USER_HISTORY$ XS$VERIFIERS DEFAULT_PWD$
                CDB_LOCAL_ADMINAUTH$ DBA_USERS_WITH_DEFPWD CDB_USERS_WITH_DEFPWD
                WWV_FLOW_FND_USER
            """),
        ),
        Names(
            "may have the password of another database or of a program: DBA_DB_LINKS"
            " and DBA_CREDENTIALS have the rest",
            words("LINK$ SCHEDULER$_CREDENTIAL JSON$USER_CREDENTIALS"),
            starting=("MGMT_CREDENTIALS",),
        ),
        Names(
            "has the keys of what is encrypted",
            words("""
                ENC$ V$ENCRYPTED_TABLESPACES GV$ENCRYPTED_TABLESPACES
                V_$ENCRYPTED_TABLESPACES GV_$ENCRYPTED_TABLESPACES
            """),
        ),
        Names(
            "is of the tools that take a database out whole, with its passwords",
            starting=("KU$_", "EXU8", "EXU9", "EXU10", "EXU11", "EXU12"),
        ),
        Names(
            "opens a web address, a file of the server, or a table by its name in a"
            " text, which is not looked into here",
            words("""
                HTTPURITYPE FTPURITYPE URIFACTORY DBURITYPE XDBURITYPE BFILENAME
                PREPROCESSOR SEM_MATCH SDO_WFS_PROCESS SDO_OLS
            """),
        ),
    ),
    quoted='"NAME"',
    letters=True,
    joins=words("UNION EXCEPT INTERSECT MINUS ALL DISTINCT"),
    # The rules of a MODEL, the end of a LISTAGG that does not fit, and what a
    # JSON_TRANSFORM gives back, with its path out since it is a text.
    reads=(
        r"(?i)\bRULES\s+UPDATE\b|\bUPDATE\s++(?=[\w$#]*\s*\[)|\bOVERFLOW\s+TRUNCATE\b"
        r"|\b(?:INSERT|MERGE)\s*=|\bCREATE\s+ON\s+MISSING\b"
        r"|\bVARCHAR2\s*(?:\([^()]*\)\s*)?TRUNCATE\b"
    ),
    # The rest write files, call out, run jobs or run what they are given.
    are_modules=(
        *("DBMS_", "UTL_", "APEX_", "CTX_", "OWA_", "WWV_"),
        *("DRITHSX", "SDO_GCDR"),
    ),
    modules={
        "APEX_STRING": words("FORMAT JOIN JOIN_CLOB SPLIT SPLIT_NUMBERS"),
        "DBMS_CRYPTO": words("HASH MAC"),
        "DBMS_FLASHBACK": words("GET_SYSTEM_CHANGE_NUMBER"),
        "DBMS_LOB": words("""
            COMPARE GETCHUNKSIZE GETLENGTH GET_STORAGE_LIMIT INSTR ISSECUREFILE
            ISTEMPORARY SUBSTR
        """),
        # check.py says of what each of them goes.
        "DBMS_METADATA": words("GET_DDL GET_DEPENDENT_DDL GET_GRANTED_DDL"),
        "DBMS_RANDOM": words("NORMAL RANDOM STRING VALUE"),
        "DBMS_ROWID": words("""
            ROWID_BLOCK_NUMBER ROWID_CREATE ROWID_OBJECT ROWID_RELATIVE_FNO
            ROWID_ROW_NUMBER ROWID_TO_ABSOLUTE_FNO ROWID_TYPE
        """),
        "DBMS_SQLTUNE": words("""
            REPORT_SQL_DETAIL REPORT_SQL_MONITOR REPORT_SQL_MONITOR_LIST
            REPORT_SQL_MONITOR_LIST_XML REPORT_SQL_MONITOR_XML REPORT_TUNING_TASK
        """),
        "DBMS_SQL_MONITOR": words("""
            REPORT_SQL_MONITOR REPORT_SQL_MONITOR_LIST REPORT_SQL_MONITOR_LIST_XML
            REPORT_SQL_MONITOR_XML
        """),
        "DBMS_STATS": words("""
            GET_PREFS GET_STATS_HISTORY_AVAILABILITY GET_STATS_HISTORY_RETENTION
        """),
        "DBMS_UTILITY": words("""
            FORMAT_CALL_STACK GET_CPU_TIME GET_HASH_VALUE GET_SQL_HASH GET_TIME
            PORT_STRING
        """),
        "DBMS_WORKLOAD_REPOSITORY": words("""
            ASH_GLOBAL_REPORT_HTML ASH_GLOBAL_REPORT_TEXT ASH_REPORT_HTML
            ASH_REPORT_TEXT AWR_DIFF_REPORT_HTML AWR_DIFF_REPORT_TEXT
            AWR_GLOBAL_DIFF_REPORT_HTML AWR_GLOBAL_DIFF_REPORT_TEXT
            AWR_GLOBAL_REPORT_HTML AWR_GLOBAL_REPORT_TEXT AWR_REPORT_HTML
            AWR_REPORT_TEXT AWR_SQL_REPORT_HTML AWR_SQL_REPORT_TEXT
        """),
        # Not DISPLAY nor DISPLAY_PLAN: they put a text they are given in a statement.
        "DBMS_XPLAN": words("""
            DISPLAY_AWR DISPLAY_CURSOR DISPLAY_SQLSET
            DISPLAY_SQL_PLAN_BASELINE DISPLAY_WORKLOAD_REPOSITORY
        """),
        "UTL_ENCODE": words("""
            BASE64_DECODE BASE64_ENCODE MIMEHEADER_DECODE MIMEHEADER_ENCODE
            QUOTED_PRINTABLE_DECODE QUOTED_PRINTABLE_ENCODE TEXT_DECODE TEXT_ENCODE
            UUDECODE UUENCODE
        """),
        "UTL_I18N": words("""
            ESCAPE_REFERENCE MAP_CHARSET RAW_TO_CHAR RAW_TO_NCHAR STRING_TO_RAW
            TRANSLITERATE UNESCAPE_REFERENCE
        """),
        "UTL_MATCH": words("""
            EDIT_DISTANCE EDIT_DISTANCE_SIMILARITY JARO_WINKLER
            JARO_WINKLER_SIMILARITY
        """),
        "UTL_RAW": words("""
            BIT_AND BIT_COMPLEMENT BIT_OR BIT_XOR CAST_FROM_BINARY_DOUBLE
            CAST_FROM_BINARY_FLOAT CAST_FROM_BINARY_INTEGER CAST_FROM_NUMBER
            CAST_TO_BINARY_DOUBLE CAST_TO_BINARY_FLOAT CAST_TO_BINARY_INTEGER
            CAST_TO_NUMBER CAST_TO_NVARCHAR2 CAST_TO_RAW CAST_TO_VARCHAR2 COMPARE
            CONCAT CONVERT COPIES LENGTH OVERLAY REVERSE SUBSTR TRANSLATE TRANSLITERATE
            XRANGE
        """),
        "UTL_URL": words("ESCAPE UNESCAPE"),
    },
    patterns=(
        # A name of a WITH may be called like one.
        (
            r"(?i)\bWITH\s+(?:FUNCTION|PROCEDURE)\s+(?!AS\b)\w",
            "a function inside a WITH can do anything: write a read without it",
        ),
    ),
)

# What GET_DDL goes of, and what depends on it or is granted: the code of a user, a
# role, a link, a credential or a job has what gets in with it.
WITH_CODE = words("""
    AQ_QUEUE AQ_QUEUE_TABLE AUDIT_OBJ CLUSTER COMMENT CONSTRAINT CONTEXT DEFAULT_ROLE
    DIMENSION DIRECTORY FUNCTION INDEX INDEXTYPE JAVA_SOURCE LIBRARY MATERIALIZED_VIEW
    MATERIALIZED_VIEW_LOG OBJECT_GRANT OPERATOR PACKAGE PACKAGE_BODY PACKAGE_SPEC
    PROCEDURE PROFILE REF_CONSTRAINT RLS_POLICY ROLE_GRANT SEQUENCE SYNONYM SYSTEM_GRANT
    TABLE TABLESPACE TABLESPACE_QUOTA TRIGGER TYPE TYPE_BODY TYPE_SPEC VIEW
""")
