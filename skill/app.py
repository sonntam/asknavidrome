from datetime import datetime
from flask import Flask, render_template
from functools import lru_cache
import gettext
import logging
from multiprocessing import Process
from multiprocessing.managers import BaseManager
import os
import random
import sys
import time

from ask_sdk_core.skill_builder import SkillBuilder
from ask_sdk_core.dispatch_components import AbstractRequestHandler, AbstractRequestInterceptor, AbstractResponseInterceptor
from ask_sdk_core.utils import is_request_type, is_intent_name, get_slot_value_v2, get_intent_name, get_request_type
from ask_sdk_core.handler_input import HandlerInput
from ask_sdk_model import Response
from ask_sdk_model.dialog import DynamicEntitiesDirective
from ask_sdk_model.er.dynamic import Entity, EntityListItem, EntityValueAndSynonyms, UpdateBehavior
from ask_sdk_core.dispatch_components import AbstractExceptionHandler
from flask_ask_sdk.skill_adapter import SkillAdapter

import asknavidrome.subsonic_api as api
import asknavidrome.media_queue as queue
import asknavidrome.controller as controller

# Create web service
app = Flask(__name__)

# Create skill object
sb = SkillBuilder()

# Setup Logging
logger = logging.getLogger()  # Create logger
level = logging.getLevelName('DEBUG')
logger.setLevel(level)  # Set logger log level

log_formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')

handler = logging.StreamHandler(sys.stdout)
handler.setLevel(level)
handler.setFormatter(log_formatter)

logger.addHandler(handler)

#
# Get service configuration
#

logger.info('AskNavidrome 0.10!')
logger.debug('Getting configuration from the environment...')

try:
    if 'NAVI_SKILL_ID' in os.environ:
        # Set skill ID, this is available on the Alexa Developer Console
        # if this is not set the web service will respond to any skill.
        sb.skill_id = os.getenv('NAVI_SKILL_ID')

        logger.info(f'Skill ID set to: {sb.skill_id}')

    else:
        raise NameError
except NameError as err:
    logger.error(f'The Alexa skill ID was not found! {err}')
    raise

try:
    if 'NAVI_SONG_COUNT' in os.environ:
        min_song_count = os.getenv('NAVI_SONG_COUNT')

        logger.info(f'Minimum song count is set to: {min_song_count}')

    else:
        raise NameError
except NameError as err:
    logger.error(f'The minimum song count was not found! {err}')
    raise

try:
    if 'NAVI_URL' in os.environ:
        navidrome_url = os.getenv('NAVI_URL')

        logger.info(f'The URL for Navidrome is set to: {navidrome_url}')

    else:
        raise NameError
except NameError as err:
    logger.error(f'The URL of the Navidrome server was not found! {err}')
    raise

try:
    if 'NAVI_USER' in os.environ:
        navidrome_user = os.getenv('NAVI_USER')

        logger.info(f'The Navidrome user name is set to: {navidrome_user}')

    else:
        raise NameError
except NameError as err:
    logger.error(f'The Navidrome user name was not found! {err}')
    raise

try:
    if 'NAVI_PASS' in os.environ:
        navidrome_passwd = os.getenv('NAVI_PASS')

        logger.info('The Navidrome password is set')

    else:
        raise NameError
except NameError as err:
    logger.error(f'The Navidrome password was not found! {err}')
    raise

try:
    if 'NAVI_PORT' in os.environ:
        navidrome_port = os.getenv('NAVI_PORT')

        logger.info(f'The Navidrome port is set to: {navidrome_port}')

    else:
        raise NameError
except NameError as err:
    logger.error(f'The Navidrome port was not found! {err}')
    raise

try:
    if 'NAVI_API_PATH' in os.environ:
        navidrome_api_location = os.getenv('NAVI_API_PATH')

        logger.info(f'The Navidrome API path is set to: {navidrome_api_location}')

    else:
        raise NameError
except NameError as err:
    logger.error(f'The Navidrome API path was not found! {err}')
    raise

try:
    if 'NAVI_API_VER' in os.environ:
        navidrome_api_version = os.getenv('NAVI_API_VER')

        logger.info(f'The Navidrome API version is set to: {navidrome_api_version}')

    else:
        raise NameError
except NameError as err:
    logger.error(f'The Navidrome API version was not found! {err}')
    raise

logger.debug('Configuration has been successfully loaded')

# Set log level based on config value
if 'NAVI_DEBUG' in os.environ:
    navidrome_log_level = int(os.getenv('NAVI_DEBUG'))

    if navidrome_log_level == 0:
        # Warnings and higher
        logger.setLevel(logging.WARNING)
        logger.warning('Log level set to WARNING')

    elif navidrome_log_level == 1:
        # Info messages and higher
        logger.setLevel(logging.INFO)
        logger.info('Log level set to INFO')

    elif navidrome_log_level == 2:
        # Debug with request and response interceptors
        logger.setLevel(logging.DEBUG)
        logger.debug('Log level set to DEBUG')

    elif navidrome_log_level == 3:
        # Debug with request / response interceptors and Web GUI
        logger.setLevel(logging.DEBUG)
        logger.debug('Log level set to DEBUG')

    else:
        # Invalid value provided - set to WARNING
        navidrome_log_level = 0
        logger.setLevel(logging.WARNING)
        logger.warning('Log level set to WARNING')

# Create a shareable queue than can be updated by multiple threads to enable larger playlists
# to be returned in the back ground avoiding the Amazon 8 second timeout
BaseManager.register('MediaQueue', queue.MediaQueue)
manager = BaseManager()
manager.start()
play_queue = manager.MediaQueue()
logger.debug('MediaQueue object created...')

# Variable to store the additional thread used to populate large playlists
# this is used to avoid concurrency issues if there is an attempt to load multiple playlists
# at the same time.
backgroundProcess = None

# Connect to Navidrome
connection = api.SubsonicConnection(navidrome_url,
                                    navidrome_user,
                                    navidrome_passwd,
                                    navidrome_port,
                                    navidrome_api_location,
                                    navidrome_api_version)

try:
    connection.ping()

except:
    raise RuntimeError('Could not connect to SubSonic API!')

logger.info('AskNavidrome Web Service is ready to start!')


#
# Handler Classes
#

class LaunchRequestHandler(AbstractRequestHandler):
    """Handle LaunchRequest and NavigateHomeIntent"""

    def can_handle(self, handler_input: HandlerInput) -> bool:
        return (
            is_request_type('LaunchRequest')(handler_input) or
            is_intent_name('AMAZON.NavigateHomeIntent')(handler_input)
        )

    def handle(self, handler_input: HandlerInput) -> Response:
        logger.debug('In LaunchRequestHandler')

        connection.ping()
        speech = build_speech(handler_input, 'Ready!')

        handler_input.response_builder.speak(speech).ask(speech)
        return handler_input.response_builder.response


