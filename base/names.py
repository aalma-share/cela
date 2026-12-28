"""Names that every type reads the same way: of files with a secret, and of agents.

Besides them, how the name of something found becomes a connection's.
"""

import re
from fnmatch import fnmatchcase

# What a copy of a file has after its name.
_COPY = re.compile(
    r"(?:[.~_-](?:bak[0-9]*|backup|old|new|orig|save|copy|swp|txt|zip|[0-9]+)|~)+\Z"
)
# The name of a file that holds a secret, in small letters, and of a copy of one.
SECRET_FILES = (
    *(".env", ".env.*", "*.env", "*.pem", "*.pfx", "*.key", "*.p12", "*.jks"),
    *(
        "*.keystore",
        "*.keytab",
        "*.kdbx",
        "*.ppk",
        "*.kubeconfig",
        "*.tfvars",
        "*.tfvars.json",
    ),
    *("*.tfstate", ".envrc", ".aws", "local.settings.json", "cwallet.sso"),
    *("id_rsa*", "id_dsa*", "id_ecdsa*", "id_ed25519*"),
    *(
        ".git-credentials",
        ".netrc",
        "_netrc",
        ".pgpass",
        "pgpass.conf",
        ".npmrc",
        ".pypirc",
    ),
    *(".vault-token", ".databrickscfg", ".snowsql", "rclone.conf", ".htpasswd"),
    *("credentials.json", "credentials.yml", "credentials.yaml", "secret.yaml"),
    *(
        "secret.yml",
        "secrets.json",
        "secrets.yaml",
        "secrets.yml",
        "secrets.toml",
        "airflow.cfg",
    ),
)
# A comment that names an agent or a model is refused.
AGENTS = re.compile(
    r"(?i)\b(?:claude|anthropic|openai|chatgpt|gpt(?:-?[0-9o]| [0-9])\w*|codex"
    r"|copilot|gemini|llm|ai (?:agent|assistant))\b"
)


# And on this machine, those of the person's own programs, or the folder of them.
SECRET_HERE = (
    *SECRET_FILES,
    *(".ssh", ".azure", ".kube", ".docker", ".gnupg", "pip.ini", "credentials"),
)


def secret_file(path: str, names: tuple[str, ...] = SECRET_FILES) -> str | None:
    """Returns the part of a path whose name says that it holds a secret, if any."""
    for part in re.split(r"[/\\]", path):
        # Windows takes off what a name ends in, such as a space or a dot.
        name = part.strip().rstrip(". \"'").lower()
        # No file has a longer name, and a very long one would take minutes.
        of = _COPY.sub("", name) if len(name) < 256 else name
        if any(fnmatchcase(x, secret) for x in {name, of} for secret in names):
            return part
    return None


def connection_name(text: str) -> str:
    """Returns the name of something found as a connection can have it."""
    return (
        re.sub(r"[^a-z0-9]+", "-", text.lower()).lstrip("-0123456789")[:64].strip("-")
    )
