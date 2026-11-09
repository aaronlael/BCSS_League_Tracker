import ast
import datetime as dt
import hmac
import secrets
from auth import requires_auth
from db import add_player, add_ctp, get_ctp, get_ctp_wrap, get_players, get_player_for_tag_on_date, get_player_history, get_player_most_recent_tag, get_tag_history, get_tag_holders, update_player_place, update_tag_out, wrap_up, get_players_detailed, delete_player, return_users_from_individuals, get_player_stats_by_tag, get_scoreboard_url, get_todays_player_handicaps
from disc_choice import punishment
from flask import (
    Flask,
    abort,
    flash,
    jsonify,
    render_template,
    render_template_string,
    request,
    redirect,
    session,
    url_for,
)
from tag_history import analyze_tag_data
from fuzzy_sort import fuzzy_sort_names
import os
import pytz
from payout import payout_manager
from udisc_scrape import (
    InvalidUDiscEventURL,
    scrape_results_page,
    validate_udisc_event_url,
)

app = Flask(__name__)
app.secret_key = os.getenv("secret_key")
USERNAME =os.getenv("site_user")
PASSWORD = os.getenv("site_pw")
cookie_secure = os.environ.get('COOKIE_SECURE', 'true').strip().casefold()
if cookie_secure not in {'true', 'false'}:
    raise RuntimeError('COOKIE_SECURE must be set to "true" or "false".')
app.config.update(
    PERMANENT_SESSION_LIFETIME=dt.timedelta(hours=3),
    SESSION_COOKIE_NAME='bcss_session',
    SESSION_COOKIE_PATH='/',
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE='Lax',
    SESSION_COOKIE_SECURE=cookie_secure == 'true',
    SESSION_REFRESH_EACH_REQUEST=False,
    SITE_USER=USERNAME,
    SITE_PASSWORD=PASSWORD,
)


@app.context_processor
def provide_csrf_token():
    def get_csrf_token():
        token = session.get("csrf_token")
        if token is None:
            token = secrets.token_urlsafe(32)
            session["csrf_token"] = token
        return token

    return {"csrf_token": get_csrf_token}


@app.before_request
def validate_csrf_token():
    if request.method == "POST":
        expected_token = session.get("csrf_token")
        submitted_token = request.form.get("csrf_token")
        if (
            not isinstance(expected_token, str)
            or not isinstance(submitted_token, str)
            or not hmac.compare_digest(expected_token, submitted_token)
        ):
            abort(400, description="CSRF token missing or invalid.")


TEST = False
TEST_DAY_OFFSET = 4
tz =pytz.timezone('America/Denver')

MOUNTAIN_TZ = pytz.timezone('America/Denver')

@app.route('/', methods=["GET", "POST"])
@requires_auth
def inputUser():
    if request.method == "POST":
        if TEST:
            dt_val = (dt.datetime.now(MOUNTAIN_TZ)-dt.timedelta(days=TEST_DAY_OFFSET)).strftime("%Y-%m-%d")
        else:
            dt_val = dt.datetime.now(MOUNTAIN_TZ).strftime("%Y-%m-%d")
        name = request.form.get("name")  # Get data from the form
        tag = request.form.get("tag")
        if tag:
            tag_number = request.form.get("tagNumber")
        else:
            tag_number = None
        if tag_number:
            registered_player, lookup_error = get_player_for_tag_on_date(
                dt_val, tag_number
            )
            if lookup_error:
                flash(f"Could not verify tag {tag_number}: {lookup_error}", "error")
                return redirect(url_for("inputUser"))
            if registered_player:
                flash(
                    f"Tag {tag_number} is already registered to "
                    f"{registered_player}.",
                    "error",
                )
                return redirect(url_for("inputUser"))
        payout = request.form.get("payout") is not None #check if box is checked
        ctp1 = request.form.get("ctp1") is not None
        ctp2 = request.form.get("ctp2") is not None
        ace_pot = request.form.get("ace_pot") is not None
        player = {
            "date": dt_val,
            "name": name,
            "tag_in": tag_number if tag_number else None,
            "tag_out": None,
            "payout_in": 2 if payout else 0,
            "CTP1": 1 if ctp1 else 0,
            "CTP2": 1 if ctp2 else 0,
            "ace_pot": 1 if ace_pot else 0,
            "place": None,
            "payout_dollars": None
        }
        p = add_player(player)
        if p[0]:
            flash(f"you've entered for {name} successfully")
        else:
            flash(p[1])
        return redirect(url_for("inputUser"))

    else:
        return render_template("input.html")