class CheckAudioInterfaceHandler(AbstractRequestHandler):
    """Check if device supports audio play.

    This can be used as the first handler to be checked, before invoking
    other handlers, thus making the skill respond to unsupported devices
    without doing much processing.
    """

    def can_handle(self, handler_input: HandlerInput) -> bool:
        if handler_input.request_envelope.context.system.device:
            # Since skill events won't have device information
            return handler_input.request_envelope.context.system.device.supported_interfaces.audio_player is None
        else:
            return False

    def handle(self, handler_input: HandlerInput) -> Response:
        logger.debug('In CheckAudioInterfaceHandler')

        text = build_speech(handler_input, 'This device is not supported')
        handler_input.response_builder.speak(text).set_should_end_session(True)

        return handler_input.response_builder.response


class SkillEventHandler(AbstractRequestHandler):
    """Close session for skill events or when session ends.

    Handler to handle session end or skill events (SkillEnabled,
    SkillDisabled etc.)
    """

    def can_handle(self, handler_input: HandlerInput) -> bool:
        return (handler_input.request_envelope.request.object_type.startswith(
                'AlexaSkillEvent') or
                is_request_type('SessionEndedRequest')(handler_input))

    def handle(self, handler_input: HandlerInput) -> Response:
        logger.debug('In SkillEventHandler')

        return handler_input.response_builder.response


class HelpHandler(AbstractRequestHandler):
    """Handle HelpIntent"""

    def can_handle(self, handler_input: HandlerInput) -> bool:
        return is_intent_name('AMAZON.HelpIntent')(handler_input)

    def handle(self, handler_input: HandlerInput) -> Response:
        logger.debug('In HelpHandler')

        text = build_speech(handler_input, 'AskNavidrome lets you interact with media servers that offer a Subsonic compatible A.P.I.')
        handler_input.response_builder.speak(text)

        return handler_input.response_builder.response


class NaviSonicPlayMusicByArtist(AbstractRequestHandler):
    """Handle NaviSonicPlayMusicByArtist

    Play a selection of songs for the given artist
    """

    def can_handle(self, handler_input: HandlerInput) -> bool:
        return is_intent_name('NaviSonicPlayMusicByArtist')(handler_input)

    def handle(self, handler_input: HandlerInput) -> Response:
        global backgroundProcess
        logger.debug('In NaviSonicPlayMusicByArtist')

        # Check if a background process is already running, if it is then terminate the process
        # in favour of the new process.
        if backgroundProcess is not None:
            backgroundProcess.terminate()
            backgroundProcess.join()

        # Get the requested artist
        artist = get_slot_value_v2(handler_input, 'artist')
        log_requested_media(artist=artist)

        # Search for an artist
        artist_lookup = connection.search_artist(artist.value)

        if artist_lookup is None:
            text = build_speech(handler_input, "I couldn't find the artist {artist} in the collection.", artist=artist.value)
            handler_input.response_builder.speak(text).ask(text)

            return handler_input.response_builder.response

        else:
            # Get a list of albums by the artist
            artist_album_lookup = connection.albums_by_artist(artist_lookup[0].get('id'))

            # Build a list of songs to play
            song_id_list = connection.build_song_list_from_albums(artist_album_lookup, min_song_count)
            start_new_queue()

            controller.enqueue_songs(connection, play_queue, [song_id_list[0], song_id_list[1]])  # When generating the playlist return the first two tracks.
            backgroundProcess = Process(target=queue_worker_thread, args=(connection, play_queue, song_id_list[2:]))  # Create a thread to enqueue the remaining tracks
            backgroundProcess.start()  # Start the additional thread

            speech = build_speech(handler_input, 'Playing music by: {artist}', artist=artist.value)
            logger.info(speech)

            card = {'title': 'AskNavidrome',
                    'text': speech
                    }

            play_queue.shuffle()
            track_details = play_queue.get_next_track()
            return controller.start_playback('play', speech, card, track_details, handler_input)


class NaviSonicPlayAlbumByArtist(AbstractRequestHandler):
    """Handle NaviSonicPlayAlbumByArtist

    Play a given album by a given artist
    """

    def can_handle(self, handler_input: HandlerInput) -> bool:
        return is_intent_name('NaviSonicPlayAlbumByArtist')(handler_input)

    def handle(self, handler_input: HandlerInput) -> Response:
        global backgroundProcess
        logger.debug('In NaviSonicPlayAlbumByArtist')

        # Check if a background process is already running, if it is then terminate the process
        # in favour of the new process.
        if backgroundProcess is not None:
            backgroundProcess.terminate()
            backgroundProcess.join()

        # Get variables from intent
        artist = get_slot_value_v2(handler_input, 'artist')
        album = get_slot_value_v2(handler_input, 'album')
        log_requested_media(album=album, artist=artist)

        if artist is not None and album is not None:
            # Play album by artist method
            logger.debug(f'Searching for the album {album.value} by {artist.value}')

            # Search for an artist
            artist_lookup = connection.search_artist(artist.value)

            if artist_lookup is None:
                text = build_speech(handler_input, "I couldn't find the artist {artist} in the collection.", artist=artist.value)
                handler_input.response_builder.speak(text).ask(text)

                return handler_input.response_builder.response

            else:
                artist_album_lookup = connection.albums_by_artist(artist_lookup[0].get('id'))

                # Search the list of dictionaries for the requested album
                # Strings are all converted to lower case to minimise matching errors
                result = [album_result for album_result in artist_album_lookup if album_result.get('name').lower() == album.value.lower()]

                if not result:
                    text = build_speech(handler_input, "I couldn't find an album called {album} by {artist} in the collection.", album=album.value, artist=artist.value)
                    handler_input.response_builder.speak(text).ask(text)

                    return handler_input.response_builder.response

                # At this point we have found an album that matches
                song_id_list = connection.build_song_list_from_albums(result, -1)
                start_new_queue()

                # Work around the Amazon / Alexa 8 second timeout.
                controller.enqueue_songs(connection, play_queue, [song_id_list[0], song_id_list[1]])  # When generating the playlist return the first two tracks.
                backgroundProcess = Process(target=queue_worker_thread, args=(connection, play_queue, song_id_list[2:]))  # Create a thread to enqueue the remaining tracks
                backgroundProcess.start()  # Start the additional thread

                speech = build_speech(handler_input, 'Playing {album} by: {artist}', album=album.value, artist=artist.value)
                logger.info(speech)
                card = {'title': 'AskNavidrome',
                        'text': speech
                        }
                track_details = play_queue.get_next_track()

                return controller.start_playback('play', speech, card, track_details, handler_input)

        elif artist is None and album:
            # Play album method
            logger.debug(f'Searching for the album {album.value}')

            result = connection.search_album(album.value)

            if result is None:
                text = build_speech(handler_input, "I couldn't find the album {album} in the collection.", album=album.value)
                handler_input.response_builder.speak(text).ask(text)

                return handler_input.response_builder.response

            else:
                # Play a single album, prefer an exact name match and fall back
                # to the best search result when there is no exact match
                exact_matches = [item for item in result if item.get('name').lower() == album.value.lower()]

                if exact_matches:
                    result = exact_matches[:1]
                else:
                    logger.debug(f'No exact match for the album {album.value}, using the best search result')
                    result = result[:1]

                song_id_list = connection.build_song_list_from_albums(result, -1)
                start_new_queue()

                # Work around the Amazon / Alexa 8 second timeout.
                controller.enqueue_songs(connection, play_queue, [song_id_list[0], song_id_list[1]])  # When generating the playlist return the first two tracks.
                backgroundProcess = Process(target=queue_worker_thread, args=(connection, play_queue, song_id_list[2:]))  # Create a thread to enqueue the remaining tracks
                backgroundProcess.start()  # Start the additional thread

                speech = build_speech(handler_input, 'Playing {album}', album=album.value)
                logger.info(speech)
                card = {'title': 'AskNavidrome',
                        'text': speech
                        }
                track_details = play_queue.get_next_track()

                return controller.start_playback('play', speech, card, track_details, handler_input)


