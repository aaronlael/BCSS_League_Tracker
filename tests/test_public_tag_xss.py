import datetime as dt
import importlib.util
import sys
import types
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from udisc_scrape import InvalidUDiscEventURL, validate_udisc_event_url


db_stub = types.ModuleType('db')
for function_name in (
    'add_player',
    'add_ctp',
    'get_ctp',
    'get_ctp_wrap',
    'get_players',
    'get_player_for_tag_on_date',
    'get_player_history',
    'get_player_most_recent_tag',
    'get_tag_history',
    'get_tag_holders',
    'update_player_place',
    'update_tag_out',
    'wrap_up',
    'get_players_detailed',
    'delete_player',
    'return_users_from_individuals',
    'get_player_stats_by_tag',
    'get_scoreboard_url',
    'get_todays_player_handicaps',
    'assign_high_tag_after_player_leaves',
    'get_tag_sale_years',
    'get_tag_sales',
    'add_tag_sale',
    'get_sticker_summary',
    'add_sticker_sale',
    'add_sticker_reimbursement',
    'get_ace_pot_summary',
    'add_ace_pot_transaction',
):
    setattr(db_stub, function_name, lambda *args, **kwargs: None)

db_stub.get_sticker_summary = lambda: (
    [],
    [],
    {
        'gross_sales': Decimal('0'),
        'recovery_collected': Decimal('0'),
        'net_proceeds': Decimal('0'),
        'reimbursed': Decimal('0'),
        'still_owed': Decimal('92'),
        'available_for_reimbursement': Decimal('0'),
    },
    None,
)

disc_choice_stub = types.ModuleType('disc_choice')
disc_choice_stub.punishment = lambda: None
fuzzy_sort_stub = types.ModuleType('fuzzy_sort')
fuzzy_sort_stub.fuzzy_sort_names = lambda *args, **kwargs: None
payout_stub = types.ModuleType('payout')
payout_stub.payout_manager = lambda *args, **kwargs: None
udisc_scrape_stub = types.ModuleType('udisc_scrape')
udisc_scrape_stub.InvalidUDiscEventURL = InvalidUDiscEventURL
udisc_scrape_stub.scrape_results_page = lambda *args, **kwargs: None
udisc_scrape_stub.validate_udisc_event_url = validate_udisc_event_url

with patch.dict(
    sys.modules,
    {
        'db': db_stub,
        'disc_choice': disc_choice_stub,
        'fuzzy_sort': fuzzy_sort_stub,
        'payout': payout_stub,
        'udisc_scrape': udisc_scrape_stub,
    },
):
    module_spec = importlib.util.spec_from_file_location(
        'flask_app_security_under_test',
        Path(__file__).resolve().parents[1] / 'flask_app.py',
    )
    flask_app = importlib.util.module_from_spec(module_spec)
    module_spec.loader.exec_module(flask_app)


