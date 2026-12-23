# Breaking Chains Sober Sundays League Tracker

A Flask app for tracking the Breaking Chains Sober Sundays disc golf league. It supports player sign-in, score entry, bag-tag tracking, league payouts, closest-to-pin entries, and player history.

## Features

- Register players and their payout, ace-pot, and CTP participation.
- Import round results from a UDisc event or enter placements manually.
- Calculate payouts and update bag-tag holders from round results.
- Review current tags, tag history, round results, CTPs, and handicaps.
- Suggest known player names during sign-in and fill in their latest recorded tag.
- Record $10 tag sales by season, with buyer autocomplete, tag numbers, and annual totals.
- Review the daily cash summary for pay-for-play, CTP, ace-pot, and flex CTP contributions.
- Keep player and round data in the league's MySQL database.
- Scrape upcoming UDisc league events and update their scoreboard URLs.

## Project layout

```text
.
├── static/              # Images and other static assets
├── templates/           # Flask/Jinja templates
├── tests/               # Unit tests
├── cron_scrap_job.py    # Sync upcoming UDisc events to MySQL
├── db.py                # MySQL queries and persistence
├── flask_app.py         # Flask application and routes
├── payout.py            # League payout calculations
├── run_scraper.sh       # Scheduled-task entry point for the scraper
└── requirements.txt     # Python dependencies
```

## Requirements

- Python 3.10 (the deployed PythonAnywhere runtime)
- A reachable MySQL database with the BCSS league tables
- Chrome/Chromium and a compatible Selenium WebDriver to run the UDisc schedule scraper

## Configuration

Copy `.env.example` to `.env` and fill in the values for your environment. The Flask app uses `secret_key`, `site_user`, and `site_pw` for its Flask secret key and HTTP Basic Auth. After a successful Basic Auth check, the app remembers the browser in a signed, HTTP-only `bcss_session` cookie for a fixed three hours. The cookie name is separate from the Putting League app's session cookie. All form submissions use session-bound CSRF tokens, including the public CTP form. Database access uses `host`, `user`, `password`, and `database`.

The scraper loads the same `.env` file from the directory containing `cron_scrap_job.py`. Keep real credentials only in `.env`; Git ignores it. Never commit credentials or paste them into source files. Keep `COOKIE_SECURE=true` for HTTPS deployments; set it to `false` only for local development over plain HTTP.

## Local development

1. Create and activate a virtual environment.
2. Install dependencies:

   ```bash
   python -m pip install -r requirements.txt
   ```

3. Copy `.env.example` to `.env`, enter local credentials, and ensure the configured MySQL database is reachable.
4. Start the development server:

   ```bash
   flask --app flask_app run --debug
   ```

5. For local HTTP development, set `COOKIE_SECURE=false` in `.env`. Open <http://127.0.0.1:5000/> and enter the configured Basic Auth credentials.

The development server is for local use only. Use the existing WSGI configuration for deployment.

## Tests

Run the unit tests with the standard library:

```bash
python -m unittest discover -s tests -v
```

The tests cover payout totals and ties, tag-holder selection, autocomplete/tag lookup queries, tag and ace-pot access/validation, and CSRF rejection. Database calls are stubbed; running the tests does not require the league database.

### League utility tables

Before deploying the tag sales page and ace pot tracker, create their MySQL tables in the configured league database:

```sql
CREATE TABLE BCSS_Tag_Sales (
    id INT NOT NULL AUTO_INCREMENT,
    season_year SMALLINT UNSIGNED NOT NULL,
    sale_date DATE NOT NULL,
    buyer_name VARCHAR(255) NOT NULL,
    tag_number INT UNSIGNED NOT NULL,
    PRIMARY KEY (id),
    UNIQUE KEY uq_bcss_tag_sales_season_tag (season_year, tag_number),
    KEY idx_bcss_tag_sales_season_date (season_year, sale_date, id)
);

CREATE TABLE BCSS_Ace_Pot_Transactions (
    id INT NOT NULL AUTO_INCREMENT,
    transaction_date DATE NOT NULL,
    transaction_type ENUM('contribution', 'addition', 'cash_out') NOT NULL,
    amount DECIMAL(10, 2) NOT NULL,
    player_name VARCHAR(255),
    PRIMARY KEY (id),
    KEY idx_bcss_ace_pot_date (transaction_date, id)
);
```

Tag sales are tracked independently for each season, starting in 2027. The page lists seasons from 2027 onward and the total is calculated at $10 per recorded tag.

The ace pot carries forward between years. Each successful sign-in with Ace Pot checked adds a $1 contribution atomically with the player entry. Manual additions and cash-outs are recorded in the transaction table; cash-outs require a player name and cannot exceed the current balance. If there is already money in the ace pot when enabling tracking, record its opening balance using the Add to the pot form.

## Deploying on PythonAnywhere

This app shares the existing PythonAnywhere deployment with the Putting League app. Putting League is served at `/`, BCSS at `/bcss`, and Medication Tracker at `/medication`. Keep the existing web app and update its WSGI routes and static-file mappings accordingly.

1. Back up the current code and WSGI configuration.
2. Pull this repository into the existing BCSS app directory.
3. Install dependencies into the Python 3.10 environment used by the web app. Since packages are shared with the other app, review dependency changes before installing:

   ```bash
   python3.10 -m pip install --user -r requirements.txt
   ```

4. Keep the BCSS `.env` alongside `flask_app.py`, with the keys listed in `.env.example`. The existing WSGI configuration must load those values before importing the app.
5. Map `/static/` to Putting League's `static/`, `/bcss/static/` to BCSS's `static/`, and `/medication/static/` to Putting League's `static/`, then reload the web app.
6. Confirm Putting League, BCSS, and Medication Tracker load at `/`, `/bcss`, and `/medication`, respectively. Review the PythonAnywhere error log if the reload fails.

### Scheduled UDisc scraper

Configure the PythonAnywhere scheduled task to run `run_scraper.sh` from this repository. It invokes the scraper from the script's own directory, so the task does not depend on its starting directory. The scraper reads the same private `.env` file and writes upcoming event dates and scoreboard URLs to MySQL.

The scraper requires a working Chrome/Chromium and Selenium WebDriver installation. Verify those are available in the scheduled-task environment before enabling it.

## Roadmap

- Season reset and league setup.
- Bag-tag activity history endpoints for QR codes.
- Season points for round finishers.
- Additional player management and UDisc name-matching improvements.
- Ace-pot tracking and payout workflow.
