"""Whom Cela believes when a server proves who it is: those whom Windows does."""

import ssl


def trusted() -> ssl.SSLContext:
    """Returns what asks a server for its certificate, and looks at it and its name.

    The authorities are those of the machine, a company's own among them. A certificate
    that is itself among them is enough, as it is for Windows. One that leaves out what
    newer versions of Python ask for besides is not refused: those of a company may.
    """
    context = ssl.create_default_context()
    context.verify_flags |= ssl.VERIFY_X509_PARTIAL_CHAIN
    context.verify_flags &= ~ssl.VERIFY_X509_STRICT
    return context


def authorities() -> str:
    """Returns their certificates as text, for a driver that does not ask Windows."""
    found = ssl.create_default_context().get_ca_certs(binary_form=True)
    return "".join(map(ssl.DER_cert_to_PEM_cert, found))