class NaviSonicPlaySongByArtist(AbstractRequestHandler):
    """Handle the NaviSonicPlaySongByArtist intent

    Play the given song by the given artist if it exists in the collection.
    When the artist is omitted the best matching song is played.
    """

    def can_handle(self, handler_input: HandlerInput) -> bool:
        return is_intent_name('NaviSonicPlaySongByArtist')(handler_input)

    def handle(self, handler_input: HandlerInput) -> Response:
        logger.debug('In NaviSonicPlaySongByArtist')

        # Get variables from intent
        artist = get_slot_value_v2(handler_input, 'artist')
        song = get_slot_value_v2(handler_input, 'song')
        log_requested_media(song=song, artist=artist)

        if artist is not None and song is not None:
            # Play song by artist method
            logger.debug(f'Searching for the song {song.value} by {artist.value}')

            # Search for the artist
            artist_lookup = connection.search_artist(artist.value)

            if artist_lookup is None:
                text = build_speech(handler_input, "I couldn't find the artist {artist} in the collection.", artist=artist.value)
                handler_input.response_builder.speak(text).ask(text)

                return handler_input.response_builder.response

            else:
                artist_id = artist_lookup[0].get('id')

                # Search for song
                song_list = connection.search_song(song.value)

                # Search for song by given artist.
                song_dets = []

                if song_list:
                    song_dets = [item.get('id') for item in song_list if item.get('artistId') == artist_id]

                if not song_dets:
                    text = build_speech(handler_input, "I couldn't find a song called {song} by {artist} in the collection.", song=song.value, artist=artist.value)
                    handler_input.response_builder.speak(text).ask(text)

                    return handler_input.response_builder.response

                play_queue.clear()
                controller.enqueue_songs(connection, play_queue, song_dets)

                speech = build_speech(handler_input, 'Playing {song} by {artist}', song=song.value, artist=artist.value)
                logger.info(speech)
                card = {'title': 'AskNavidrome',
                        'text': speech
                        }
                track_details = play_queue.get_next_track()

                return controller.start_playback('play', speech, card, track_details, handler_input)

        elif artist is None and song:
            # Play a single song method
            logger.debug(f'Searching for the song {song.value}')

            result = connection.search_song(song.value)

            if result is None:
                text = build_speech(handler_input, "I couldn't find a song called {song} in the collection.", song=song.value)
                handler_input.response_builder.speak(text).ask(text)

                return handler_input.response_builder.response

            else:
                # Play a single song, prefer an exact title match and fall back
                # to the best search result when there is no exact match
                exact_matches = [item for item in result if item.get('title').lower() == song.value.lower()]

                if exact_matches:
                    result = exact_matches[:1]
                else:
                    logger.debug(f'No exact match for the song {song.value}, using the best search result')
                    result = result[:1]

                song_dets = [item.get('id') for item in result]

                play_queue.clear()
                controller.enqueue_songs(connection, play_queue, song_dets)

                speech = build_speech(handler_input, 'Playing {song} by {artist}', song=song.value, artist=result[0].get('artist'))
                logger.info(speech)
                card = {'title': 'AskNavidrome',
                        'text': speech
                        }
                track_details = play_queue.get_next_track()

                return controller.start_playback('play', speech, card, track_details, handler_input)


class NaviSonicPlayPlaylist(AbstractRequestHandler):
    """Handle NaviSonicPlayPlaylist

    Play the given playlist
    """

    def can_handle(self, handler_input: HandlerInput) -> bool:
        return is_intent_name('NaviSonicPlayPlaylist')(handler_input)

    def handle(self, handler_input: HandlerInput) -> Response:
        global backgroundProcess
        logger.debug('In NaviSonicPlayPlaylist')

        # Check if a background process is already running, if it is then terminate the process
        # in favour of the new process.
        if backgroundProcess is not None:
            backgroundProcess.terminate()
            backgroundProcess.join()

        # Get the requested playlist
        playlist = get_slot_value_v2(handler_input, 'playlist')
        log_requested_media(playlist=playlist)

        # Search for a playlist
        playlist_id = connection.search_playlist(playlist.value)

        if playlist_id is None:
            text = build_speech(handler_input, "I couldn't find the playlist {playlist} in the collection.", playlist=playlist.value)
            handler_input.response_builder.speak(text).ask(text)

            return handler_input.response_builder.response

        else:
            song_id_list = connection.build_song_list_from_playlist(playlist_id)
            start_new_queue()

            # Work around the Amazon / Alexa 8 second timeout.
            controller.enqueue_songs(connection, play_queue, [song_id_list[0], song_id_list[1]])  # When generating the playlist return the first two tracks.
            backgroundProcess = Process(target=queue_worker_thread, args=(connection, play_queue, song_id_list[2:]))  # Create a thread to enqueue the remaining tracks
            backgroundProcess.start()  # Start the additional thread

            speech = build_speech(handler_input, 'Playing playlist {playlist}', playlist=playlist.value)
            logger.info(speech)
            card = {'title': 'AskNavidrome',
                    'text': speech
                    }
            track_details = play_queue.get_next_track()

            return controller.start_playback('play', speech, card, track_details, handler_input)


