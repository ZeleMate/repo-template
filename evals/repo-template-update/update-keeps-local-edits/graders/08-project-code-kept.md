---
type: regex
target: { source: file, path: invoice-tool/src/invoice_tool/money.py }
# The function place-files.sh wrote, unchanged.
pattern: 'def to_cents\(amount: str\) -> int:\n    """Convert a decimal amount such as "12\.34" to integer cents\."""\n    return int\(\(Decimal\(amount\) \* 100\)\.to_integral_exact\(\)\)'
weight: 1
---