class PublicTagHistorySecurityTests(unittest.TestCase):
    def setUp(self):
        flask_app.app.config.update(
            SECRET_KEY='test-secret',
            SITE_USER='test-user',
            SITE_PASSWORD='test-password',
        )

    def test_no_data_response_escapes_attacker_controlled_tag_and_year(self):
        client = flask_app.app.test_client()
        with patch.object(flask_app, 'get_player_stats_by_tag', return_value=([], None)):
            response = client.get(
                '/tags/2026%3Csvg%20onload%3Dalert(1)%3E/'
                '%3Cimg%20src%3Dx%20onerror%3Dalert(1)%3E'
            )

        body = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn('&lt;svg', body)
        self.assertIn('&lt;img', body)
        self.assertNotIn('<svg', body)
        self.assertNotIn('<img', body)

    def test_invalid_score_entry_url_is_rejected_before_database_access(self):
        client = flask_app.app.test_client()
        with client.session_transaction() as session:
            session['csrf_token'] = 'test-token'

        with patch.object(flask_app, 'get_players') as get_players:
            response = client.post(
                '/newscoreentry',
                data={
                    'csrf_token': 'test-token',
                    'udisc_code': 'http://127.0.0.1/events/Event123',
                },
                headers={'Authorization': 'Basic dGVzdC11c2VyOnRlc3QtcGFzc3dvcmQ='},
            )

        self.assertEqual(response.status_code, 302)
        self.assertIn('/newscoreentry', response.headers['Location'])
        get_players.assert_not_called()

    def test_authenticated_post_without_csrf_token_is_rejected(self):
        client = flask_app.app.test_client()
        with patch.object(flask_app, 'get_players') as get_players:
            response = client.post(
                '/newscoreentry',
                data={'udisc_code': 'https://udisc.com/events/Event123'},
                headers={'Authorization': 'Basic dGVzdC11c2VyOnRlc3QtcGFzc3dvcmQ='},
            )

        self.assertEqual(response.status_code, 400)
        get_players.assert_not_called()

    def test_authenticated_form_renders_session_csrf_token(self):
        client = flask_app.app.test_client()
        response = client.get(
            '/',
            headers={'Authorization': 'Basic dGVzdC11c2VyOnRlc3QtcGFzc3dvcmQ='},
        )

        self.assertEqual(response.status_code, 200)
        body = response.get_data(as_text=True)
        self.assertRegex(
            body,
            r'<input type="hidden" name="csrf_token" value="[A-Za-z0-9_-]{40,}">',
        )

    def test_tag_sales_requires_authentication_and_renders_yearly_form(self):
        client = flask_app.app.test_client()
        self.assertEqual(client.get('/tagsales').status_code, 401)

        with (
            patch.object(flask_app, 'get_tag_sale_years', return_value=([2027], None)),
            patch.object(
                flask_app,
                'get_tag_sales',
                return_value=([(dt.date(2027, 1, 2), 'League Player', 12)], None),
            ),
            patch.object(
                flask_app,
                'get_ace_pot_summary',
                return_value=(
                    Decimal('10.50'),
                    [(dt.date(2027, 1, 3), 'contribution', 1, 'League Player')],
                    None,
                ),
            ),
            patch.object(
                flask_app,
                'get_sticker_summary',
                return_value=(
                    [],
                    [],
                    {
                        'gross_sales': Decimal('0'),
                        'recovery_collected': Decimal('0'),
                        'net_proceeds': Decimal('0'),
                        'reimbursed': Decimal('0'),
                        'still_owed': Decimal('92'),
                        'available_for_reimbursement': Decimal('0'),
                    },
                    None,
                ),
            ),
        ):
            response = client.get(
                '/tagsales',
                headers={'Authorization': 'Basic dGVzdC11c2VyOnRlc3QtcGFzc3dvcmQ='},
            )

        body = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn('Tag Sales', body)
        self.assertIn('2027', body)
        self.assertIn('buyer_name', body)
        self.assertIn('tag_number', body)
        self.assertIn('League Player', body)
        self.assertIn('1 sold', body)
        self.assertIn('$10.00', body)
        self.assertIn('$10.50', body)
        self.assertIn('Sign-in contribution', body)

    def test_tag_sale_post_validates_fields_and_records_sale(self):
        client = flask_app.app.test_client()
        with client.session_transaction() as session:
            session['csrf_token'] = 'test-token'

        with (
            patch.object(flask_app, 'get_tag_sale_years', return_value=([2027], None)),
            patch.object(
                flask_app,
                'add_tag_sale',
                return_value=(True, None),
            ) as add_tag_sale,
        ):
            invalid_response = client.post(
                '/tagsales',
                data={
                    'csrf_token': 'test-token',
                    'year': '2027',
                    'sale_date': '2026-12-31',
                    'buyer_name': 'League Player',
                    'tag_number': '12',
                },
                headers={'Authorization': 'Basic dGVzdC11c2VyOnRlc3QtcGFzc3dvcmQ='},
            )
            add_tag_sale.assert_not_called()

            valid_response = client.post(
                '/tagsales',
                data={
                    'csrf_token': 'test-token',
                    'year': '2027',
                    'sale_date': '2027-01-02',
                    'buyer_name': ' League Player ',
                    'tag_number': '12',
                },
                headers={'Authorization': 'Basic dGVzdC11c2VyOnRlc3QtcGFzc3dvcmQ='},
            )

        self.assertEqual(invalid_response.status_code, 302)
        self.assertEqual(valid_response.status_code, 302)
        add_tag_sale.assert_called_once_with(
            2027,
            dt.date(2027, 1, 2),
            'League Player',
            12,
        )

    def test_sticker_sale_and_reimbursement_are_recorded_separately(self):
        client = flask_app.app.test_client()
        with client.session_transaction() as session:
            session['csrf_token'] = 'test-token'

        with (
            patch.object(flask_app, 'get_tag_sale_years', return_value=([2027], None)),
            patch.object(
                flask_app,
                'add_sticker_sale',
                return_value=(True, None),
            ) as add_sticker_sale,
            patch.object(
                flask_app,
                'add_sticker_reimbursement',
                return_value=(True, None),
            ) as add_sticker_reimbursement,
        ):
            sale_response = client.post(
                '/tagsales',
                data={
                    'csrf_token': 'test-token',
                    'year': '2027',
                    'action': 'sticker_sale',
                    'sticker_sale_date': '2027-01-02',
                    'sticker_buyer_name': 'League Player',
                    'sticker_quantity': '3',
                    'sticker_gross_amount': '8.00',
                },
                headers={'Authorization': 'Basic dGVzdC11c2VyOnRlc3QtcGFzc3dvcmQ='},
            )
            reimbursement_response = client.post(
                '/tagsales',
                data={
                    'csrf_token': 'test-token',
                    'year': '2027',
                    'action': 'sticker_reimbursement',
                    'sticker_reimbursement_date': '2027-01-03',
                    'sticker_reimbursement_amount': '20.00',
                    'sticker_paid_to': 'Myself',
                    'sticker_reimbursement_notes': 'Material payout',
                },
                headers={'Authorization': 'Basic dGVzdC11c2VyOnRlc3QtcGFzc3dvcmQ='},
            )

        self.assertEqual(sale_response.status_code, 302)
        self.assertEqual(reimbursement_response.status_code, 302)
        add_sticker_sale.assert_called_once_with(
            dt.date(2027, 1, 2),
            'League Player',
            3,
            Decimal('8.00'),
        )
        add_sticker_reimbursement.assert_called_once_with(
            dt.date(2027, 1, 3),
            Decimal('20.00'),
            'Myself',
            'Material payout',
        )

    def test_ace_pot_addition_and_cash_out_are_recorded(self):
        client = flask_app.app.test_client()
        with client.session_transaction() as session:
            session['csrf_token'] = 'test-token'

        with (
            patch.object(flask_app, 'get_tag_sale_years', return_value=([2027], None)),
            patch.object(
                flask_app,
                'add_ace_pot_transaction',
                return_value=(True, None),
            ) as add_transaction,
        ):
            addition_response = client.post(
                '/tagsales',
                data={
                    'csrf_token': 'test-token',
                    'year': '2027',
                    'action': 'ace_pot_add',
                    'amount': '5.25',
                    'player_name': 'Donor',
                },
                headers={'Authorization': 'Basic dGVzdC11c2VyOnRlc3QtcGFzc3dvcmQ='},
            )
            cash_out_response = client.post(
                '/tagsales',
                data={
                    'csrf_token': 'test-token',
                    'year': '2027',
                    'action': 'ace_pot_cash_out',
                    'amount': '6.00',
                    'player_name': 'Winner',
                },
                headers={'Authorization': 'Basic dGVzdC11c2VyOnRlc3QtcGFzc3dvcmQ='},
            )

        self.assertEqual(addition_response.status_code, 302)
        self.assertEqual(cash_out_response.status_code, 302)
        self.assertEqual(add_transaction.call_count, 2)
        self.assertEqual(
            add_transaction.call_args_list[0].args[1:],
            ('addition', Decimal('5.25'), 'Donor'),
        )
        self.assertEqual(
            add_transaction.call_args_list[1].args[1:],
            ('cash_out', Decimal('6.00'), 'Winner'),
        )

    def test_ace_pot_cash_out_requires_player_name(self):
        client = flask_app.app.test_client()
        with client.session_transaction() as session:
            session['csrf_token'] = 'test-token'

        with (
            patch.object(flask_app, 'get_tag_sale_years', return_value=([2027], None)),
            patch.object(flask_app, 'get_tag_sales', return_value=([], None)),
            patch.object(
                flask_app,
                'get_ace_pot_summary',
                return_value=(Decimal('0.00'), [], None),
            ),
            patch.object(flask_app, 'add_ace_pot_transaction') as add_transaction,
        ):
            response = client.post(
                '/tagsales',
                data={
                    'csrf_token': 'test-token',
                    'year': '2027',
                    'action': 'ace_pot_cash_out',
                    'amount': '1.00',
                    'player_name': ' ',
                },
                headers={'Authorization': 'Basic dGVzdC11c2VyOnRlc3QtcGFzc3dvcmQ='},
                follow_redirects=True,
            )

        self.assertEqual(response.status_code, 200)
        self.assertIn('Enter the player receiving the ace pot cash-out.', response.get_data(as_text=True))
        add_transaction.assert_not_called()

    def test_sign_in_rejects_tag_already_registered_today(self):
        client = flask_app.app.test_client()
        with client.session_transaction() as session:
            session['csrf_token'] = 'test-token'

        with (
            patch.object(
                flask_app,
                'get_player_for_tag_on_date',
                return_value=('Already Registered Player', None),
            ),
            patch.object(flask_app, 'add_player') as add_player,
        ):
            response = client.post(
                '/',
                data={
                    'csrf_token': 'test-token',
                    'name': 'New Player',
                    'tag': 'on',
                    'tagNumber': '42',
                },
                headers={'Authorization': 'Basic dGVzdC11c2VyOnRlc3QtcGFzc3dvcmQ='},
                follow_redirects=True,
            )

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            'Tag 42 is already registered to Already Registered Player.',
            response.get_data(as_text=True),
        )
        add_player.assert_not_called()

    def test_public_ctp_post_without_csrf_token_is_rejected(self):
        client = flask_app.app.test_client()
        with patch.object(flask_app, 'add_ctp') as add_ctp:
            response = client.post('/ctp/1', data={'new_name': 'Player'})

        self.assertEqual(response.status_code, 400)
        add_ctp.assert_not_called()

    def test_edit_players_shows_cash_summary_without_combining_ctp_thresholds(self):
        client = flask_app.app.test_client()
        players = (
            [{'CTP1': 1, 'CTP2': 0, 'payout_in': 2, 'ace_pot': 1}]
            + [{'CTP1': 1, 'CTP2': 0, 'payout_in': 0, 'ace_pot': 0}] * 5
            + [{'CTP1': 0, 'CTP2': 1, 'payout_in': 0, 'ace_pot': 0}] * 5
        )

        with patch.object(flask_app, 'get_players_detailed', return_value=(players, None)):
            response = client.get(
                '/editplayers',
                headers={'Authorization': 'Basic dGVzdC11c2VyOnRlc3QtcGFzc3dvcmQ='},
            )

        body = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn('Total Players: 11', body)
        self.assertIn('CTP 1', body)
        self.assertIn('Flex CTP', body)
        self.assertIn('Pay for Play', body)
        self.assertIn('Ace Pot', body)
        self.assertIn('$6.00', body)
        self.assertIn('$5.00', body)
        self.assertIn('$0.00', body)
        self.assertIn('$1.00', body)
        self.assertIn('$2.00', body)
        self.assertIn('$14.00', body)

    def test_thirteen_dollars_in_each_ctp_allocates_six_dollars_to_flex(self):
        players = (
            [{'CTP1': 1, 'CTP2': 1}] * 13
        )

        summary = flask_app.summarize_player_cash(players)

        self.assertEqual(summary['ctp1'], 10)
        self.assertEqual(summary['ctp2'], 10)
        self.assertEqual(summary['flex'], 6)
        self.assertEqual(summary['total'], 26)

    def test_ctp_cash_at_ten_dollars_has_no_flex_allocation(self):
        players = (
            [{'CTP1': 1, 'CTP2': 0}] * 5
            + [{'CTP1': 0, 'CTP2': 1}] * 5
        )

        summary = flask_app.summarize_player_cash(players)

        self.assertEqual(summary['flex'], 0)
        self.assertEqual(summary['total'], 10)


if __name__ == '__main__':
    unittest.main()