class NaviSonicPlayMusicByGenre(AbstractRequestHandler):
    """ Play songs from the given genre

    50 tracks from the given genre are shuffled and played
    """

    def can_handle(self, handler_input: HandlerInput) -> bool:
        return is_intent_name('NaviSonicPlayMusicByGenre')(handler_input)

    def handle(self, handler_input: HandlerInput) -> Response:
        global backgroundProcess
        logger.debug('In NaviSonicPlayMusicByGenre')

        # Check if a background process is already running, if it is then terminate the process
        # in favour of the new process.
        if backgroundProcess is not None:
            backgroundProcess.terminate()
            backgroundProcess.join()

        # Get the requested genre
        genre = get_slot_value_v2(handler_input, 'genre')
        log_requested_media(genre=genre)

        song_id_list = connection.build_song_list_from_genre(genre.value, min_song_count)

        if song_id_list is None:
            text = build_speech(handler_input, "I couldn't find any {genre} songs in the collection.", genre=genre.value)
            handler_input.response_builder.speak(text).ask(text)

            return handler_input.response_builder.response

        else:
            random.shuffle(song_id_list)
            start_new_queue()

            # Work around the Amazon / Alexa 8 second timeout.
            controller.enqueue_songs(connection, play_queue, [song_id_list[0], song_id_list[1]])  # When generating the playlist return the first two tracks.
            backgroundProcess = Process(target=queue_worker_thread, args=(connection, play_queue, song_id_list[2:]))  # Create a thread to enqueue the remaining tracks
            backgroundProcess.start()  # Start the additional thread

            speech = build_speech(handler_input, 'Playing {genre} music', genre=genre.value)
            logger.info(speech)
            card = {'title': 'AskNavidrome',
                    'text': speech
                    }
            track_details = play_queue.get_next_track()

            return controller.start_playback('play', speech, card, track_details, handler_input)


class NaviSonicPlayMusicRandom(AbstractRequestHandler):
    """Handle the NaviSonicPlayMusicRandom intent

    Play a random selection of music.
    """

    def can_handle(self, handler_input: HandlerInput) -> bool:
        return is_intent_name('NaviSonicPlayMusicRandom')(handler_input)

    def handle(self, handler_input: HandlerInput) -> Response:
        global backgroundProcess
        logger.debug('In NaviSonicPlayMusicRandom')

        # Check if a background process is already running, if it is then terminate the process
        # in favour of the new process.
        if backgroundProcess is not None:
            backgroundProcess.terminate()
            backgroundProcess.join()

        song_id_list = connection.build_random_song_list(min_song_count)

        if song_id_list is None:
            text = build_speech(handler_input, "I couldn't find any songs in the collection.")
            handler_input.response_builder.speak(text).ask(text)

            return handler_input.response_builder.response

        else:
            random.shuffle(song_id_list)
            start_new_queue()

            # Work around the Amazon / Alexa 8 second timeout.
            controller.enqueue_songs(connection, play_queue, [song_id_list[0], song_id_list[1]])  # When generating the playlist return the first two tracks.
            backgroundProcess = Process(target=queue_worker_thread, args=(connection, play_queue, song_id_list[2:]))  # Create a thread to enqueue the remaining tracks
            backgroundProcess.start()  # Start the additional thread

            speech = build_speech(handler_input, 'Playing random music')
            logger.info(speech)
            card = {'title': 'AskNavidrome',
                    'text': speech
                    }
            track_details = play_queue.get_next_track()

            return controller.start_playback('play', speech, card, track_details, handler_input)


class NaviSonicPlayFavouriteSongs(AbstractRequestHandler):
    """Handle the NaviSonicPlayFavouriteSongs intent

    Play all starred / liked songs, songs are automatically shuffled.
    """

    def can_handle(self, handler_input: HandlerInput) -> bool:
        return is_intent_name('NaviSonicPlayFavouriteSongs')(handler_input)

    def handle(self, handler_input: HandlerInput) -> Response:
        global backgroundProcess
        logger.debug('In NaviSonicPlayFavouriteSongs')

        # Check if a background process is already running, if it is then terminate the process
        # in favour of the new process.
        if backgroundProcess is not None:
            backgroundProcess.terminate()
            backgroundProcess.join()

        song_id_list = connection.build_song_list_from_favourites()

        if song_id_list is None:
            text = build_speech(handler_input, "You don't have any favourite songs in the collection.")
            handler_input.response_builder.speak(text).ask(text)

            return handler_input.response_builder.response

        else:
            random.shuffle(song_id_list)
            start_new_queue()

            # Work around the Amazon / Alexa 8 second timeout.
            controller.enqueue_songs(connection, play_queue, [song_id_list[0], song_id_list[1]])  # When generating the playlist return the first two tracks.
            backgroundProcess = Process(target=queue_worker_thread, args=(connection, play_queue, song_id_list[2:]))  # Create a thread to enqueue the remaining tracks
            backgroundProcess.start()  # Start the additional thread

            speech = build_speech(handler_input, 'Playing your favourite tracks.')
            logger.info(speech)
            card = {'title': 'AskNavidrome',
                    'text': speech
                    }
            track_details = play_queue.get_next_track()

            return controller.start_playback('play', speech, card, track_details, handler_input)


class NaviSonicRandomiseQueue(AbstractRequestHandler):
    """Handle NaviSonicRandomiseQueue Intent

    Shuffle the current play queue
    """

    def can_handle(self, handler_input: HandlerInput) -> bool:
        return is_intent_name('NaviSonicRandomiseQueue')(handler_input)

    def handle(self, handler_input: HandlerInput) -> Response:
        logger.debug('In NaviSonicRandomiseQueue Handler')

        play_queue.shuffle()
        play_queue.sync()

        return handler_input.response_builder.response


class NaviSonicShuffleOn(AbstractRequestHandler):
    """Handle NaviSonicShuffleOn Intent

    Play the current queue in randomised order
    """

    def can_handle(self, handler_input: HandlerInput) -> bool:
        return (is_intent_name('NaviSonicShuffleOn')(handler_input) or
                is_intent_name('AMAZON.ShuffleOnIntent')(handler_input))

    def handle(self, handler_input: HandlerInput) -> Response:
        logger.debug('In NaviSonicShuffleOn Handler')

        play_queue.set_shuffle_enabled(True)

        text = build_speech(handler_input, 'Shuffle is on')
        handler_input.response_builder.speak(text)

        return handler_input.response_builder.response


class NaviSonicShuffleOff(AbstractRequestHandler):
    """Handle NaviSonicShuffleOff Intent

    Play the current queue in order again
    """

    def can_handle(self, handler_input: HandlerInput) -> bool:
        return (is_intent_name('NaviSonicShuffleOff')(handler_input) or
                is_intent_name('AMAZON.ShuffleOffIntent')(handler_input))

    def handle(self, handler_input: HandlerInput) -> Response:
        logger.debug('In NaviSonicShuffleOff Handler')

        play_queue.set_shuffle_enabled(False)

        text = build_speech(handler_input, 'Shuffle is off')
        handler_input.response_builder.speak(text)

        return handler_input.response_builder.response


