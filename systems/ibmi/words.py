"""What a read of an IBM i does not have."""

from systems.sql.guard import Dialect, Names, words

IBMI = Dialect(
    # It takes no second statement without a `;`, so these are the ones that change
    # something inside a read, or that could end a WITH.
    words=words("INSERT UPDATE DELETE MERGE INTO CALL NEXTVAL"),
    names=(
        Names(
            "runs a command of the system: the services of QSYS2 read most of what one"
            " would show",
            words("QCMDEXC"),
        ),
        Names(
            "opens what a password protects, or says the hint of it",
            words("GETHINT"),
            starting=("DECRYPT_",),
        ),
        Names(
            "shows the variables of a job, which may have a password",
            words("GETENV ENVIRONMENT_VARIABLE_INFO"),
        ),
        Names(
            "opens or changes a file of the server's folders",
            words("""
                IFS_UNLINK IFS_RENAME GENERATE_PDF GENERATE_SPREADSHEET
                KERBEROS_KEYTAB_ENTRIES
                GET_BLOB_FROM_FILE GET_CLOB_FROM_FILE GET_DBCLOB_FROM_FILE GET_XML_FILE
            """),
            starting=("IFS_READ",),
        ),
        Names(
            "takes the message out of its queue: DATA_QUEUE_ENTRIES only reads",
            words("RECEIVE_DATA_QUEUE"),
        ),
        Names(
            "sends a message of a queue, or takes it out of there: MQREAD only reads",
            starting=("MQSEND", "MQRECEIVE"),
        ),
        Names(
            "changes something of the system",
            words("""
                PUTENV REPLY_INQUIRY_MESSAGES CHANGE_USER_PROFILE CHANGE_TOTP_KEY
                ADD_VALIDATION_LIST_ENTRY CHANGE_VALIDATION_LIST_ENTRY
                REMOVE_VALIDATION_LIST_ENTRY
                ASSOCIATE_JOURNAL_RECEIVER CREATE_DATA_JOURNAL_READER
            """),
            starting=("REMOVE_USER_INDEX_ENTRY",),
        ),
        Names(
            "goes to a web address or sends a mail",
            words("SEND_EMAIL"),
            starting=(
                *("HTTP_GET", "HTTP_PUT", "HTTP_POST", "HTTP_DELETE", "HTTP_PATCH"),
                *("HTTPGET", "HTTPPUT", "HTTPPOST", "HTTPDELETE", "HTTPHEAD"),
                *("HTTPBLOB", "HTTPCLOB"),
            ),
        ),
    ),
    quoted='"NAME"',
    letters=True,
    begins=words("SELECT WITH VALUES"),
    joins=words("UNION EXCEPT INTERSECT ALL DISTINCT"),
    # A function.
    reads=r"(?i)\bINSERT\s*\(",
    patterns=(
        (
            r"(?i)\bNEXT\s+VALUE\s+FOR\b",
            "NEXT VALUE FOR takes a number of the sequence, which nothing gives back:"
            " PREVIOUS VALUE FOR only reads",
        ),
        (
            r"(?i)\bKEEP\s+(?:\w+\s+)?LOCKS\b",
            "it keeps locks that stop others: take out KEEP LOCKS, or USE AND KEEP ..."
            " LOCKS",
        ),
        # A name of a WITH may be called like one.
        (
            r"(?i)\bWITH\s+R[RS]\b(?!\s*(?:\(|AS\b))",
            "WITH RR and WITH RS keep locks that stop others: use WITH UR, or nothing",
        ),
    ),
    raw=(
        (
            r"(?i)(?<![\w$#@])u&['\"]",
            "U& writes letters by their number, which is not read here: write them",
        ),
    ),
)
