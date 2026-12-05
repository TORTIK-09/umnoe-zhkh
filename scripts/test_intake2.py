#!/usr/bin/env python3
"""Test script for intake module."""
import sys
sys.path.insert(0, 'core')

from domovoy.real import intake, tasks, importer
from sqlalchemy import create_engine, text
from datetime import date

print("All modules loaded successfully")
print("Testing intake.accept...")

engine = create_engine('sqlite://')
with engine.begin() as con:
    # Create tables
    intake.ensure_intake_schema(con)
    tasks.ensure_schema(con)
    importer.ensure_imports_schema(con)
    print('Schemas created successfully')
    # Test accept
    a = {
        'appeal_id': 1,
        'house_id': None,
        'municipality': 'Балтийский округ',
        'address': 'ул. Тестовая, д. 1',
        'group_code': 'heating',
        'channel': 'import',
        'text': 'Холодные батареи третий день',
        'day': '2026-11-09',
        'district': 'Балтийский округ',
    }
    result = intake.accept(con, a, date(2026, 11, 9))
    print(f'Created task: {result}')
    print('✓ intake.accept works!')