class NaviSonicLoopQueueOn(AbstractRequestHandler):
    """Handle NaviSonicLoopQueueOn Intent

    Repeat the current queue when it has been played to the end
    """

    def can_handle(self, handler_input: HandlerInput) -> bool:
        return (is_intent_name('NaviSonicLoopQueueOn')(handler_input) or
                is_intent_name('AMAZON.LoopOnIntent')(handler_input))

    def handle(self, handler_input: HandlerInput) -> Response:
        logger.debug('In NaviSonicLoopQueueOn Handler')

        play_queue.set_loop_queue(True)

        text = build_speech(handler_input, 'The queue will repeat')
        handler_input.response_builder.speak(text)

        return handler_input.response_builder.response


class NaviSonicLoopQueueOff(AbstractRequestHandler):
    """Handle NaviSonicLoopQueueOff Intent

    Stop repeating the current queue at the end
    """

    def can_handle(self, handler_input: HandlerInput) -> bool:
        return is_intent_name('NaviSonicLoopQueueOff')(handler_input)

    def handle(self, handler_input: HandlerInput) -> Response:
        logger.debug('In NaviSonicLoopQueueOff Handler')

        play_queue.set_loop_queue(False)

        text = build_speech(handler_input, 'The queue will not repeat')
        handler_input.response_builder.speak(text)

        return handler_input.response_builder.response


class NaviSonicLoopTrackOn(AbstractRequestHandler):
    """Handle NaviSonicLoopTrackOn Intent

    Repeat the current track when it finishes
    """

    def can_handle(self, handler_input: HandlerInput) -> bool:
        return (is_intent_name('NaviSonicLoopTrackOn')(handler_input) or
                is_intent_name('AMAZON.RepeatIntent')(handler_input))

    def handle(self, handler_input: HandlerInput) -> Response:
        logger.debug('In NaviSonicLoopTrackOn Handler')

        play_queue.set_loop_track(True)

        # The next track may already be queued up, replace the queued tracks
        # with the current track so that it repeats when it finishes
        play_queue.sync()
        play_queue.set_next_track_queued(False)

        current_track = play_queue.get_current_track()

        if current_track.id:
            controller.start_playback('replace_enqueued', None, None, current_track, handler_input)
            play_queue.set_next_track_queued(True)
        else:
            controller.clear_enqueued_tracks(handler_input)

        text = build_speech(handler_input, 'This track will repeat')
        handler_input.response_builder.speak(text)

        return handler_input.response_builder.response


class NaviSonicLoopTrackOff(AbstractRequestHandler):
    """Handle NaviSonicLoopTrackOff Intent

    Continue with the queue when the current track finishes
    """

    def can_handle(self, handler_input: HandlerInput) -> bool:
        return is_intent_name('NaviSonicLoopTrackOff')(handler_input)

    def handle(self, handler_input: HandlerInput) -> Response:
        logger.debug('In NaviSonicLoopTrackOff Handler')

        play_queue.set_loop_track(False)

        # The current track may already be queued up again to repeat, replace
        # the queued tracks with the next track of the queue
        play_queue.sync()
        play_queue.set_next_track_queued(False)

        if play_queue.get_queue_count() > 0:
            track_details = play_queue.enqueue_next_track()
            controller.start_playback('replace_enqueued', None, None, track_details, handler_input)
        else:
            controller.clear_enqueued_tracks(handler_input)

        text = build_speech(handler_input, 'This track will not repeat')
        handler_input.response_builder.speak(text)

        return handler_input.response_builder.response


class LoopOffPlaybackHandler(AbstractRequestHandler):
    """Handle AMAZON.LoopOffIntent

    Alexa sends this intent for 'loop off' style commands without an explicit
    reference to the queue or the track, so every kind of looping is disabled.
    """

    def can_handle(self, handler_input: HandlerInput) -> bool:
        return is_intent_name('AMAZON.LoopOffIntent')(handler_input)

    def handle(self, handler_input: HandlerInput) -> Response:
        logger.debug('In LoopOffPlaybackHandler')

        play_queue.set_loop_queue(False)
        play_queue.set_loop_track(False)

        text = build_speech(handler_input, 'Looping is off')
        handler_input.response_builder.speak(text)

        return handler_input.response_builder.response


class NaviSonicSongDetails(AbstractRequestHandler):
    """Handle NaviSonicSongDetails Intent

    Returns information on the track that is currently playing
    """

    def can_handle(self, handler_input: HandlerInput) -> bool:
        return is_intent_name('NaviSonicSongDetails')(handler_input)

    def handle(self, handler_input: HandlerInput) -> Response:
        logger.debug('In NaviSonicSongDetails Handler')

        current_track = play_queue.get_current_track()

        text = build_speech(handler_input, 'This is {title} by {artist}, from the album {album}',
                            title=current_track.title, artist=current_track.artist, album=current_track.album)
        handler_input.response_builder.speak(text)

        return handler_input.response_builder.response


class NaviSonicStarSong(AbstractRequestHandler):
    """Handle NaviSonicStarSong Intent

    Star / favourite the current song
    """

    def can_handle(self, handler_input: HandlerInput) -> bool:
        return is_intent_name('NaviSonicStarSong')(handler_input)

    def handle(self, handler_input: HandlerInput) -> Response:
        logger.debug('In NaviSonicStarSong Handler')

        current_track = play_queue.get_current_track()

        song_id = current_track.id
        connection.star_entry(song_id, 'song')

        return handler_input.response_builder.response


class NaviSonicUnstarSong(AbstractRequestHandler):
    """Handle NaviSonicUnstarSong Intent

    Star / favourite the current song
    """

    def can_handle(self, handler_input: HandlerInput) -> bool:
        return is_intent_name('NaviSonicUnstarSong')(handler_input)

    def handle(self, handler_input: HandlerInput) -> Response:
        logger.debug('In NaviSonicUnstarSong Handler')

        current_track = play_queue.get_current_track()

        song_id = current_track.id
        connection.star_entry(song_id, 'song')
        connection.unstar_entry(song_id, 'song')

        return handler_input.response_builder.response

#
# AudioPlayer Handlers
#


class PlaybackStartedHandler(AbstractRequestHandler):
    """AudioPlayer.PlaybackStarted Directive received.

    Confirming that the requested audio file began playing.
    Do not send any specific response.
    """

    def can_handle(self, handler_input: HandlerInput) -> bool:
        return is_request_type('AudioPlayer.PlaybackStarted')(handler_input)

    def handle(self, handler_input: HandlerInput) -> Response:
        logger.debug('In PlaybackStartedHandler')
        logger.info('Playback started')

        return handler_input.response_builder.response


