"""Regression tests for the playing modes of the skill.

The tests cover the contract that the playing modes keep their state when a
new selection of music is started:

* randomised play order and repeating of the queue survive a new playlist,
  album, artist or genre and keep working on the new selection
* single track repeating is switched off by a new selection but is kept when
  a single song is played
* the current track is repeated by queueing it again from the
  PlaybackNearlyFinished request, as the AudioPlayer interface does not allow
  a Play directive in the response to PlaybackFinished

Run from the repository root with the dependencies from
``skill/requirements-full.txt`` installed:

    python3 tests/test_playing_modes.py
"""

import json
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
        'NAVI_DEBUG': '0'}.items():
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


api.SubsonicConnection = StubConnection

import app
from ask_sdk_core.serialize import DefaultSerializer
from ask_sdk_model import RequestEnvelope
from asknavidrome.track import Track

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


def audio_player(event, token='t1'):
    """Send an AudioPlayer event to the skill"""

    return invoke({'type': 'AudioPlayer.' + event, 'token': token, 'offsetInMilliseconds': 1000})


def audio_player_directives(response):
    """Return the AudioPlayer directives of a response"""

    return [directive.to_dict() for directive in (response.response.directives or [])
            if 'AudioPlayer' in directive.to_dict().get('object_type', '')]


def fresh_queue(song_ids):
    """Replace the play queue with a fresh queue containing the given songs"""

    app.play_queue = app.manager.MediaQueue()

    for song_id in song_ids:
        app.play_queue.add_track(Track(id=song_id, title=song_id, artist='X', uri='http://media.example/' + song_id))

    app.play_queue.sync()

    return app.play_queue


def test_modes_survive_new_selections():
    """Randomised play order and queue repeating survive a new selection"""

    selections = [('NaviSonicPlayMusicByArtist', {'artist': 'X'}),
                  ('NaviSonicPlayAlbumByArtist', {'album': 'The Album'}),
                  ('NaviSonicPlayPlaylist', {'playlist': 'Party'}),
                  ('NaviSonicPlayMusicByGenre', {'genre': 'Rock'}),
                  ('NaviSonicPlayMusicRandom', {}),
                  ('NaviSonicPlayFavouriteSongs', {})]

    for name, slots in selections:
        play_queue = fresh_queue(StubConnection.SONGS)
        play_queue.set_shuffle_enabled(True)
        play_queue.set_loop_queue(True)
        play_queue.set_loop_track(True)

        intent(name, slots)

        assert play_queue.get_shuffle_enabled(), f'{name} lost randomised play order'
        assert play_queue.get_loop_queue(), f'{name} lost queue repeating'
        assert not play_queue.get_loop_track(), f'{name} kept single track repeating'

    print('ok: new selections keep randomised play order and queue repeating')


def test_single_song_keeps_all_modes():
    """Playing a single song keeps every playing mode"""

    for name, slots in [('NaviSonicPlaySongByArtist', {'song': 'The Song'}),
                        ('NaviSonicPlaySongByArtist', {'song': 'The Song', 'artist': 'X'})]:
        play_queue = fresh_queue(StubConnection.SONGS)
        play_queue.set_shuffle_enabled(True)
        play_queue.set_loop_queue(True)
        play_queue.set_loop_track(True)

        intent(name, slots)

        assert play_queue.get_shuffle_enabled(), f'{name} lost randomised play order'
        assert play_queue.get_loop_queue(), f'{name} lost queue repeating'
        assert play_queue.get_loop_track(), f'{name} lost single track repeating'

    print('ok: a single song keeps every playing mode')


def test_shuffle_randomises_new_queues():
    """Randomised play order keeps applying to newly loaded songs"""

    orders = set()

    for _ in range(3):
        play_queue = fresh_queue([])
        play_queue.set_shuffle_enabled(True)
        intent('NaviSonicPlayPlaylist', {'playlist': 'Party'})
        orders.add(tuple(track.id for track in play_queue.get_current_queue()))

    assert len(orders) > 1, f'every new queue was played in order: {orders}'

    print('ok: randomised play order keeps applying to new queues')


def test_queue_repeating_restarts_new_queues():
    """Queue repeating keeps repeating newly loaded songs"""

    play_queue = fresh_queue([])
    play_queue.set_loop_queue(True)
    intent('NaviSonicPlayPlaylist', {'playlist': 'Party'})

    played = [play_queue.get_next_track().id for _ in range(len(StubConnection.SONGS))]
    enqueued = play_queue.enqueue_next_track()

    assert enqueued.id == played[0], f'{enqueued.id} does not repeat the queue from {played}'

    print('ok: queue repeating restarts new queues')


def test_single_track_repeating_queues_the_track_again():
    """The current track is queued again to repeat, the queue does not advance"""

    play_queue = fresh_queue(['t1', 't2'])
    play_queue.get_next_track()
    play_queue.set_loop_track(True)

    directives = audio_player_directives(audio_player('PlaybackNearlyFinished'))
    assert len(directives) == 1 and directives[0]['play_behavior'] == 'ENQUEUE', directives
    assert directives[0]['audio_item']['stream']['token'] == 't1', directives
    assert directives[0]['audio_item']['stream']['expected_previous_token'] == 't1', directives

    directives = audio_player_directives(audio_player('PlaybackFinished'))
    assert directives == [], directives
    assert play_queue.get_current_track().id == 't1', 'the queue advanced while repeating'

    print('ok: single track repeating queues the current track again')


def test_repeat_toggle_replaces_queued_tracks():
    """Switching single track repeating swaps the tracks queued on the device"""

    play_queue = fresh_queue(['t1', 't2', 't3'])
    play_queue.get_next_track()
    play_queue.set_loop_track(True)

    response = intent('NaviSonicLoopTrackOn', {})
    directives = audio_player_directives(response)
    assert len(directives) == 1 and directives[0]['play_behavior'] == 'REPLACE_ENQUEUED', directives
    assert directives[0]['audio_item']['stream']['token'] == 't1', directives

    response = intent('NaviSonicLoopTrackOff', {})
    directives = audio_player_directives(response)
    assert len(directives) == 1 and directives[0]['play_behavior'] == 'REPLACE_ENQUEUED', directives
    assert directives[0]['audio_item']['stream']['token'] == 't2', directives

    # The nearly finished request must not queue a second track
    assert audio_player_directives(audio_player('PlaybackNearlyFinished')) == []

    print('ok: switching repeat replaces the queued tracks')


if __name__ == '__main__':
    test_modes_survive_new_selections()
    test_single_song_keeps_all_modes()
    test_shuffle_randomises_new_queues()
    test_queue_repeating_restarts_new_queues()
    test_single_track_repeating_queues_the_track_again()
    test_repeat_toggle_replaces_queued_tracks()

    print('ALL PLAYING MODE TESTS PASSED')
