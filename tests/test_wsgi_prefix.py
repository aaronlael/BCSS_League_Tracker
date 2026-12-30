import unittest
from pathlib import Path

from flask import Flask, render_template


class WSGIPrefixTemplateTests(unittest.TestCase):
    def setUp(self):
        self.app = Flask(
            'bcss_template_prefix_test',
            template_folder=str(Path(__file__).resolve().parents[1] / 'templates'),
        )
        routes = {
            'inputUser': '/',
            'scraped_score_entry': '/scrapedscoreentry',
            'new_score_entry': '/newscoreentry',
            'place_entry': '/scoreentry',
            'day_of_review': '/editplayers',
            'wrap_up_view': '/wrapup',
            'ctp_wrap_up': '/ctpwrap',
            'tag_summary': '/tagsummary',
            'tag_sales': '/tagsales',
            'display_handicaps': '/handicaps/today',
            'autocomplete': '/individuals/autocomplete',
            'player_most_recent_tag': '/individuals/tag',
            'ctp_entry': '/ctp/<ctp>',
            'tag_summary_player': '/tagsummary/player/<player>',
            'tag_summary_tag': '/tagsummary/tag/<tag>',
        }
        for endpoint, rule in routes.items():
            self.app.add_url_rule(rule, endpoint=endpoint, view_func=lambda: '')

        @self.app.context_processor
        def provide_csrf_token():
            return {'csrf_token': lambda: 'test-token'}

    def render_bcss_template(self, template_name, **context):
        with self.app.test_request_context(
            '/',
            environ_overrides={'SCRIPT_NAME': '/bcss'},
        ):
            return render_template(template_name, **context)

    def test_navigation_and_ajax_urls_include_bcss_prefix(self):
        navigation = self.render_bcss_template('base.html')
        self.assertIn('href="/bcss/newscoreentry"', navigation)
        self.assertIn('href="/bcss/scoreentry"', navigation)
        self.assertIn('href="/bcss/handicaps/today"', navigation)

        sign_in = self.render_bcss_template('input.html')
        self.assertIn('"/bcss/individuals/tag"', sign_in)
        self.assertIn('"/bcss/individuals/autocomplete"', sign_in)

        tag_sales = self.render_bcss_template(
            'tag_sales.html',
            years=[],
            selected_year=2026,
            default_sale_date='2026-01-01',
            sales=[],
            total=0,
            ace_pot_balance=0,
            ace_pot_transactions=[],
            sticker_sales=[],
            sticker_reimbursements=[],
            sticker_summary={
                'gross_sales': 0,
                'recovery_collected': 0,
                'net_proceeds': 0,
                'reimbursed': 0,
                'still_owed': 92,
                'available_for_reimbursement': 0,
            },
            combined_sales_pot=0,
            net_shared_sales_pot=0,
        )
        self.assertIn('"/bcss/individuals/autocomplete"', tag_sales)

    def test_ctp_and_tag_links_include_bcss_prefix(self):
        ctp_links = self.render_bcss_template('ctpstub.html')
        self.assertIn('href="/bcss/ctp/1"', ctp_links)
        self.assertIn('src="/bcss/static/ctp1.jpg"', ctp_links)

        tag_links = self.render_bcss_template(
            'tagsummary.html',
            data=[{'name': 'Ada Lovelace', 'tag': 12, 'date': '2026-01-01'}],
        )
        self.assertIn('href="/bcss/tagsummary/player/Ada_Lovelace"', tag_links)
        self.assertIn('href="/bcss/tagsummary/tag/12"', tag_links)

    def test_auto_score_review_renders_mobile_match_controls(self):
        page = self.render_bcss_template(
            'new_entry.html',
            data={
                'participants': [
                    {'id': 42, 'name': 'Ada Lovelace'},
                    {'id': 84, 'name': 'Grace Hopper'},
                ],
                'scraped_data': [
                    {'place': 1, 'name': 'Ada L.'},
                    {'place': 2, 'name': 'Grace Hopper'},
                ],
            },
        )

        self.assertIn('class="match-table', page)
        self.assertIn('class="drop-target', page)
        self.assertIn('value="84"', page)
        self.assertIn('grid-template-columns: 3rem minmax(0, 1fr)', page)
        self.assertNotIn('overflow-x-auto', page)


if __name__ == '__main__':
    unittest.main()
