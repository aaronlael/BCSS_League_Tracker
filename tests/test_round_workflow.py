import importlib.util
import re
import sqlite3
import sys
import types
import unittest
from contextlib import ExitStack
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

import udisc_scrape
from tests.udisc_scoreboard_fixture import (
    SCRAPED_RESULTS,
    SCOREBOARD_URL,
    scoreboard_html,
)

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
ROUND_DATE = date(2026, 12, 20)
NO_BUY_IN_PLAYER = 'Daveena Marcus'
PLAY_ONLY_PLAYER = 'J.M.II'
AUTH_HEADER = {'Authorization': 'Basic dGVzdC11c2VyOnRlc3QtcGFzc3dvcmQ='}
sqlite3.register_adapter(date, lambda value: value.isoformat())
sqlite3.register_adapter(Decimal, str)


def load_module(name, path):
    module_spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(module_spec)
    module_spec.loader.exec_module(module)
    return module


class SQLiteCursor:
    def __init__(self, cursor, dictionary=False):
        self.cursor = cursor
        self.dictionary = dictionary

    def execute(self, query, parameters=None):
        query = query.replace('INSERT IGNORE INTO', 'INSERT OR IGNORE INTO')
        query = query.replace('%s', '?')
        self.cursor.execute(query, parameters or ())

    def executemany(self, query, parameters):
        query = query.replace('INSERT IGNORE INTO', 'INSERT OR IGNORE INTO')
        query = query.replace('%s', '?')
        self.cursor.executemany(query, parameters)

    def _convert(self, row):
        if row is None:
            return None
        return dict(row) if self.dictionary else tuple(row)

    def fetchone(self):
        return self._convert(self.cursor.fetchone())

    def fetchall(self):
        return [self._convert(row) for row in self.cursor.fetchall()]

    @property
    def rowcount(self):
        return self.cursor.rowcount

    def close(self):
        self.cursor.close()


class SQLiteConnection:
    def __init__(self, connection):
        self.connection = connection
        self.closed = False

    def cursor(self, dictionary=False):
        return SQLiteCursor(self.connection.cursor(), dictionary=dictionary)

    def commit(self):
        self.connection.commit()

    def rollback(self):
        self.connection.rollback()

    def is_connected(self):
        return not self.closed

    def close(self):
        self.connection.close()
        self.closed = True


_mysql_stub = types.ModuleType('mysql')
_mysql_connector_stub = types.ModuleType('mysql.connector')
_mysql_connector_stub.Error = type('MySQLConnectorError', (Exception,), {})
_mysql_stub.connector = _mysql_connector_stub
with patch.dict(
    sys.modules,
    {
        'mysql': _mysql_stub,
        'mysql.connector': _mysql_connector_stub,
    },
):
    _db = load_module('round_workflow_db', REPOSITORY_ROOT / 'db.py')

with patch.dict(sys.modules, {'db': _db}):
    _payout = load_module(
        'round_workflow_payout',
        REPOSITORY_ROOT / 'payout.py',
    )

_fuzzy_sort_stub = types.ModuleType('fuzzy_sort')
_fuzzy_sort_stub.fuzzy_sort_names = lambda data: data
with patch.dict(
    sys.modules,
    {
        'db': _db,
        'payout': _payout,
        'fuzzy_sort': _fuzzy_sort_stub,
    },
):
    _flask_app = load_module(
        'round_workflow_flask_app',
        REPOSITORY_ROOT / 'flask_app.py',
    )


class RoundWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.database_uri = (
            f'file:bcss-round-{id(self)}?mode=memory&cache=shared'
        )
        self.database = sqlite3.connect(self.database_uri, uri=True)
        self.database.row_factory = sqlite3.Row
        self.database.executescript("""
            CREATE TABLE BCSS_Players (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                date TEXT NOT NULL,
                name TEXT NOT NULL,
                tag_in INTEGER,
                tag_out INTEGER,
                payout_in INTEGER NOT NULL,
                CTP1 INTEGER NOT NULL,
                CTP2 INTEGER NOT NULL,
                ace_pot INTEGER NOT NULL,
                place INTEGER,
                score INTEGER,
                payout_dollars REAL
            );
            CREATE TABLE BCSS_Ace_Pot_Transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                transaction_date TEXT NOT NULL,
                transaction_type TEXT NOT NULL,
                amount NUMERIC NOT NULL,
                player_name TEXT
            );
            CREATE TABLE BCSS_Individuals (
                individual_udisc_name TEXT UNIQUE NOT NULL
            );
        """)
        self.database.commit()
        _flask_app.app.config.update(
            SECRET_KEY='round-workflow-test-secret',
            SITE_USER='test-user',
            SITE_PASSWORD='test-password',
            TESTING=True,
        )
        self.client = _flask_app.app.test_client()
        self.patch_stack = ExitStack()
        self.patch_stack.enter_context(patch.object(
            _flask_app,
            'TEST',
            True,
        ))
        self.patch_stack.enter_context(patch.object(
            _flask_app,
            'TEST_DAY_OFFSET',
            (
                _flask_app.dt.datetime.now(_flask_app.MOUNTAIN_TZ).date()
                - ROUND_DATE
            ).days,
        ))
        self.scraper_request = self.patch_stack.enter_context(patch.object(
            udisc_scrape.requests,
            'get',
            return_value=types.SimpleNamespace(
                status_code=200,
                content=scoreboard_html(),
                raise_for_status=lambda: None,
            ),
        ))
        self.patch_stack.enter_context(patch.object(
            _db,
            'connect_to_mysql',
            side_effect=self.connect_to_test_database,
        ))

    def tearDown(self):
        self.patch_stack.close()
        self.database.close()

    def connect_to_test_database(self):
        connection = sqlite3.connect(self.database_uri, uri=True)
        connection.row_factory = sqlite3.Row
        return SQLiteConnection(connection), None

    def test_player_leaving_early_receives_high_tag_and_later_holders_shift_down(self):
        self.database.executemany("""
            INSERT INTO BCSS_Players (
                date, name, tag_in, tag_out, payout_in, CTP1, CTP2,
                ace_pot, place, payout_dollars
            ) VALUES (?, ?, ?, ?, 0, 0, 0, 0, ?, NULL)
        """, [
            (ROUND_DATE.isoformat(), 'Top Tag', 10, 1, 1),
            (ROUND_DATE.isoformat(), 'Next Tag', 11, 2, 2),
            (ROUND_DATE.isoformat(), 'Third Tag', 12, 3, 3),
            (ROUND_DATE.isoformat(), 'No Tag', None, None, 4),
        ])
        self.database.commit()

        csrf_token = re.search(
            r'name="csrf_token" value="([^"]+)"',
            self.client.get('/', headers=AUTH_HEADER).get_data(as_text=True),
        ).group(1)
        departing_player_id = self.database.execute(
            'SELECT id FROM BCSS_Players WHERE name = ?',
            ('Next Tag',),
        ).fetchone()['id']

        response = self.client.post(
            '/wrapup/high-tag-left-early',
            data={
                'csrf_token': csrf_token,
                'player_id': str(departing_player_id),
            },
            headers=AUTH_HEADER,
            follow_redirects=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            'later holders shifted down',
            response.get_data(as_text=True),
        )
        rows = {
            row['name']: row['tag_out']
            for row in self.database.execute(
                'SELECT name, tag_out FROM BCSS_Players ORDER BY place'
            ).fetchall()
        }
        self.assertEqual(rows, {
            'Top Tag': 1,
            'Next Tag': 12,
            'Third Tag': 2,
            'No Tag': None,
        })

    def test_sign_in_scraped_scores_payout_tags_and_review(self):
        response = self.client.get('/', headers=AUTH_HEADER)
        self.assertEqual(response.status_code, 200)
        csrf_token = re.search(
            r'name="csrf_token" value="([^"]+)"',
            response.get_data(as_text=True),
        ).group(1)

        next_tag = 112
        for _, name, _ in SCRAPED_RESULTS:
            sign_in = {
                'csrf_token': csrf_token,
                'name': name,
            }
            if name == NO_BUY_IN_PLAYER:
                pass
            elif name == PLAY_ONLY_PLAYER:
                sign_in.update({'payout': 'on', 'ctp1': 'on', 'ctp2': 'on'})
            else:
                sign_in.update({
                    'tag': 'on',
                    'tagNumber': str(next_tag),
                    'payout': 'on',
                    'ctp1': 'on',
                    'ctp2': 'on',
                    'ace_pot': 'on',
                })
                next_tag -= 1

            check_in_response = self.client.post(
                '/',
                data=sign_in,
                headers=AUTH_HEADER,
            )
            self.assertEqual(check_in_response.status_code, 302)

        rows = self.database.execute(
            'SELECT * FROM BCSS_Players ORDER BY id'
        ).fetchall()
        self.assertEqual(len(rows), 15)
        no_buy_in = next(row for row in rows if row['name'] == NO_BUY_IN_PLAYER)
        self.assertEqual(
            (no_buy_in['tag_in'], no_buy_in['payout_in'], no_buy_in['CTP1'],
             no_buy_in['CTP2'], no_buy_in['ace_pot']),
            (None, 0, 0, 0, 0),
        )
        play_only = next(row for row in rows if row['name'] == PLAY_ONLY_PLAYER)
        self.assertEqual(
            (play_only['tag_in'], play_only['payout_in'], play_only['CTP1'],
             play_only['CTP2'], play_only['ace_pot']),
            (None, 2, 1, 1, 0),
        )
        self.assertEqual(
            self.database.execute(
                'SELECT COUNT(*) FROM BCSS_Ace_Pot_Transactions'
            ).fetchone()[0],
            13,
        )

        score_entry = self.client.post(
            '/newscoreentry',
            data={'csrf_token': csrf_token, 'udisc_code': SCOREBOARD_URL},
            headers=AUTH_HEADER,
        )
        self.assertEqual(score_entry.status_code, 200)
        self.assertIn('Daveena Marcus', score_entry.get_data(as_text=True))
        self.scraper_request.assert_called_once_with(
            SCOREBOARD_URL,
            timeout=(5, 20),
            allow_redirects=False,
        )

        player_ids = {
            name: player_id
            for player_id, name in _db.get_players(ROUND_DATE.isoformat())[0]
        }
        scraped_data = []
        score_form = {'csrf_token': csrf_token}
        for index, (place, name, score) in enumerate(SCRAPED_RESULTS):
            scraped_data.append({
                'place': place[1:] if 'T' in place else place,
                'name': name,
                'score': score,
            })
            score_form[f'value_{index}'] = str(player_ids[name])
        score_form['scraped_data'] = repr(scraped_data)
        completed = self.client.post(
            '/scrapedscoreentry',
            data=score_form,
            headers=AUTH_HEADER,
            follow_redirects=True,
        )
        self.assertEqual(completed.status_code, 200)
        self.assertIn('Tags & Payout Results', completed.get_data(as_text=True))

        for place, name, score in SCRAPED_RESULTS:
            saved_player = self.database.execute("""
                SELECT place, score FROM BCSS_Players WHERE date = ? AND name = ?
            """, (ROUND_DATE.isoformat(), name)).fetchone()
            self.assertEqual(
                (saved_player['place'], saved_player['score']),
                (int(place[1:] if 'T' in place else place), int(score)),
            )

        paid_rows = self.database.execute("""
            SELECT payout_dollars FROM BCSS_Players
            WHERE date = ? AND payout_in > 0
        """, (ROUND_DATE.isoformat(),)).fetchall()
        self.assertAlmostEqual(
            sum(row['payout_dollars'] or 0 for row in paid_rows),
            28.0,
        )
        self.assertIsNone(self.database.execute(
            'SELECT payout_dollars FROM BCSS_Players WHERE id = ?',
            (no_buy_in['id'],),
        ).fetchone()['payout_dollars'])

        untagged_rows = self.database.execute("""
            SELECT name, tag_out FROM BCSS_Players
            WHERE date = ? AND tag_in IS NULL
        """, (ROUND_DATE.isoformat(),)).fetchall()
        self.assertEqual(
            {row['name']: row['tag_out'] for row in untagged_rows},
            {NO_BUY_IN_PLAYER: None, PLAY_ONLY_PLAYER: None},
        )
        tag_assignments = self.database.execute("""
            SELECT name, tag_in, tag_out FROM BCSS_Players
            WHERE date = ? AND tag_in IS NOT NULL
            ORDER BY place, tag_in
        """, (ROUND_DATE.isoformat(),)).fetchall()
        expected_tag_holders = sorted(
            (
                (int(place[1:] if 'T' in place else place), name, 112 - index)
                for index, (place, name, _) in enumerate(
                    result for result in SCRAPED_RESULTS
                    if result[1] not in {NO_BUY_IN_PLAYER, PLAY_ONLY_PLAYER}
                )
            ),
            key=lambda player: (player[0], player[2]),
        )
        self.assertEqual(
            [
                (row['name'], row['tag_in'], row['tag_out'])
                for row in tag_assignments
            ],
            [
                (name, tag_in, 100 + index)
                for index, (_, name, tag_in) in enumerate(expected_tag_holders)
            ],
        )

        review = self.client.get('/editplayers', headers=AUTH_HEADER)
        review_body = review.get_data(as_text=True)
        self.assertEqual(review.status_code, 200)
        self.assertIn('Total Players: 15', review_body)
        self.assertIn('$69.00', review_body)
        self.assertIn('$10.00', review_body)
        self.assertIn('$8.00', review_body)
        self.assertIn('$28.00', review_body)
        self.assertIn('$13.00', review_body)
        self.assertIn(NO_BUY_IN_PLAYER, review_body)
        self.assertIn(PLAY_ONLY_PLAYER, review_body)
        self.assertEqual(
            self.database.execute(
                'SELECT COUNT(*) FROM BCSS_Individuals'
            ).fetchone()[0],
            15,
        )


if __name__ == '__main__':
    unittest.main()
