"""Regression tests for the media request and discovery debug logging.

The tests cover the debug output that shows which media the user requested and
which media the skill discovered on the media server:

* every play intent logs the media slots that the user filled in
* the media server searches log the media that was discovered

Run from the repository root with the dependencies from
``skill/requirements-full.txt`` installed:

    python3 tests/test_media_logging.py
"""

import json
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
        'NAVI_DEBUG': '1'}.items():
    os.environ[key] = value

import asknavidrome.subsonic_api as api


class StubConnection:
    """A media server connection that serves a small fixed library"""

    SONGS = ['s1', 's2', 's3', 's4', 's5', 's6']

    def __init__(self, *args, **kwargs):
        pass

    def ping(self):
        return True

    def get_playlists(self):
        return []

    def scrobble(self, *args, **kwargs):
        pass

    def search_artist(self, term):
        return [{'id': 'a1', 'name': term}]

    def albums_by_artist(self, artist_id):
        return [{'id': 'al1', 'name': 'The Album'}]

    def search_album(self, term):
        return [{'id': 'al1', 'name': 'The Album'}]

    def search_song(self, term):
        return [{'id': 's1', 'title': 'The Song', 'artist': 'X', 'artistId': 'a1'}]

    def search_playlist(self, term):
        return 'p1'

    def build_song_list_from_albums(self, albums, count):
        return self.SONGS

    def build_song_list_from_playlist(self, playlist_id):
        return self.SONGS

    def build_song_list_from_genre(self, genre, count):
        return self.SONGS

    def build_random_song_list(self, count):
        return self.SONGS

    def build_song_list_from_favourites(self):
        return self.SONGS

    def get_song_details(self, song_id):
        return {'song': {'id': song_id, 'title': song_id, 'artist': 'X', 'artistId': 'a1',
                         'album': 'The Album', 'albumId': 'al1', 'track': 1, 'year': 2001,
                         'genre': 'Rock', 'duration': 200, 'bitRate': 320}}

    def get_song_uri(self, song_id):
        return 'http://media.example/' + song_id

    def __getattr__(self, name):
        return lambda *args, **kwargs: None


class StubApi:
    """A Subsonic API that returns a small fixed set of search results"""

    def __init__(self, *args, **kwargs):
        pass

    def search3(self, term):
        return {'searchResult3': {'artist': [{'id': 'a1', 'name': 'X'}],
                                  'album': [{'id': 'al1', 'name': 'The Album', 'artist': 'X'}],
                                  'song': [{'id': 's1', 'title': 'The Song', 'artist': 'X'}]}}

    def getPlaylists(self):
        return {'playlists': {'playlist': [{'id': 'p1', 'name': 'Party Mix'}]}}

    def getPlaylist(self, playlist_id):
        return {'playlist': {'name': 'Party Mix', 'entry': [{'id': 's1'}, {'id': 's2'}]}}

    def getSongsByGenre(self, genre, count):
        return {'songsByGenre': {'song': [{'id': 's1'}, {'id': 's2'}]}}


class LogCapture(logging.Handler):
    """A logging handler that records the formatted log messages"""

    def __init__(self):
        super().__init__()
        self.messages = []

    def emit(self, record):
        self.messages.append(record.getMessage())


capture = LogCapture()
logging.getLogger().addHandler(capture)

# The skill is given a stub connection so that the tests do not need a media
# server, the real connection class is kept for the discovery tests.
SubsonicConnection = api.SubsonicConnection
api.SubsonicConnection = StubConnection

import app
from ask_sdk_core.serialize import DefaultSerializer
from ask_sdk_model import RequestEnvelope

# The debug log level is switched on without the request and response
# interceptors and the console output is turned down to keep the test output
# readable, the captured messages are asserted below
logging.getLogger().setLevel(logging.DEBUG)

for handler in logging.getLogger().handlers:
    if handler is not capture:
        handler.setLevel(logging.WARNING)

skill = app.sb.create()
APPLICATION_ID = 'amzn1.ask.skill.test'


def invoke(request, session=False):
    """Send a request to the skill and return the response envelope"""

    envelope = {
        'version': '1.0',
        'context': {'System': {
            'application': {'applicationId': APPLICATION_ID}, 'user': {'userId': 'amzn1.ask.account.test'},
            'device': {'deviceId': 'd', 'supportedInterfaces': {'AudioPlayer': {}}}}},
        'request': dict({'requestId': 'r-1', 'timestamp': '2026-12-22T12:00:00Z', 'locale': 'en-US'}, **request),
    }

    if session:
        envelope['session'] = {'new': True, 'sessionId': 's-1',
                               'application': {'applicationId': APPLICATION_ID},
                               'user': {'userId': 'amzn1.ask.account.test'}, 'attributes': {}}

    request_envelope = DefaultSerializer().deserialize(payload=json.dumps(envelope), obj_type=RequestEnvelope)

    return skill.invoke(request_envelope, None)


def intent(name, slots):
    """Send an IntentRequest with the given slots to the skill"""

    slot_dict = {slot: {'name': slot, 'value': value, 'slotValue': {'type': 'Simple', 'value': value}}
                 for slot, value in slots.items()}

    return invoke({'type': 'IntentRequest', 'intent': {'name': name, 'slots': slot_dict}}, session=True)


def discovered_connection():
    """A media server connection that serves a small fixed set of results"""

    connection = SubsonicConnection('http://localhost', 'user', 'pass', 4533, '/rest', '1.16.1')
    connection.conn = StubApi()

    return connection


def test_requested_media_is_logged():
    """Every play intent logs the media that the user requested"""

    requests = [('NaviSonicPlayMusicByArtist', {'artist': 'X'},
                 ['Requested artist: X']),
                ('NaviSonicPlayAlbumByArtist', {'album': 'The Album', 'artist': 'X'},
                 ['Requested album: The Album', 'Requested artist: X']),
                ('NaviSonicPlaySongByArtist', {'song': 'The Song', 'artist': 'X'},
                 ['Requested song: The Song', 'Requested artist: X']),
                ('NaviSonicPlayPlaylist', {'playlist': 'Party'},
                 ['Requested playlist: Party']),
                ('NaviSonicPlayMusicByGenre', {'genre': 'Rock'},
                 ['Requested genre: Rock'])]

    for name, slots, expected in requests:
        capture.messages.clear()
        intent(name, slots)

        for message in expected:
            assert message in capture.messages, f'{name} did not log: {message}'

    print('ok: the requested media is logged')


def test_discovered_media_is_logged():
    """The searches log the media that was discovered on the media server"""

    connection = discovered_connection()

    searches = [('search_song', ('The Song',),
                 'Discovered song: The Song by: X (id: s1)'),
                ('search_album', ('The Album',),
                 'Discovered album: The Album by: X (id: al1)'),
                ('search_artist', ('X',),
                 'Discovered artist: X (id: a1)'),
                ('search_playlist', ('Party',),
                 'Discovered playlist: Party Mix (id: p1)'),
                ('build_song_list_from_genre', ('Rock', 10),
                 'Discovered 2 songs for the genre: Rock'),
                ('build_song_list_from_playlist', ('p1',),
                 'Discovered 2 songs on the playlist: Party Mix')]

    for name, args, expected in searches:
        capture.messages.clear()
        getattr(connection, name)(*args)

        assert expected in capture.messages, f'{name} did not log: {expected}'

    print('ok: the discovered media is logged')


if __name__ == '__main__':
    test_requested_media_is_logged()
    test_discovered_media_is_logged()

    print('ALL MEDIA LOGGING TESTS PASSED')
