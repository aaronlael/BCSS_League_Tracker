import unittest
from decimal import Decimal

from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

import db
from bcss_models import AcePotTransaction, Base, Player


class AcePotDatabaseTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine('sqlite://')
        Base.metadata.create_all(self.engine)
        self.original_engine = db.engine
        db.engine = self.engine
        db.SessionLocal.configure(bind=self.engine)
        self.session = sessionmaker(bind=self.engine)()

    def tearDown(self):
        self.session.close()
        db.engine = self.original_engine
        db.SessionLocal.configure(bind=None)

    def test_checked_sign_in_records_contribution_in_same_transaction(self):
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
        self.assertEqual(self.session.scalar(select(Player).limit(1)).name, 'League Player')
        transaction = self.session.scalar(select(AcePotTransaction).limit(1))
        self.assertEqual(transaction.transaction_type, 'contribution')
        self.assertEqual(transaction.amount, Decimal('1.00'))

    def test_cash_out_cannot_exceed_current_balance(self):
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
        self.assertIsNone(self.session.scalar(select(AcePotTransaction).limit(1)))


if __name__ == '__main__':
    unittest.main()