class PlaybackStoppedHandler(AbstractRequestHandler):
    """AudioPlayer.PlaybackStopped Directive received.

    Confirming that the requested audio file stopped playing.
    Do not send any specific response.
    """

    def can_handle(self, handler_input: HandlerInput) -> bool:
        return is_request_type('AudioPlayer.PlaybackStopped')(handler_input)

    def handle(self, handler_input: HandlerInput) -> Response:
        logger.debug('In PlaybackStoppedHandler')

        # store the current offset for later resumption
        play_queue.set_current_track_offset(handler_input.request_envelope.request.offset_in_milliseconds)

        current_track = play_queue.get_current_track()
        logger.debug(f'Stored track offset of: {current_track.offset} ms for {current_track.title}')
        logger.info('Playback stopped')

        return handler_input.response_builder.response


class PlaybackNearlyFinishedHandler(AbstractRequestHandler):
    """AudioPlayer.PlaybackNearlyFinished Directive received.

    Replacing queue with the URL again. This should not happen on live streams.
    """

    def can_handle(self, handler_input: HandlerInput) -> bool:
        return is_request_type('AudioPlayer.PlaybackNearlyFinished')(handler_input)

    def handle(self, handler_input: HandlerInput) -> Response:
        logger.debug('In PlaybackNearlyFinishedHandler')
        logger.info('Queuing next track...')

        track_details = play_queue.enqueue_next_track()

        if track_details is None:
            # A track is already queued up or there is nothing left to play
            logger.info('There is nothing to queue')

            return handler_input.response_builder.response

        return controller.start_playback('continue', None, None, track_details, handler_input)


class PlaybackFinishedHandler(AbstractRequestHandler):
    """AudioPlayer.PlaybackFinished Directive received.

    Confirming that the requested audio file completed playing.
    Do not send any specific response.
    """

    def can_handle(self, handler_input: HandlerInput) -> bool:
        return is_request_type('AudioPlayer.PlaybackFinished')(handler_input)

    def handle(self, handler_input: HandlerInput) -> Response:
        logger.debug('In PlaybackFinishedHandler')

        # Generate a timestamp in milliseconds for scrobbling
        timestamp_ms = datetime.now().timestamp()
        current_track = play_queue.get_current_track()
        connection.scrobble(current_track.id, timestamp_ms)

        # When the current track repeats it has already been queued up again,
        # so the position in the queue must not change
        if not play_queue.get_loop_track():
            play_queue.get_next_track()
        else:
            # The repeated track has started playing
            play_queue.set_next_track_queued(False)

        return handler_input.response_builder.response


class PausePlaybackHandler(AbstractRequestHandler):
    """Handler for stopping audio.

    Handles Stop, Cancel and Pause Intents and PauseCommandIssued event.
    """

    def can_handle(self, handler_input: HandlerInput) -> bool:
        return (is_intent_name('AMAZON.StopIntent')(handler_input) or
                is_intent_name('AMAZON.CancelIntent')(handler_input) or
                is_intent_name('AMAZON.PauseIntent')(handler_input))

    def handle(self, handler_input: HandlerInput) -> Response:
        logger.debug('In PausePlaybackHandler')
        play_queue.sync()

        # Playback is stopped and any queued tracks are discarded when it starts again
        play_queue.set_next_track_queued(False)

        return controller.stop(handler_input)


class ResumePlaybackHandler(AbstractRequestHandler):
    """Handler for resuming audio on different events.

    Handles PlayAudio Intent, Resume Intent.
    """

    def can_handle(self, handler_input: HandlerInput) -> bool:
        return (is_intent_name('AMAZON.ResumeIntent')(handler_input) or
                is_intent_name('PlayAudio')(handler_input))

    def handle(self, handler_input: HandlerInput) -> Response:
        logger.debug('In ResumePlaybackHandler')

        current_track = play_queue.get_current_track()

        if current_track.offset > 0:
            # There is a paused track, continue
            logger.info('Resuming ' + str(current_track.title))
            logger.info('Offset ' + str(current_track.offset))

            return controller.start_playback('play', None, None, current_track, handler_input)

        elif play_queue.get_queue_count() > 0 and current_track.offset == 0:
            # No paused tracks but tracks in queue
            logger.info('Resuming - There was no paused track, getting next track from queue')
            track_details = play_queue.get_next_track()

            return controller.start_playback('play', None, None, track_details, handler_input)


class NextPlaybackHandler(AbstractRequestHandler):
    """Handle NextIntent"""

    def can_handle(self, handler_input: HandlerInput) -> bool:
        return (is_intent_name('AMAZON.NextIntent')(handler_input) or
                is_request_type('PlaybackController.NextCommandIssued')(handler_input))

    def handle(self, handler_input: HandlerInput) -> Response:
        logger.debug('In NextPlaybackHandler')

        track_details = play_queue.get_next_track()

        # Set the offset to 0 as we are skipping we want to start at the beginning
        track_details.offset = 0

        return controller.start_playback('play', None, None, track_details, handler_input)


class PreviousPlaybackHandler(AbstractRequestHandler):
    """Handle PreviousIntent"""

    def can_handle(self, handler_input: HandlerInput) -> bool:
        return (is_intent_name('AMAZON.PreviousIntent')(handler_input) or
                is_request_type('PlaybackController.PreviousCommandIssued')(handler_input))

    def handle(self, handler_input: HandlerInput) -> Response:
        logger.debug('In PreviousPlaybackHandler')
        track_details = play_queue.get_previous_track()

        # Set the offset to 0 as we are skipping we want to start at the beginning
        track_details.offset = 0

        return controller.start_playback('play', None, None, track_details, handler_input)


class PlaybackFailedEventHandler(AbstractRequestHandler):
    """AudioPlayer.PlaybackFailed Directive received.

    Logging the error and restarting playing with no output speech.
    """

    def can_handle(self, handler_input: HandlerInput) -> bool:
        return is_request_type('AudioPlayer.PlaybackFailed')(handler_input)

    def handle(self, handler_input: HandlerInput) -> Response:
        logger.debug('In PlaybackFailedHandler')

        current_track = play_queue.get_current_track()
        song_id = current_track.id

        # Log failure and track ID
        logger.error(f'Playback Failed: {handler_input.request_envelope.request.error}')
        logger.error(f'Failed playing track with ID: {song_id}')

        # Skip to the next track instead of stopping
        track_details = play_queue.get_next_track()

        # Set the offset to 0 as we are skipping we want to start at the beginning
        track_details.offset = 0

        return controller.start_playback('play', None, None, track_details, handler_input)


#
# Exception Handers
#


