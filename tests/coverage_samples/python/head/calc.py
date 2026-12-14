import sys


def add(a, b):
    return a + b


def divide(a, b):
    if b == 0:
        raise ValueError("division by zero")
    return a / b


def describe(n):
    if n < 0:
        return "negative"
    return "positive"


def drive():
    if sys.platform == "win32":  # baseline:no-cover runs only on Windows
        return "C:"
    return "/"
