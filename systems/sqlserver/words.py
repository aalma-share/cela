"""What a read of SQL Server does not have, and the procedures that only read."""

from systems.sql.guard import Dialect, Names, words

TSQL = Dialect(
    # A statement may begin with no `;` before it, so any word that begins one counts.
    words=words("""
        INSERT UPDATE DELETE MERGE TRUNCATE INTO BULK WRITETEXT UPDATETEXT READTEXT
        CREATE ALTER DROP RENAME ADD ENABLE DISABLE
        GRANT REVOKE DENY SETUSER REVERT
        EXEC EXECUTE DECLARE SET BEGIN COMMIT ROLLBACK SAVE TRAN TRANSACTION
        IF WHILE GOTO RETURN PRINT RAISERROR THROW WAITFOR USE GO
        OPEN CLOSE DEALLOCATE SEND RECEIVE
        BACKUP RESTORE DUMP LOAD DBCC KILL CHECKPOINT RECONFIGURE SHUTDOWN
    """),
    names=(
        Names(
            "has the hash of the passwords: sys.server_principals has the logins"
            " without it",
            words("SQL_LOGINS SYSLOGINS LOGINPROPERTY PWDCOMPARE PWDENCRYPT"),
        ),
        Names(
            "may have the password of a linked server: sp_helpserver has the rest",
            words("PROVIDER_STRING PROVIDERSTRING SYSSERVERS"),
        ),
        Names(
            "may have a password of the replication",
            words("""
                MSDISTPUBLISHERS MSSUBSCRIBER_INFO PUBLISHER_PASSWORD
                SUBSCRIBER_PASSWORD DISTRIBUTOR_PASSWORD FTP_PASSWORD
                INTERNET_PASSWORD JOB_PASSWORD DTS_PACKAGE_PASSWORD
            """),
        ),
        Names(
            "opens what a key or a password protects",
            words("""
                DECRYPTBYKEY DECRYPTBYKEYAUTOCERT DECRYPTBYKEYAUTOASYMKEY
                DECRYPTBYCERT DECRYPTBYASYMKEY DECRYPTBYPASSPHRASE CERTPRIVATEKEY
            """),
        ),
        Names(
            "has whole packages, with the passwords of what they connect to",
            words("SYSSSISPACKAGES SYSDTSPACKAGES SYSDTSPACKAGES90"),
        ),
        Names(
            "has the commands of the jobs, which often have a password:"
            " msdb.dbo.sysjobs and sysjobhistory say the rest of them",
            words("SYSJOBSTEPS SYSJOBSTEPSLOGS"),
        ),
        Names(
            "opens another server, or a file of the server",
            words("""
                OPENQUERY OPENROWSET OPENDATASOURCE
                FN_XE_FILE_TARGET_READ_FILE FN_XE_TELEMETRY_BLOB_TARGET_READ_FILE
                FN_GET_AUDIT_FILE FN_GET_AUDIT_FILE_V2 FN_TRACE_GETTABLE
                FN_DUMP_DBLOG FN_DUMP_DBLOG_XTP FN_DBLOG FN_DBLOG_XTP FN_FULL_DBLOG
                DM_OS_FILE_EXISTS DM_OS_ENUMERATE_FILESYSTEM
            """),
        ),
        Names(
            "takes a statement as a text, which is not looked into here",
            words("DM_EXEC_DESCRIBE_FIRST_RESULT_SET"),
        ),
        Names(
            "holds a lock that stops others",
            words("""
                TABLOCK TABLOCKX HOLDLOCK UPDLOCK XLOCK PAGLOCK SERIALIZABLE
                REPEATABLEREAD
            """),
        ),
    ),
    quoted="[name]",
    brackets=True,
    nested=True,
    letters=True,
    hints={"MERGE": words("JOIN UNION"), "USE": words("HINT PLAN")},
    patterns=(
        (
            r"(?i)\bNEXT\s+VALUE\s+FOR\b",
            "NEXT VALUE FOR takes a number of the sequence, which nothing gives back",
        ),
        (
            r"(?i)\b(?:END|MOVE|GET)\s+CONVERSATION\b",
            "a CONVERSATION is changed by what is asked of it",
        ),
        (r"\{", "a { outside a text can call a procedure: write it another way"),
    ),
)

# The procedures of the server that only read, whatever they are given. sp_spaceused is
# the one that may write, and check.py says how.
PROCEDURES = words("""
    sp_help sp_helptext sp_helpindex sp_helpconstraint sp_helptrigger sp_helpstats
    sp_helpdb sp_helpfile sp_helpfilegroup sp_helpserver sp_helpsort
    sp_helpuser sp_helprole sp_helprolemember sp_helprotect sp_helplogins
    sp_helpsrvrole sp_helpsrvrolemember sp_helplinkedsrvlogin
    sp_columns sp_tables sp_stored_procedures sp_sproc_columns sp_pkeys sp_fkeys
    sp_statistics sp_special_columns sp_databases sp_depends sp_spaceused
    sp_who sp_who2 sp_lock sp_server_info
""")
