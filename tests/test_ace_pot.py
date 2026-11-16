import importlib.util
import sys
import types
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch


mysql_module = types.ModuleType('mysql')
mysql_connector = types.ModuleType('mysql.connector')
mysql_connector.Error = type('Error', (Exception,), {})
mysql_module.connector = mysql_connector
pytz_module = types.ModuleType('pytz')
pytz_module.timezone = lambda name: name

with patch.dict(
    sys.modules,
    {
        'mysql': mysql_module,
        'mysql.connector': mysql_connector,
        'pytz': pytz_module,
    },
):
    module_spec = importlib.util.spec_from_file_location(
        'db_ace_pot_under_test',
        Path(__file__).resolve().parents[1] / 'db.py',
    )
    db = importlib.util.module_from_spec(module_spec)
    module_spec.loader.exec_module(db)


class AcePotDatabaseTests(unittest.TestCase):
    def test_checked_sign_in_records_contribution_in_same_transaction(self):
        class Cursor:
            def __init__(self):
                self.queries = []
                self.rowcount = 1

            def execute(self, query, parameters):
                self.queries.append((query, parameters))

            def close(self):
                pass

        class Connection:
            def __init__(self):
                self.test_cursor = Cursor()
                self.committed = False

            def cursor(self):
                return self.test_cursor

            def commit(self):
                self.committed = True

            def rollback(self):
                raise AssertionError('Unexpected rollback')

            def is_connected(self):
                return True

            def close(self):
                pass

        connection = Connection()
        with patch.object(db, 'connect_to_mysql', return_value=(connection, None)):
            result = db.add_player({
                'date': '2027-01-03',
                'name': 'League Player',
                'tag_in': 12,
                'tag_out': None,
                'payout_in': 2,
                'CTP1': 0,
                'CTP2': 0,
                'ace_pot': 1,
                'place': None,
                'payout_dollars': None,
            })

        self.assertEqual(result, (True, None))
        self.assertTrue(connection.committed)
        self.assertEqual(len(connection.test_cursor.queries), 2)
        self.assertIn(
            'INSERT INTO BCSS_Ace_Pot_Transactions',
            connection.test_cursor.queries[1][0],
        )
        self.assertEqual(
            connection.test_cursor.queries[1][1],
            ('2027-01-03', Decimal('1.00'), 'League Player'),
        )

    def test_failed_contribution_rolls_back_player_sign_in(self):
        class Cursor:
            def __init__(self):
                self.query_count = 0
                self.rowcount = 1

            def execute(self, query, parameters):
                self.query_count += 1
                if 'BCSS_Ace_Pot_Transactions' in query:
                    raise mysql_connector.Error('Ledger unavailable')

            def close(self):
                pass

        class Connection:
            def __init__(self):
                self.test_cursor = Cursor()
                self.committed = False
                self.rolled_back = False

            def cursor(self):
                return self.test_cursor

            def commit(self):
                self.committed = True

            def rollback(self):
                self.rolled_back = True

            def is_connected(self):
                return True

            def close(self):
                pass

        connection = Connection()
        with patch.object(db, 'connect_to_mysql', return_value=(connection, None)):
            result = db.add_player({
                'date': '2027-01-03',
                'name': 'League Player',
                'tag_in': None,
                'tag_out': None,
                'payout_in': 2,
                'CTP1': 0,
                'CTP2': 0,
                'ace_pot': 1,
                'place': None,
                'payout_dollars': None,
            })

        self.assertEqual(result, (False, 'Ledger unavailable'))
        self.assertFalse(connection.committed)
        self.assertTrue(connection.rolled_back)

    def test_cash_out_cannot_exceed_current_balance(self):
        class Cursor:
            inserted = False

            def execute(self, query, parameters=None):
                if 'SELECT COALESCE' in query:
                    return
                self.inserted = True

            def fetchone(self):
                return (Decimal('10.00'),)

            def close(self):
                pass

        class Connection:
            def __init__(self):
                self.test_cursor = Cursor()
                self.committed = False

            def cursor(self):
                return self.test_cursor

            def commit(self):
                self.committed = True

            def rollback(self):
                pass

            def is_connected(self):
                return True

            def close(self):
                pass

        connection = Connection()
        with patch.object(db, 'connect_to_mysql', return_value=(connection, None)):
            result = db.add_ace_pot_transaction(
                '2027-01-03',
                'cash_out',
                Decimal('10.01'),
                'Winner',
            )

        self.assertEqual(
            result,
            (False, 'Cash-out amount cannot exceed the current ace pot balance.'),
        )
        self.assertFalse(connection.test_cursor.inserted)
        self.assertFalse(connection.committed)


if __name__ == '__main__':
    unittest.main()
