# BCSS League Tracker

Flask app for the Breaking Chains Sober Sundays disc golf league. Tracks player sign-ins, scores, bag tags, payouts, CTPs, ace-pot activity, tag sales, and round history. It also imports UDisc results and syncs upcoming event scoreboards.

## Requirements

- Python 3.10
- MySQL database with the BCSS league tables
- Chrome/Chromium and Selenium WebDriver for the UDisc scraper

## Setup

Create and activate a virtual environment, install dependencies, and configure `.env`:

```bash
python -m pip install -r requirements.txt
```

Copy `.env.example` to `.env`. Set `secret_key`, `site_user`, `site_pw`, `host`, `user`, `password`, and `database`. Keep credentials private; `.env` is ignored by Git. Set `COOKIE_SECURE=false` only for local HTTP development; use `true` for HTTPS.

Run locally:

```bash
flask --app flask_app run --debug
```

Visit <http://127.0.0.1:5000/> and sign in with the configured Basic Auth credentials. The app uses a signed, HTTP-only `bcss_session` cookie with a three-hour lifetime and session-bound CSRF protection. Use the existing WSGI configuration for deployment.

## Tests

```bash
python -m unittest discover -s tests -v
```

The round workflow test uses a mocked UDisc scoreboard and an isolated in-memory SQLite database; other database calls are stubbed, so a live league database is not required.

## Database setup

Create these utility tables in the configured MySQL database before using tag sales or the ace-pot tracker:

```sql
CREATE TABLE BCSS_Tag_Sales (
    id INT NOT NULL AUTO_INCREMENT PRIMARY KEY,
    season_year SMALLINT UNSIGNED NOT NULL,
    sale_date DATE NOT NULL,
    buyer_name VARCHAR(255) NOT NULL,
    tag_number INT UNSIGNED NOT NULL,
    UNIQUE KEY uq_bcss_tag_sales_season_tag (season_year, tag_number),
    KEY idx_bcss_tag_sales_season_date (season_year, sale_date, id)
);

CREATE TABLE BCSS_Ace_Pot_Transactions (
    id INT NOT NULL AUTO_INCREMENT PRIMARY KEY,
    transaction_date DATE NOT NULL,
    transaction_type ENUM('contribution', 'addition', 'cash_out') NOT NULL,
    amount DECIMAL(10, 2) NOT NULL,
    player_name VARCHAR(255),
    KEY idx_bcss_ace_pot_date (transaction_date, id)
);

CREATE TABLE BCSS_Sticker_Sales (
    id INT NOT NULL AUTO_INCREMENT PRIMARY KEY,
    sale_date DATE NOT NULL,
    buyer_name VARCHAR(255),
    quantity INT UNSIGNED NOT NULL,
    gross_amount DECIMAL(10, 2) NOT NULL,
    material_recovery_amount DECIMAL(10, 2) NOT NULL,
    net_proceeds DECIMAL(10, 2) NOT NULL,
    KEY idx_bcss_sticker_sales_date (sale_date, id)
);

CREATE TABLE BCSS_Sticker_Reimbursements (
    id INT NOT NULL AUTO_INCREMENT PRIMARY KEY,
    reimbursement_date DATE NOT NULL,
    amount DECIMAL(10, 2) NOT NULL,
    paid_to VARCHAR(255) NOT NULL,
    notes VARCHAR(255),
    KEY idx_bcss_sticker_reimbursements_date (reimbursement_date, id)
);
```

Tag sales are tracked by season (2027 onward) at $10 per tag. The ace pot carries over between years: checked sign-ins contribute $1, while manual additions and named cash-outs are recorded as transactions. Cash-outs cannot exceed the current balance; record any existing balance as an opening addition.

Sticker sales record the actual gross amount entered for the sale. Up to $1 per sale is reserved toward the $92 material cost, and a separate reimbursement record marks when that collected recovery is paid back to the owner.

## PythonAnywhere deployment

BCSS shares a PythonAnywhere deployment with the Putting League app. The shared WSGI adapter serves Putting League at `/`, BCSS at `/bcss`, and Medication Tracker at `/medication`. BCSS templates generate links with Flask `url_for()` so they include the `/bcss` prefix.

Back up the app and WSGI configuration before updating. Install dependencies in the web app's Python 3.10 environment (review changes first because packages are shared):

```bash
python3.10 -m pip install --user -r requirements.txt
```

Keep `.env` beside `flask_app.py`, and ensure WSGI loads its values before importing the app. In PythonAnywhere static files, map `/static/` to Putting League's `static/`, `/bcss/static/` to BCSS's `static/`, and `/medication/static/` to Putting League's `static/`. Reload the web app and confirm Putting League, BCSS, and Medication Tracker work at their respective paths.

### UDisc scheduled task

Schedule `run_scraper.sh`. It runs from its own directory, reads the same `.env`, and updates upcoming event dates and scoreboard URLs in MySQL. Ensure Chrome/Chromium and Selenium WebDriver are available in the scheduled-task environment.
