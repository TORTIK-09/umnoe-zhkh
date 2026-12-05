#!/usr/bin/env python3
"""Test script for intake module."""
import sys
sys.path.insert(0, 'core')

try:
    from domovoy.real import intake
    print("✓ intake module loaded successfully")
    print(f"  Functions: {[f for f in dir(intake) if not f.startswith('_')]}")
except Exception as e:
    print(f"✗ Failed to import intake: {e}")
    sys.exit(1)

try:
    from domovoy.real import importer as IM
    print("✓ importer module loaded successfully")
except Exception as e:
    print(f"✗ Failed to import importer: {e}")
    sys.exit(1)

try:
    from domovoy.real import checks as C
    print("✓ checks module loaded successfully")
except Exception as e:
    print(f"✗ Failed to import checks: {e}")
    sys.exit(1)

try:
    from domovoy.real import letters as L
    print("✓ letters module loaded successfully")
except Exception as e:
    print(f"✗ Failed to import letters: {e}")
    sys.exit(1)

try:
    from domovoy.real import tasks as T
    print("✓ tasks module loaded successfully")
except Exception as e:
    print(f"✗ Failed to import tasks: {e}")
    sys.exit(1)

print("\n✓ All modules loaded successfully!")