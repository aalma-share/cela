"""The names of the files that are not read in a server, for the secret they may hold.

Only the content is kept from being read. That such a file is there, whose it is and
when it changed are not a secret, and are often what has to be known.
"""

from fnmatch import fnmatchcase

from base.names import SECRET_FILES

# In small letters, for any part of a path: a folder of one of these names has them all.
NAMES = (
    *SECRET_FILES,
    # In a server, whatever comes after the name.
    *("*.pem.*", "*.pfx.*", "*.key.*", "*.p12.*", "*.key~", "*.pem~", "*.tfstate.*"),
    # What gives a service its environment, and what keeps the logins of Airflow.
    *(".env*", "*.env.*", "*.env-*", "*.env_*", "*.env~", "environment"),
    *("environ", "airflow.cfg*", ".airflow.cfg*", "airflow.db*", "*passwords.json*"),
    # The keys and the logins of the account itself, and what it has typed.
    *(".ssh", ".aws", ".azure", ".kube", ".docker", ".gnupg", ".password-store"),
    *(".my.cnf", ".mylogin.cnf", ".s3cfg", "profiles.yml"),
    *(".bashrc*", ".bash_profile*", ".bash_login", ".profile*", ".zshrc*"),
    *(".*_history", "credentials", "credentials.*", "*credentials.json"),
    *("secrets", "secrets.*", "passwd-", "shadow", "shadow-"),
    *("gshadow", "gshadow-", "sudoers", "ssh_host_*_key", "*_rsa"),
    *("secret", "secret.*", "password", "password.*", "passwords", "passwords.*"),
    *("*_password", "*_passwords", "*_password.txt", "*_passwords.txt", "*_pass"),
    # The memory of the machine, or of a process, and what is gone once it is read.
    *("kcore", "kmsg", "mem", "trace_pipe"),
)


def secret_part(path: str) -> str | None:
    """Returns the part of a path that says that it holds a secret, if any."""
    for part in path.split("/"):
        if any(fnmatchcase(part.lower(), name) for name in NAMES):
            return part
    return None


def for_grep() -> list[str]:
    """Returns the options that keep grep -r out of them."""
    # grep tells capital letters from small ones, and has no option for this.
    both = [
        "".join(f"[{x}{x.upper()}]" if x.isalpha() else x for x in y) for y in NAMES
    ]
    return [f"{option}={name}" for name in both for option in _EXCLUDE]


_EXCLUDE = ("--exclude", "--exclude-dir")