@app.route('/newscoreentry', methods=["GET", "POST"])
@requires_auth
def new_score_entry():
    global TEST, TEST_DAY_OFFSET
    if request.method == "POST":
        udisc_code = request.form.get("udisc_code")
        try:
            udisc_code = validate_udisc_event_url(udisc_code)
        except InvalidUDiscEventURL:
            flash(
                "Invalid UDisc event URL. Enter a URL like "
                "https://udisc.com/events/event-name/leaderboard?round=1&view=scores"
            )
            return redirect(url_for("new_score_entry"))
        # participants from entry form today
        dt_val = dt.datetime.now(MOUNTAIN_TZ).strftime("%Y-%m-%d")
        # previous day
        if TEST:
            dt_val = (dt.datetime.now(MOUNTAIN_TZ)-dt.timedelta(days=TEST_DAY_OFFSET)).strftime("%Y-%m-%d")
        participants = []
        results = get_players(dt_val)
        if results[0]:
            for result in results[0]:
                player = {
                    "id" : result[0],
                    "name" : result[1],
                    "place" : None
                    }
                participants.append(player)
        # Udisc Results today
        scraped_results = scrape_results_page(udisc_code)
        scraped_data = []
        for sr in scraped_results:
            if "T" in sr[0]:
                player = {
                "name" : sr[1],
                "place" : sr[0][1:],
                "score" : sr[2]
                }
            else:
                player = {
                    "name" : sr[1],
                    "place" : sr[0],
                    "score" : sr[2]
                    }
            scraped_data.append(player)
        # fuzzy sort logic

        data = {
            'participants' : participants,
            'scraped_data' : scraped_data
            }
        sorted_data = fuzzy_sort_names(data)
        return render_template("new_entry.html", data=sorted_data)

    else:
        dt_val = dt.datetime.now(MOUNTAIN_TZ).strftime("%Y-%m-%d")
        url, error = get_scoreboard_url(dt_val)
        if error:
            flash(error)
        data = {'url': url }
        return render_template("autoscore.html", data=data)

@app.route('/scrapedscoreentry', methods=["POST"])
@requires_auth
def scraped_score_entry():
    global TEST, TEST_DAY_OFFSET
    # participants from entry form today
    participants = []
    dt_val = dt.datetime.now(MOUNTAIN_TZ).strftime("%Y-%m-%d")
    if TEST:
        dt_val = (dt.datetime.now(MOUNTAIN_TZ)-dt.timedelta(days=TEST_DAY_OFFSET)).strftime("%Y-%m-%d")
    results = get_players(dt_val)
    if results[0]:
        for result in results[0]:
            player = {
                "id" : result[0],
                "name" : result[1],
                "place" : None
                }
            participants.append(player)
    updated_data = []
    scraped_data = ast.literal_eval(request.form.get("scraped_data"))
    for i in range(len(participants)):
        new_value = request.form.get(f"value_{i}")
        participant = list(filter(lambda participant: str(participant['id']) == str(new_value), participants))[0]
        participant['name'] = scraped_data[i]['name']
        participant['place'] = scraped_data[i]['place']
        participant['score'] = scraped_data[i]['score']
        updated_data.append(participant)
    upd = update_player_place(updated_data)
    if upd[0]:
        upd_tag = update_tag_out(dt_val)
        if not upd_tag[0]:
            return upd_tag[1]
    pay = payout_manager(dt_val)
    if not pay[0]:
        return pay[1]
    return redirect(url_for("wrap_up_view"))


