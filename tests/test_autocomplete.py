import datetime as dt
import unittest

from sqlalchemy import create_engine

import db
from bcss_models import Base, Individual, Player


class AutocompleteDatabaseTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine('sqlite://')
        Base.metadata.create_all(self.engine)
        self.original_engine = db.engine
        db.engine = self.engine
        db.SessionLocal.configure(bind=self.engine)
        with db.session_scope() as session:
            session.add_all([
                Individual(individual_udisc_name='Recent Player'),
                Individual(individual_udisc_name='Older Player'),
                Individual(individual_udisc_name='Never Played'),
                Player(
                    date=dt.date(2026, 11, 9),
                    name='Recent Player',
                    tag_in=42,
                    tag_out=42,
                    payout_in=0,
                    CTP1=0,
                    CTP2=0,
                    ace_pot=0,
                ),
                Player(
                    date=dt.date(2025, 11, 9),
                    name='Older Player',
                    tag_in=41,
                    tag_out=41,
                    payout_in=0,
                    CTP1=0,
                    CTP2=0,
                    ace_pot=0,
                ),
            ])

    def tearDown(self):
        db.engine = self.original_engine
        db.SessionLocal.configure(bind=None)

    def test_player_names_are_ordered_by_latest_activity(self):
        names, error = db.return_users_from_individuals()

        self.assertIsNone(error)
        self.assertEqual(names, ['Recent Player', 'Older Player', 'Never Played'])

    def test_latest_tag_lookup_uses_players_most_recent_tag_out(self):
        tag, error = db.get_player_most_recent_tag('Recent Player')

        self.assertIsNone(error)
        self.assertEqual(tag, 42)

    def test_round_tag_lookup_uses_date_and_tag_number(self):
        name, error = db.get_player_for_tag_on_date('2026-11-09', '42')

        self.assertIsNone(error)
        self.assertEqual(name, 'Recent Player')

    def test_tag_holder_query_includes_record_id_required_by_selector(self):
        holders, error = db.get_tag_holders()

        self.assertIsNone(error)
        self.assertEqual(holders, [('Recent Player', 42, dt.date(2026, 11, 9))])


if __name__ == '__main__':
    unittest.main()
