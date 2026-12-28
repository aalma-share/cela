"""What a read of PostgreSQL does not have."""

from systems.sql.guard import Dialect, Names, words

POSTGRESQL = Dialect(
    # It takes no second statement without a `;`, so these are the ones that change
    # something inside a read.
    words=words("INSERT UPDATE DELETE MERGE INTO"),
    names=(
        Names(
            "has the hash of the passwords: pg_roles has the rest",
            words("PG_AUTHID PG_SHADOW"),
        ),
        Names("reads a table as its file is, past its rules", words("GET_RAW_PAGE")),
        Names(
            "may have the password of another server",
            words("""
                PG_USER_MAPPING PG_USER_MAPPINGS _PG_USER_MAPPINGS USER_MAPPING_OPTIONS
                PG_HBA_FILE_RULES
            """),
        ),
        Names(
            "may have the password of another server: see pg_stat_subscription",
            words("PG_SUBSCRIPTION SUBCONNINFO"),
        ),
        Names(
            "has passwords, already opened or as they are",
            words("DECRYPTED_SECRETS PG_DIST_AUTHINFO PG_DIST_POOLINFO"),
        ),
        Names(
            "runs what a text says in another server or session, where it is saved",
            words("DBMS_SQL DBMS_PIPE MASTER_MODIFY_MULTIPLE_SHARDS"),
            starting=("RUN_COMMAND_ON_", "MASTER_RUN_ON_WORKER", "PG_BACKGROUND_"),
        ),
        Names(
            "may have a password: pg_settings has the rest",
            words("PG_FILE_SETTINGS PG_SHOW_ALL_FILE_SETTINGS"),
        ),
        Names(
            "opens what a password protects",
            words("DECRYPT DECRYPT_IV"),
            starting=("PGP_SYM_DECRYPT", "PGP_PUB_DECRYPT"),
        ),
        Names(
            "runs or reads what a text says, which is not looked into here: write that"
            " read itself",
            words("CROSSTAB CONNECTBY XPATH_TABLE TS_STAT TS_REWRITE"),
            starting=(
                *("CROSSTAB", "QUERY_TO_XML", "CURSOR_TO_XML", "TABLE_TO_XML"),
                *("SCHEMA_TO_XML", "DATABASE_TO_XML"),
            ),
        ),
        Names(
            "opens or writes a file of the server",
            words("""
                PG_LS_DIR PG_STAT_FILE PG_LOGDIR_LS PG_FILE_WRITE PG_FILE_SYNC
                PG_FILE_RENAME PG_FILE_UNLINK PG_FILE_READ PG_FILE_LENGTH
                LO_IMPORT LO_EXPORT UTL_FILE
            """),
            starting=("PG_READ_FILE", "PG_READ_BINARY_FILE"),
        ),
        Names(
            "changes a large object: lo_get reads one",
            words("""
                LO_CREAT LO_CREATE LO_FROM_BYTEA LO_OPEN LO_PUT LO_UNLINK LOWRITE
                LO_TRUNCATE LO_TRUNCATE64
            """),
        ),
        Names(
            "reaches another server",
            words("""
                AWS_LAMBDA AWS_S3 AWS_BEDROCK AWS_SAGEMAKER AWS_COMPREHEND
                AZURE_STORAGE AZURE_AI AZURE_ML AZURE_OPENAI AZURE_COGNITIVE GOOGLE_ML
                ML_PREDICT_ROW ORACLE_EXECUTE
                HTTP_DELETE HTTP_GET HTTP_HEAD HTTP_PATCH HTTP_POST HTTP_PUT
                UTL_HTTP UTL_SMTP UTL_MAIL UTL_TCP
            """),
            starting=("DBLINK",),
        ),
        Names(
            "takes a number of the sequence, or sets it: pg_sequences has the last one",
            words("NEXTVAL SETVAL"),
        ),
        Names("changes a setting: current_setting reads one", words("SET_CONFIG")),
        Names(
            "keeps a lock that stops others",
            words("BT_INDEX_PARENT_CHECK"),
            starting=("PG_ADVISORY_", "PG_TRY_ADVISORY_"),
        ),
        Names(
            "acts on the server or on what others run there",
            words("""
                PG_CANCEL_BACKEND PG_TERMINATE_BACKEND PG_LOG_BACKEND_MEMORY_CONTEXTS
                PG_LOG_STANDBY_SNAPSHOT PG_RELOAD_CONF PG_PROMOTE PG_NOTIFY
                PG_ROTATE_LOGFILE PG_ROTATE_LOGFILE_OLD
                PG_EXPORT_SNAPSHOT PG_IMPORT_SYSTEM_COLLATIONS
                PG_SWITCH_WAL PG_SWITCH_XLOG PG_BACKUP_START PG_BACKUP_STOP
                PG_START_BACKUP PG_STOP_BACKUP PG_WAL_REPLAY_PAUSE PG_WAL_REPLAY_RESUME
                PG_XLOG_REPLAY_PAUSE PG_XLOG_REPLAY_RESUME
                PG_REPLICATION_SLOT_ADVANCE PG_SYNC_REPLICATION_SLOTS
                PG_REPLICATION_ORIGIN_ADVANCE PG_REPLICATION_ORIGIN_CREATE
                PG_REPLICATION_ORIGIN_DROP PG_REPLICATION_ORIGIN_SESSION_RESET
                PG_REPLICATION_ORIGIN_SESSION_SETUP PG_REPLICATION_ORIGIN_XACT_RESET
                PG_REPLICATION_ORIGIN_XACT_SETUP
                PG_STAT_KCACHE_RESET PG_QUALSTATS_RESET PG_STAT_MONITOR_RESET
                PG_STAT_STATEMENTS_RESET PG_PREWARM PG_TRUNCATE_VISIBILITY_MAP
                BRIN_SUMMARIZE_NEW_VALUES BRIN_SUMMARIZE_RANGE BRIN_DESUMMARIZE_RANGE
                GIN_CLEAN_PENDING_LIST
            """),
            starting=(
                *("PG_CREATE_", "PG_COPY_", "PG_DROP_", "PG_STAT_RESET"),
                *("PG_LOGICAL_EMIT_", "PG_LOGICAL_SLOT_GET_", "AUTOPREWARM_"),
                *("PG_BUFFERCACHE_EVICT", "PG_BUFFERCACHE_MARK_", "PG_CLEAR_"),
                *("PG_RESTORE_", "HEAP_FORCE_"),
            ),
        ),
    ),
    quoted='"name"',
    nested=True,
    letters=True,
    begins=words("SELECT WITH VALUES TABLE"),
    # Not by its name alone, which a column may have.
    called=words("HTTP"),
    patterns=(
        (
            r"(?i)\bFOR\s+(?:KEY\s+)?SHARE\b",
            "FOR SHARE keeps a lock that stops others: take it out",
        ),
    ),
    raw=(
        (
            r"(?i)(?<![\w$])u&['\"]",
            "U& writes letters by their number, which is not read here: write them",
        ),
    ),
)
