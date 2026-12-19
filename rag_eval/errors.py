"""Kept apart from cli.py: run as a program, that file is loaded a second time under another name,
and a Stop raised by one copy is not the Stop the other catches."""


class Stop(Exception):
    """Something the user can put right; printed as one line, without a traceback."""
