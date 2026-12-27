import re
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit

from bs4 import BeautifulSoup
import requests


class InvalidUDiscEventURL(ValueError):
    pass


def validate_udisc_event_url(url: str | None) -> str:
    if not isinstance(url, str):
        raise InvalidUDiscEventURL('Enter a valid UDisc event URL.')

    try:
        parsed = urlsplit(url.strip())
        port = parsed.port
        query_items = parse_qsl(parsed.query, keep_blank_values=True, strict_parsing=True)
    except ValueError as exc:
        raise InvalidUDiscEventURL('Enter a valid UDisc event URL.') from exc

    path_parts = parsed.path.strip('/').split('/')
    has_leaderboard_path = len(path_parts) == 3 and path_parts[2] == 'leaderboard'
    has_event_path = len(path_parts) == 2
    query_values = dict(query_items)
    valid_leaderboard_query = (
        not query_items
        or (
            len(query_values) == len(query_items)
            and set(query_values) in ({'view'}, {'round', 'view'})
            and query_values.get('view') == 'scores'
            and (
                'round' not in query_values
                or re.fullmatch(r'[0-9]+', query_values['round'])
            )
        )
    )
    if (
        parsed.scheme != 'https'
        or parsed.hostname != 'udisc.com'
        or parsed.username is not None
        or parsed.password is not None
        or port not in (None, 443)
        or not (has_event_path or has_leaderboard_path)
        or path_parts[0] != 'events'
        or not path_parts[1]
        or re.fullmatch(r'[A-Za-z0-9-]+', path_parts[1]) is None
        or parsed.fragment
        or (has_leaderboard_path and not valid_leaderboard_query)
    ):
        raise InvalidUDiscEventURL('Enter a valid UDisc event URL.')

    event_url = f'https://udisc.com/events/{path_parts[1]}'
    if not has_leaderboard_path:
        return event_url

    leaderboard_url = f'{event_url}/leaderboard'
    if query_items:
        leaderboard_url = f'{leaderboard_url}?{urlencode(query_items)}'
    return leaderboard_url


def scrape_results_page(url_code: str) -> list:
    event_url = validate_udisc_event_url(url_code)
    visited_urls = {event_url}
    redirects_followed = 0
    while True:
        r = requests.get(
            event_url,
            timeout=(5, 20),
            allow_redirects=False,
        )
        if not 300 <= r.status_code < 400:
            break

        if redirects_followed == 5:
            raise requests.exceptions.HTTPError(
                'Too many UDisc event URL redirects.',
                response=r,
            )
        location = r.headers.get('Location')
        try:
            redirected_url = validate_udisc_event_url(urljoin(event_url, location))
        except (InvalidUDiscEventURL, TypeError, ValueError) as exc:
            raise requests.exceptions.HTTPError(
                'UDisc event URL redirected to an invalid URL; redirects are not followed.',
                response=r,
            ) from exc
        if redirected_url in visited_urls:
            raise requests.exceptions.HTTPError(
                'UDisc event URL redirect loop detected.',
                response=r,
            )
        visited_urls.add(redirected_url)
        event_url = redirected_url
        redirects_followed += 1

    r.raise_for_status()
    soup = BeautifulSoup(r.content, 'html.parser')
    s = soup.find('div', class_="w-full min-w-0 overflow-x-auto overflow-y-hidden rounded-lg")
    table = s.find('table')

    data = []
    for row in table.find_all('tr'):
        row_data = []
        for cell in row.find_all('td'):
            row_data.append(cell.text.strip())
        data.append(row_data)
    player_out = []
    for player in data:
        if len(player) > 0:
            if player[3] != "":
                player_out.append((player[0], player[1], player[-1]))
            else:
                player_out.append(("666", player[1], "666"))
    return player_out