@app.route('/scoreentry', methods=["GET", "POST"])
@requires_auth
def place_entry():
    data = []
    results = get_players(dt.datetime.now(MOUNTAIN_TZ).strftime("%Y-%m-%d"))
    if results[0]:
        for result in results[0]:
            player = {
                "id" : result[0],
                "name" : result[1],
                "place" : None
                }
            data.append(player)

    if request.method == "POST":
        updated_data = []
        for item in data:
            new_value = request.form.get(f"value_{item['id']}")
            try:
                item["place"] = int(new_value) if new_value is not None else item["value"]
            except ValueError:
                print(f"Invalid input for item {item['id']}")
            updated_data.append(item)
        data = updated_data
        upd = update_player_place(data)
        if upd[0]:
            upd_tag = update_tag_out(dt.datetime.now(MOUNTAIN_TZ).strftime("%Y-%m-%d"))
            if not upd_tag[0]:
                return upd_tag[1]
        pay = payout_manager(dt.datetime.now(MOUNTAIN_TZ).strftime("%Y-%m-%d"))
        if not pay[0]:
            return pay[1]

        return redirect(url_for("wrap_up_view"))
    else:
        return render_template("entry.html", data=data)


@app.route('/wrapup', methods=["GET"])
@requires_auth
def wrap_up_view():
    global TEST, TEST_DAY_OFFSET
    # add logic to retrieve users and get payout data
    dt_val = dt.datetime.now(MOUNTAIN_TZ).strftime("%Y-%m-%d")
    if TEST:
        dt_val = (dt.datetime.now(MOUNTAIN_TZ)-dt.timedelta(days=TEST_DAY_OFFSET)).strftime("%Y-%m-%d")
    data, err = wrap_up(dt_val)
    if data:
        return render_template("postround.html", data=data)
    else:
        if err:
            return err
        else:
            return "maybe trying checking in some players first?"


@app.route('/ctp/<ctp>', methods=["GET", "POST"])
def ctp_entry(ctp):
    if request.method == "POST":
        name = request.form.get("new_name")
        ctp_update, error = add_ctp(name, ctp, dt.datetime.now(MOUNTAIN_TZ).strftime("%Y-%m-%d"))
        if error:
            return error
        else:
            flash(f"you've updated ctp {ctp} to {name} successfully")
            return redirect(url_for("ctp_entry", ctp=ctp))
    else:
        try:
            ctp = int(ctp)
        except ValueError:
            return "Nope."
        if ctp < 1 or ctp > 18:
            return "Also Nope."
        current_ctp, error = get_ctp(dt.datetime.now(MOUNTAIN_TZ).strftime("%Y-%m-%d"), ctp)
        if error:
            return error
        else:
            try:
                ctp_holder = current_ctp[0][0]
                ctp_holder_idx = current_ctp[0][1]
            except IndexError:
                ctp_holder = "Open"
                ctp_holder_idx = ""
            data = [{"ctp": ctp, "name" : ctp_holder, "id" : ctp_holder_idx}]
            return render_template("ctp.html", data=data)



@app.route('/ctpwrap', methods=["GET"])
@requires_auth
def ctp_wrap_up():
    today = dt.datetime.now(MOUNTAIN_TZ).strftime("%Y-%m-%d")
    ctp_data, error = get_ctp_wrap(today)
    if error:
        return error
    else:
        data_list = []
        for record in ctp_data:
            data_list.append({"name": record[1], "player": record[0]})
        return render_template("ctpwrap.html", data=data_list)

@app.route('/ctpstub', methods=["GET"])
def ctp_stub():
    return render_template("ctpstub.html")


