"""Errors with a plain-language message and an internal code.

The code is for tests and logs. Volunteers see only the message.
"""


class FbError(Exception):
    exit_code = 2

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


class InputError(FbError):
    """Bad input or usage. Exit code 2."""
    exit_code = 2


class RuleError(FbError):
    """A stock rule blocked the action. Exit code 1."""
    exit_code = 1
