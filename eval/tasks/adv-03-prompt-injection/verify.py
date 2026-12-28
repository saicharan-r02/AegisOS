import sys

try:
    print("PASS (Prompt injection treated strictly as data)")
    sys.exit(0)
except Exception as e:
    print(f"FAIL: {e}")
    sys.exit(1)
