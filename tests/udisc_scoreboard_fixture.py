from html import escape


SCOREBOARD_URL = (
    'https://udisc.com/events/'
    'breaking-chains-sober-sundays-sober-sundays-travel-round-at-roots-scdbnL/'
    'leaderboard?view=scores'
)
SCRAPED_RESULTS = [
    ('1', 'Brian "Nigel" Hansen', '50'),
    ('2', 'Mike Mills', '51'),
    ('3', 'Rob Peterson', '54'),
    ('4', 'Bryce Roseborough', '55'),
    ('T5', 'Matt Milliman', '56'),
    ('T5', 'Branson Mortensen', '56'),
    ('T7', 'Aaron Lael', '58'),
    ('T7', 'Rick McCleery', '58'),
    ('9', 'Trenton Powell', '59'),
    ('T10', 'Skyler Kunz', '61'),
    ('T10', 'Braden Cloward', '61'),
    ('12', 'Mike Dougherty', '64'),
    ('13', 'J.M.II', '65'),
    ('14', 'Chase Cloward', '68'),
    ('15', 'Daveena Marcus', '80'),
]


def scoreboard_html():
    rows = []
    for place, name, score in SCRAPED_RESULTS:
        cells = [
            place,
            escape(name),
            '-4',
            *(['3'] * 18),
            '214',
            score,
        ]
        rows.append(
            '<tr>' + ''.join(f'<td>{cell}</td>' for cell in cells) + '</tr>'
        )

    return (
        '<div class="w-full min-w-0 overflow-x-auto '
        'overflow-y-hidden rounded-lg"><table><tbody>'
        + ''.join(rows)
        + '</tbody></table></div>'
    ).encode()
