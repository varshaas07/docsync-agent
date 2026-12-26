def add(a, b, rounding=None):
    """Add two numbers, optionally rounding the result."""
    total = a + b
    return round(total, rounding) if rounding is not None else total

def subtract(a, b):
    """Subtract b from a."""
    return a - b

class Calculator:
    """A tiny calculator."""
    def __init__(self, precision=2):
        self.precision = precision
