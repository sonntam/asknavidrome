"""Regression tests for the diagnostics web pages.

The tests cover the web ui that is available when level 3 debugging is
enabled:

* every page shows a navigation bar to switch between the other pages
* every page shows a subtitle describing the contents of the page
* the tracks are listed in play order with a numeric order counter

Run from the repository root with the dependencies from
``skill/requirements-full.txt`` installed:

    python3 tests/test_debug_pages.py
"""

import logging
import os
import sys
import types

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'skill'))

# The TLS verification imports of flask_ask_sdk are not used by these tests and
# fail to load on some systems, so they are stubbed out.
for name in ('certvalidator', 'certvalidator.errors', 'certvalidator.context',
             'certvalidator.validate', 'oscrypto', 'oscrypto.asymmetric', 'oscrypto.util'):
    stub = types.ModuleType(name)
    stub.__path__ = []
    stub.__getattr__ = lambda attr: type(attr, (), {})
    sys.modules[name] = stub

for key, value in {
        'NAVI_SKILL_ID': 'amzn1.ask.skill.test', 'NAVI_SONG_COUNT': '10',
        'NAVI_URL': 'http://localhost', 'NAVI_USER': 'user', 'NAVI_PASS': 'pass',
        'NAVI_PORT': '4533', 'NAVI_API_PATH': '/rest', 'NAVI_API_VER': '1.16.1',
        'NAVI_DEBUG': '3'}.items():
    os.environ[key] = value

import asknavidrome.subsonic_api as api


class StubConnection:
    """A media server connection that does not need a media server"""

    def __init__(self, *args, **kwargs):
        pass

    def ping(self):
        return True


# The skill is given a stub connection so that the tests do not need a media server
api.SubsonicConnection = StubConnection

import app
from asknavidrome.track import Track

# The console output is turned down to keep the test output readable
for handler in logging.getLogger().handlers:
    handler.setLevel(logging.WARNING)

client = app.app.test_client()

NAV_LINKS = ['/queue', '/history', '/buffer']

SUBTITLES = {'/queue': 'in the order they will play',
             '/history': 'in the order they were played',
             '/buffer': 'in the order they will be queued'}


def fill_queue():
    """Fill the media queue with a known set of tracks"""

    app.play_queue.clear()

    for number in range(1, 5):
        app.play_queue.add_track(Track(id=f's{number}', title=f'Title {number}', artist='X',
                                       album='The Album', year=2001, genre='Rock',
                                       duration=200, bitrate=320, uri=f'http://media.example/s{number}'))


def play_through_queue():
    """Play three of the four queued tracks"""

    fill_queue()
    app.play_queue.get_next_track()  # play s1
    app.play_queue.get_next_track()  # play s2, s1 goes to the history
    app.play_queue.get_next_track()  # play s3, s2 goes to the history


def test_navigation_bar():
    """Every page has a navigation bar that switches to the other pages"""

    for page in NAV_LINKS:
        html = client.get(page).data.decode()

        for link in NAV_LINKS:
            assert f'href="{link}"' in html, f'{page} has no link to {link}'

        assert f'class="nav-link active" href="{page}"' in html, f'{page} is not marked as the current page'

    print('ok: the navigation bar links to every page')


def test_page_subtitles():
    """Every page shows a subtitle describing the contents of the page"""

    for page, subtitle in SUBTITLES.items():
        html = client.get(page).data.decode()

        assert subtitle in html, f'{page} has no subtitle describing the page'

    print('ok: every page shows a subtitle')


def test_play_order_counter():
    """The tracks on the queue page are listed in play order with an order counter"""

    fill_queue()
    html = client.get('/queue').data.decode()

    assert '<th>Order</th>' in html, 'the queue page has no order column'
    assert 'order: [[0, \'asc\']]' in html, 'the queue page is not sorted by the order column'

    positions = [html.index(f'>{number}</td>') for number in range(1, 5)]
    assert positions == sorted(positions), 'the queue page does not count the tracks in play order'

    print('ok: the tracks are listed in play order with an order counter')


def test_play_order_matches_the_queue():
    """The order counter on the queue page reflects the order the tracks play in"""

    fill_queue()
    html = client.get('/queue').data.decode()

    positions = [html.index(f'>{number}</td>') for number in range(1, 5)]
    track_ids = [html.index(f'<td>s{number}</td>') for number in range(1, 5)]

    for number, position in enumerate(positions):
        assert position < track_ids[number], f'track s{number + 1} does not have order {number + 1}'

    print('ok: the order counter reflects the play order of the queue')


def test_history_and_buffer_order():
    """The history and buffer pages count the tracks in the order they were and will be played"""

    play_through_queue()
    history = client.get('/history').data.decode()
    buffer_page = client.get('/buffer').data.decode()

    # s1 was played first and s2 second, so s1 comes first on the history page
    assert history.index('<td>s1</td>') < history.index('<td>s2</td>'), 'the history is not in the order the tracks were played'
    assert history.index('>1</td>') < history.index('>2</td>'), 'the history does not count the tracks in play order'
    assert '>3</td>' not in history, 'the history shows more tracks than it contains'

    # only s4 is left to play and it is the first track of the buffer
    assert '>1</td>' in buffer_page and '<td>s4</td>' in buffer_page, 'the buffer does not count the tracks in play order'
    assert '>2</td>' not in buffer_page, 'the buffer shows more tracks than it contains'

    print('ok: the history and buffer are in play order')


if __name__ == '__main__':
    test_navigation_bar()
    test_page_subtitles()
    test_play_order_counter()
    test_play_order_matches_the_queue()
    test_history_and_buffer_order()

    print('ALL DEBUG PAGE TESTS PASSED')