class SystemExceptionHandler(AbstractExceptionHandler):
    """Handle System.ExceptionEncountered

    Handles exceptions and prints error information
    in the log
    """

    def can_handle(self, handler_input: HandlerInput, exception: Exception) -> bool:
        return is_request_type('System.ExceptionEncountered')(handler_input)

    def handle(self, handler_input: HandlerInput, exception: Exception) -> Response:
        logger.debug('In SystemExceptionHandler')

        # Log the exception
        logger.error(f'System Exception: {exception}')
        logger.error(f'Request Type Was: {get_request_type(handler_input)}')
        error = handler_input.request_envelope.request.to_dict()
        logger.error(f"Details: {error.get('error').get('message')}")

        if get_request_type(handler_input) == 'IntentRequest':
            logger.error(f'Intent Name Was: {get_intent_name(handler_input)}')

        speech = build_speech(handler_input, "Sorry, I didn't get that. Can you please say it again!!")
        handler_input.response_builder.speak(speech).ask(speech)

        return handler_input.response_builder.response


class GeneralExceptionHandler(AbstractExceptionHandler):
    """Handle general exceptions

    Handles exceptions and prints error information
    in the log
    """

    def can_handle(self, handler_input: HandlerInput, exception: Exception) -> bool:
        return True

    def handle(self, handler_input: HandlerInput, exception: Exception) -> Response:
        logger.debug('In GeneralExceptionHandler')

        # Log the exception
        logger.error(f'General Exception: {exception}')
        logger.error(f'Request Type Was: {get_request_type(handler_input)}')

        if get_request_type(handler_input) == 'IntentRequest':
            logger.error(f'Intent Name Was: {get_intent_name(handler_input)}')

        speech = build_speech(handler_input, "Sorry, I didn't get that. Can you please say it again!!")
        handler_input.response_builder.speak(speech).ask(speech)

        return handler_input.response_builder.response


#
# Request Interceptors
#


class LocalizationInterceptor(AbstractRequestInterceptor):
    """Intercept all requests

    Adds a gettext translation function bound to the locale of the request
    to the request attributes so that handlers can translate user facing
    strings via ``build_speech()``.
    """

    def process(self, handler_input: HandlerInput):
        locale = getattr(handler_input.request_envelope.request, 'locale', None) or 'en-US'

        logger.debug(f'Localising response for locale: {locale}')

        translation = load_translation(locale)
        handler_input.attributes_manager.request_attributes['_'] = translation.gettext


class PlaylistEntitiesInterceptor(AbstractRequestInterceptor):
    """Intercept all requests

    Adds a DynamicEntitiesDirective containing the playlist names from the
    media server to the response so that Alexa can recognise the playlists
    without having to maintain a hard coded list of names in the interaction
    model.
    """

    def process(self, handler_input: HandlerInput):
        # Dynamic entities are only valid in responses to session based requests
        if handler_input.request_envelope.session is not None:
            logger.debug('Adding the playlist names to the dynamic entities')

            handler_input.response_builder.add_directive(build_playlist_entities_directive())


class LoggingRequestInterceptor(AbstractRequestInterceptor):
    """Intercept all requests

    Intercepts all requests sent to the skill and prints them in the log
    """

    def process(self, handler_input: HandlerInput):
        logger.debug(f'Request received: {handler_input.request_envelope.request}')


class LoggingResponseInterceptor(AbstractResponseInterceptor):
    """Intercept all responses

    Intercepts all responses sent from the skill and prints them in the log
    """

    def process(self, handler_input: HandlerInput, response: Response):
        logger.debug(f'Response sent: {response}')

#
# Functions
#


@lru_cache(maxsize=None)
def load_translation(locale: str):
    """Load the message catalog for the given locale

    Falls back from e.g. ``de_DE`` to ``de`` and finally to a null
    translation which returns the English message ids unchanged.

    :param locale: A locale string such as ``de-DE``
    :type locale: str
    :return: A gettext translation object
    :rtype: gettext.NullTranslations
    """

    logger.debug(f'In load_translation() - loading catalog for locale: {locale}')

    languages = [locale.replace('-', '_')]
    language = locale.split('-')[0]

    if language not in languages:
        languages.append(language)

    locale_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'locales')

    return gettext.translation('asknavidrome', localedir=locale_dir, languages=languages, fallback=True)


# Cache of playlists returned by the media server
playlist_cache = {'timestamp': 0.0, 'playlists': []}

# Time in seconds that cached playlist details remain valid
PLAYLIST_CACHE_TTL = 300


def get_cached_playlists() -> 'list[dict]':
    """Get the playlists from the media server using a short lived cache

    The playlist names are requested on every session based request so they
    are cached briefly to avoid unnecessary calls to the media server.

    :return: A list of dictionaries containing playlist information
    :rtype: list[dict]
    """

    logger.debug('In get_cached_playlists()')

    now = time.time()

    if now - playlist_cache['timestamp'] > PLAYLIST_CACHE_TTL:
        playlist_cache['playlists'] = connection.get_playlists()
        playlist_cache['timestamp'] = now

        playlist_names = [playlist.get('name') for playlist in playlist_cache['playlists']]
        logger.debug(f'Discovered playlists: {playlist_names}')

    return playlist_cache['playlists']


def build_playlist_entities_directive() -> DynamicEntitiesDirective:
    """Build a DynamicEntitiesDirective containing the playlist names

    The playlist names are loaded from the media server at run time and pushed
    to Alexa as dynamic entities so that the interaction model does not need
    to be updated with hard coded playlist names.

    :return: A DynamicEntitiesDirective populated with the playlist names
    :rtype: DynamicEntitiesDirective
    """

    logger.debug('In build_playlist_entities_directive()')

    playlists = get_cached_playlists()

    if not playlists:
        # There are no playlists, remove any previously supplied entities
        return DynamicEntitiesDirective(update_behavior=UpdateBehavior.CLEAR)

    entity_values = [Entity(id=playlist.get('id'), name=EntityValueAndSynonyms(value=playlist.get('name'))) for playlist in playlists]

    return DynamicEntitiesDirective(
        update_behavior=UpdateBehavior.REPLACE,
        types=[EntityListItem(name='playlist_names', values=entity_values)]
    )


def sanitise_speech_value(value: str, conjunction: str = 'and') -> str:
    """Sanitise a value for interpolation into SSML speech output

    Speech Synthesis Markup Language (SSML) has certain ASCII characters that are
    reserved.  This function replaces them with alternatives so that user supplied
    values such as artist or album names can safely be used in speech output.

    :param value: The string to process
    :type value: str
    :param conjunction: The word used to replace '&', '/' and '\\'
    :type conjunction: str
    :return: The processed SSML compliant string
    :rtype: str
    """

    logger.debug('In sanitise_speech_value()')

    if '&' in value:
        value = value.replace('&', conjunction)
    if '/' in value:
        value = value.replace('/', conjunction)
    if '\\' in value:
        value = value.replace('\\', conjunction)
    if '"' in value:
        value = value.replace('"', '')
    if "'" in value:
        value = value.replace("'", '')
    if '<' in value:
        value = value.replace('<', '')
    if '>' in value:
        value = value.replace('>', '')

    return value


