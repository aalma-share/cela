"""What may be read of Jira: its interfaces, and what is left out of them.

Every request is a GET, which in these interfaces only reads, but for what is left out
below. The rest of what answers under /rest/ is of other programs inside Jira, whose GET
may do anything.
"""

INTERFACES = (
    ("rest", "api", "2"),
    ("rest", "api", "latest"),
    ("rest", "agile", "1.0"),
    ("rest", "agile", "latest"),
    # The charts of a board. Others of the same program write down what was looked at.
    ("rest", "greenhopper", "1.0", "rapid", "charts"),
    # The commits, the branches and the pull requests of a ticket.
    ("rest", "dev-status", "1.0", "issue"),
    ("rest", "dev-status", "latest", "issue"),
    ("rest", "servicedeskapi"),
    ("rest", "insight", "1.0"),
    ("rest", "assets", "1.0"),
)
LEFT_OUT = {
    "email-templates": "writes a file on the server",
}
PARAMETERS_LEFT_OUT = {
    "flush": "empties what the server keeps at hand",
    "updatehistory": "writes the ticket down among the last ones you opened",
    "os_username": "signs in as another",
    "os_password": "signs in as another",
    "os_authtype": "signs in another way",
    "os_cookie": "keeps a session open",
}