@app.route('/tagsummary', methods=["GET"])
@requires_auth
def tag_summary():
    tag_data, error = get_tag_holders()
    if error:
        return error
    else:
        tag_view_data = []
        for td in tag_data:
            tag_view_data.append({"name" : td[0], "tag" : td[1], "date" : td[2]})
        return render_template("tagsummary.html", data=tag_view_data)


@app.route('/tagsummary/player/<player>', methods=["GET"])
@requires_auth
def tag_summary_player(player):
    player = player.replace("_", " ")
    tag_data, error = get_player_history(player)
    if error:
        return error
    else:
        tag_view_data = []
        for td in tag_data:
            tag_view_data.append({"name" : td[0], "tag" : td[1], "date" : td[2]})
        return render_template("history.html", data=tag_view_data)


@app.route('/tagsummary/tag/<tag>', methods=["GET"])
@requires_auth
def tag_summary_tag(tag):
    tag_data, error = get_tag_history(tag)
    if error:
        return error
    else:
        tag_view_data = []
        for td in tag_data:
            tag_view_data.append({"name" : td[0], "tag" : td[1], "date" : td[2]})
        return render_template("history.html", data=tag_view_data)


@app.route('/editplayers', methods=["GET"])
@requires_auth
def day_of_review():
    if TEST:
        dt_val = (dt.datetime.now(MOUNTAIN_TZ)-dt.timedelta(days=TEST_DAY_OFFSET)).strftime("%Y-%m-%d")
    else:
        dt_val = dt.datetime.now(MOUNTAIN_TZ).strftime("%Y-%m-%d")
    players, error = get_players_detailed(dt_val)
    if error:
        return error
    else:
        return render_template('edit_players.html', data=players)



@app.route('/delete_player/<id>', methods=["POST"])
@requires_auth
def delete_registered_player(id):
    player_name = request.form.get("name")
    if player_name:
        delete_player(id)
        flash(f"Player {player_name} has been deleted!")
    else:
        flash(f"You passed a null player, oopsie!")
    return redirect(url_for("day_of_review"))


@app.route('/tags/<year>/<tag>', methods=["GET"])
def detailed_tag_data(year: str, tag: str):
    data = get_player_stats_by_tag(year, tag)
    stats = analyze_tag_data(data)
    if not stats:
        return render_template_string(
            '<h1>No data found for Tag {{ tag }} in {{ year }}.</h1>',
            tag=tag,
            year=year,
        )

    return render_template(
        'dashboard.html',
        stats=stats,
        tag_num=tag,
        year=year
    )

@app.route('/handicaps/today')
def display_handicaps():
    # Call the imported function directly
    players, error = get_todays_player_handicaps()

    if error:
        return jsonify({"error": error}), 500

    processed_handicaps = []

    for player in players:
        raw_diff = player['adjusted_score']
        distance_feet = 0

        # Logic: 1-10 is 1ft each; 11+ is 3ft each
        if raw_diff > 0:
            distance_feet = raw_diff


        processed_handicaps.append({
            "name": player['name'],
            "score_diff": raw_diff,
            "handicap": f"{distance_feet} ft"
        })

    return render_template('handicaps.html', players=processed_handicaps)



@app.route('/individuals/autocomplete', methods=['GET'])
def autocomplete():
    search_term = request.args.get('term', '').casefold()

    user_list, error = return_users_from_individuals()
    if error:
        return jsonify({"error": error}), 500

    suggestions = [user for user in user_list if search_term in user.casefold()]

    return jsonify(suggestions)


@app.route('/individuals/tag', methods=['GET'])
def player_most_recent_tag():
    player_name = request.args.get('name', '').strip()
    if not player_name:
        return jsonify({"error": "A player name is required."}), 400

    tag, error = get_player_most_recent_tag(player_name)
    if error:
        return jsonify({"error": str(error)}), 500

    return jsonify({"tag": tag})


@app.route('/punishment', methods=['GET'])
def chooser():
    return jsonify(punishment())