def build_speech(handler_input: HandlerInput, message: str, **values) -> str:
    """Build SSML safe speech output for a translatable message

    The message is looked up in the message catalog for the locale of the
    current request and interpolated with the given named values.  Values are
    sanitised for SSML before interpolation, the translated template itself is
    left untouched so that language specific punctuation survives.  Translators
    may reorder or omit the named placeholders as their language requires.

    :param handler_input: The handler input for the current request
    :type handler_input: HandlerInput
    :param message: The English message id, a template with named placeholders
    :type message: str
    :param values: Named values substituted into the message template
    :return: The translated and sanitised speech string
    :rtype: str
    """

    logger.debug('In build_speech()')

    _ = handler_input.attributes_manager.request_attributes['_']

    # TRANSLATOR: Conjunction word that replaces the SSML reserved characters '&', '/' and '\' in media names.
    conjunction = _('and')

    safe_values = {name: sanitise_speech_value(str(value), conjunction) for name, value in values.items()}

    return _(message).format(**safe_values)


def log_requested_media(**slots) -> None:
    """Log the media requested by the user

    Writes a debug log line for each media slot that the user filled in so that
    the request can be compared with the media that is discovered on the media
    server.

    :param slots: Named media slots such as song, album, artist, playlist or genre
    :return: None
    """

    for name, slot in slots.items():
        if slot is not None:
            logger.debug(f'Requested {name}: {slot.value}')


def start_new_queue() -> None:
    """Prepare the play queue for a new selection of music

    The current queue is cleared and single track repeating is switched off,
    so that a repeated track does not carry over when a new playlist, album,
    artist or genre starts playing.  Randomised play order and repeating of
    the queue keep their state and carry over to the new selection.

    :return: None
    """

    logger.debug('In start_new_queue()')

    play_queue.clear()
    play_queue.set_loop_track(False)


def queue_worker_thread(connection: object, play_queue: object, song_id_list: list) -> None:
    """Media queue worker

    This function allows media queues to be populated in the background enabling multithreading
    and increasing skill response times.

    :param connection: A SubSonic API connection object
    :type connection: object
    :param play_queue: A MediaQueue object
    :type play_queue: object
    :param song_id_list: A list containing Navidrome song IDs
    :type song_id_list: list
    """

    logger.debug('In playlist processing thread!')
    controller.enqueue_songs(connection, play_queue, song_id_list)
    play_queue.sync()
    logger.debug('Finished playlist processing!')


# Register Intent Handlers
sb.add_request_handler(LaunchRequestHandler())
sb.add_request_handler(CheckAudioInterfaceHandler())
sb.add_request_handler(SkillEventHandler())
sb.add_request_handler(HelpHandler())
sb.add_request_handler(NaviSonicPlayMusicByArtist())
sb.add_request_handler(NaviSonicPlayAlbumByArtist())
sb.add_request_handler(NaviSonicPlaySongByArtist())
sb.add_request_handler(NaviSonicPlayPlaylist())
sb.add_request_handler(NaviSonicPlayFavouriteSongs())
sb.add_request_handler(NaviSonicPlayMusicByGenre())
sb.add_request_handler(NaviSonicPlayMusicRandom())
sb.add_request_handler(NaviSonicRandomiseQueue())
sb.add_request_handler(NaviSonicShuffleOn())
sb.add_request_handler(NaviSonicShuffleOff())
sb.add_request_handler(NaviSonicLoopQueueOn())
sb.add_request_handler(NaviSonicLoopQueueOff())
sb.add_request_handler(NaviSonicLoopTrackOn())
sb.add_request_handler(NaviSonicLoopTrackOff())
sb.add_request_handler(LoopOffPlaybackHandler())
sb.add_request_handler(NaviSonicSongDetails())
sb.add_request_handler(NaviSonicStarSong())
sb.add_request_handler(NaviSonicUnstarSong())

# Register AutoPlayer Handlers
sb.add_request_handler(PlaybackStartedHandler())
sb.add_request_handler(PlaybackStoppedHandler())
sb.add_request_handler(PlaybackNearlyFinishedHandler())
sb.add_request_handler(PlaybackFinishedHandler())
sb.add_request_handler(PausePlaybackHandler())
sb.add_request_handler(NextPlaybackHandler())
sb.add_request_handler(PreviousPlaybackHandler())
sb.add_request_handler(ResumePlaybackHandler())
sb.add_request_handler(PlaybackFailedEventHandler())


# Register Exception Handlers
sb.add_exception_handler(SystemExceptionHandler())
sb.add_exception_handler(GeneralExceptionHandler())

# Register Localisation Interceptor (translate user facing strings per request locale)
sb.add_global_request_interceptor(LocalizationInterceptor())

# Register Playlist Entities Interceptor (supply the playlist names from the media server)
sb.add_global_request_interceptor(PlaylistEntitiesInterceptor())

if navidrome_log_level >= 2:
    # Register Interceptors (log all requests)
    sb.add_global_request_interceptor(LoggingRequestInterceptor())
    sb.add_global_response_interceptor(LoggingResponseInterceptor())

sa = SkillAdapter(skill=sb.create(), skill_id='test', app=app)
sa.register(app=app, route='/')

# Enable queue and history diagnostics
if navidrome_log_level == 3:
    logger.warning('AskNavidrome debugging has been enabled, this should only be used when testing!')
    logger.warning('The /buffer, /queue and /history http endpoints are available publicly!')

    @app.route('/queue')
    def view_queue():
        """View the contents of play_queue.queue

        Creates a tabulated page containing the contents of the play_queue.queue deque.
        """

        current_track = play_queue.get_current_track()

        return render_template('table.html', title='AskNavidrome - Queued Tracks', page='queue',
                               subtitle='The tracks waiting to be played, in the order they will play.',
                               tracks=play_queue.get_current_queue(), current=current_track)

    @app.route('/history')
    def view_history():
        """View the contents of play_queue.history

        Creates a tabulated page containing the contents of the play_queue.history deque.
        """

        current_track = play_queue.get_current_track()

        return render_template('table.html', title='AskNavidrome - Track History', page='history',
                               subtitle='The tracks that have already been played, in the order they were played.',
                               tracks=play_queue.get_history(), current=current_track)

    @app.route('/buffer')
    def view_buffer():
        """View the contents of play_queue.buffer

        Creates a tabulated page containing the contents of the play_queue.buffer deque.
        """

        current_track = play_queue.get_current_track()

        return render_template('table.html', title='AskNavidrome - Buffered Tracks', page='buffer',
                               subtitle='The tracks still to be sent to Amazon, in the order they will be queued.',
                               tracks=play_queue.get_buffer(), current=current_track)


# Run web app by default when file is executed.
if __name__ == '__main__':
    # Start the web service
    app.run(host='0.0.0.0')
