from collections import deque
from copy import deepcopy
import logging
import random
from typing import Union

from .track import Track


class MediaQueue:
    """ The MediaQueue class

    This class provides a queue based on a Python deque.  This is used to store
    the tracks in the current play queue
    """

    def __init__(self) -> None:
        """
        :return: None
        """

        self.logger = logging.getLogger(__name__)
        """Logger"""

        self.queue: deque = deque()
        """Deque containing tracks still to be played"""

        self.history: deque = deque()
        """Deque to hold tracks that have already been played"""

        self.buffer: deque = deque()
        """Deque to contain the list of tracks to be enqueued

        This deque is created from self.queue when actions such as next or
        previous are performed.  This is because Amazon can send the
        PlaybackNearlyFinished request early.  Without self.buffer, this would
        change self.current_track causing us to lose the real position of the
        queue.
        """

        self.current_track: Track = Track()
        """Property to hold the current track object"""

        self.shuffle_enabled: bool = False
        """Flag to indicate whether the queue plays in randomised order"""

        self.loop_queue: bool = False
        """Flag to indicate whether the queue repeats when it is exhausted"""

        self.loop_track: bool = False
        """Flag to indicate whether the current track repeats when it finishes"""

        self.next_track_queued: bool = False
        """Flag to indicate whether a track is already queued up to play after the current track"""

    def get_current_track(self) -> Track:
        """Method to return current_track attribute

        Added to allow access to the current_track object while using BaseManager
        for multi threading, as BaseManager does not allow access to class
        attributes / properties

        :return: A Track object representing the current playing audio track
        :rtype: Track
        """
        return self.current_track

    def set_current_track_offset(self, offset: int) -> None:
        """Method to set the offset of the current track in milliseconds

        Set the offset for the current track in milliseconds.  This is used
        when resuming a paused track to ensure the track isn't played from
        the beginning again.

        :param offset: The track offset in milliseconds
        :type offset: int
        """

        self.current_track.offset = offset

    def get_current_queue(self) -> deque:
        """Get the current queue

        Returns a deque containing the current queue of music to be played

        :return: The current queue
        :rtype: deque
        """

        return self.queue

    def get_buffer(self) -> deque:
        """Get the buffer

        Returns a deque containing the current buffer

        :return: The current buffer
        :rtype: deque
        """

        return self.buffer

    def get_history(self) -> deque:
        """Get history

        Returns a deque of tracks that have already been played

        :return: A deque container tracks that have already been played
        :rtype: deque
        """

        return self.history

    def add_track(self, track: Track) -> None:
        """Add tracks to the queue

        When randomised play order is enabled the track is inserted at a random
        position in the queue so that the play order stays randomised as more
        tracks are added.

        :param Track track: A Track object containing details of the track to be played
        :return: None
        """

        self.logger.debug('In add_track()')

        if self.shuffle_enabled and self.queue:
            # Insert the track at a random position in the queue
            self.queue.insert(random.randrange(len(self.queue) + 1), track)
        else:
            # Add the new track to the end of the queue
            self.queue.append(track)

        # Ensure the previous_id attribute is set on every track
        self._sync_previous_ids()

        self.logger.debug(f'In add_track() - there are {len(self.queue)} tracks in the queue')

    def shuffle(self) -> None:
        """Shuffle the queue

        Shuffles the queue and resets the previous track IDs required for the ENQUEUE PlayBehaviour

        :return: None
        """

        self.logger.debug('In shuffle()')

        # Randomise the order of the tracks in the queue
        tracks = list(self.queue)
        random.shuffle(tracks)
        self.queue = deque(tracks)

        # Reset the previous track IDs
        self._sync_previous_ids()

    def set_shuffle_enabled(self, enabled: bool) -> None:
        """Enable or disable randomised play order

        Enabling randomised play order immediately shuffles the tracks that are
        still waiting to be played.

        :param enabled: True to play the queue in randomised order, False to play it in order
        :type enabled: bool
        :return: None
        """

        self.logger.debug(f'In set_shuffle_enabled() - enabled: {enabled}')

        self.shuffle_enabled = enabled

        if enabled:
            self.shuffle()

    def get_shuffle_enabled(self) -> bool:
        """Method to return the shuffle_enabled attribute

        Added to allow access to the shuffle_enabled attribute while using BaseManager
        for multi threading, as BaseManager does not allow access to class
        attributes / properties

        :return: True if the queue plays in randomised order
        :rtype: bool
        """

        return self.shuffle_enabled

    def set_loop_queue(self, enabled: bool) -> None:
        """Enable or disable looping of the queue

        :param enabled: True to repeat the queue when it is exhausted, False to stop at the end
        :type enabled: bool
        :return: None
        """

        self.logger.debug(f'In set_loop_queue() - enabled: {enabled}')

        self.loop_queue = enabled

    def get_loop_queue(self) -> bool:
        """Method to return the loop_queue attribute

        Added to allow access to the loop_queue attribute while using BaseManager
        for multi threading, as BaseManager does not allow access to class
        attributes / properties

        :return: True if the queue repeats when it is exhausted
        :rtype: bool
        """

        return self.loop_queue

    def set_loop_track(self, enabled: bool) -> None:
        """Enable or disable looping of the current track

        :param enabled: True to repeat the current track, False to continue with the queue
        :type enabled: bool
        :return: None
        """

        self.logger.debug(f'In set_loop_track() - enabled: {enabled}')

        self.loop_track = enabled

    def get_loop_track(self) -> bool:
        """Method to return the loop_track attribute

        Added to allow access to the loop_track attribute while using BaseManager
        for multi threading, as BaseManager does not allow access to class
        attributes / properties

        :return: True if the current track repeats when it finishes
        :rtype: bool
        """

        return self.loop_track

    def set_next_track_queued(self, queued: bool) -> None:
        """Set whether a track is already queued up to play after the current track

        :param queued: True when a track has been queued up on the device, False when the queued tracks have been discarded or started playing
        :type queued: bool
        :return: None
        """

        self.logger.debug(f'In set_next_track_queued() - queued: {queued}')

        self.next_track_queued = queued

    def get_next_track_queued(self) -> bool:
        """Method to return the next_track_queued attribute

        Added to allow access to the next_track_queued attribute while using BaseManager
        for multi threading, as BaseManager does not allow access to class
        attributes / properties

        :return: True when a track is already queued up to play after the current track
        :rtype: bool
        """

        return self.next_track_queued

    def get_next_track(self) -> Track:
        """Get the next track

        Get the next track from self.queue and add it to the history deque.
        When looping of the queue is enabled and the queue has been played to
        the end, the queue is filled again with the tracks that have already
        been played.

        :return: The next track object
        :rtype: Track
        """

        self.logger.debug('In get_next_track()')

        # The track that was queued up has started playing
        self.next_track_queued = False

        if self.current_track.id == '' or self.current_track.id is None:
            # This is the first track
            self.current_track = self.queue.popleft()
        else:
            # This is not the first track
            self.history.append(self.current_track)

            if not self.queue and self.loop_queue:
                # The queue has been played to the end, play it all again
                self.queue.extend(self.history)
                self.history.clear()

            self.current_track = self.queue.popleft()

        # Set the buffer to match the queue
        self.sync()

        return self.current_track

    def get_previous_track(self) -> Track:
        """Get the previous track

        Get the last track added to the history deque and
        add it to the front of the play queue

        :return: The previous track object
        :rtype: Track
        """

        self.logger.debug('In get_previous_track()')

        # The queued tracks are discarded when the previous track is played
        self.next_track_queued = False

        # Return the current track to the queue
        self.queue.appendleft(self.current_track)

        # Set the new current track
        self.current_track = self.history.pop()

        # Set the buffer to match the queue
        self.sync()

        return self.current_track

    def enqueue_next_track(self) -> Union[Track, None]:
        """Get the next track to queue up for playback

        Get the next track without updating the current track attribute.  This
        allows Amazon to send the PlaybackNearlyFinished request early to queue
        the next track while maintaining the playlist.  The track is remembered
        as queued up so that it is never queued twice.

        When looping of the current track is enabled the current track is
        returned again.  When looping of the queue is enabled and the queue has
        been played to the end, the track that started the queue is returned
        again.

        :return: The next track to be played, or None when there is nothing to queue up
        :rtype: Track | None
        """

        self.logger.debug('In enqueue_next_track()')

        if self.next_track_queued:
            # A track is already queued up to play after the current track
            return None

        if self.loop_track and self.current_track.id:
            # Queue the current track again so that it repeats
            next_track = deepcopy(self.current_track)
        elif self.buffer:
            next_track = self.buffer.popleft()
        elif self.loop_queue and (self.history or self.current_track.id):
            # The queue has been played to the end, the next pass through the
            # queue starts with the track that was played first
            next_track = deepcopy(self.history[0] if self.history else self.current_track)
        else:
            # There is nothing left to queue up
            return None

        # The track will be queued to play after the track that is playing now
        next_track.previous_id = self.current_track.id

        self.next_track_queued = True

        return next_track

    def _sync_previous_ids(self) -> None:
        """Set the previous_id attribute of every track in the queue

        The previous_id of each track is set to the ID of the track that plays
        before it.  This is the expected previous token required by the
        ENQUEUE PlayBehaviour.  The first track in the queue follows the track
        that is currently playing.

        :return: None
        """

        previous_id = self.current_track.id if self.current_track.id else ''

        for track in self.queue:
            track.previous_id = previous_id
            previous_id = track.id

    def clear(self) -> None:
        """Clear queue, history and buffer deques

        The playing modes keep their state.

        :return: None
        """

        self.logger.debug('In clear()')
        self.queue.clear()
        self.history.clear()
        self.buffer.clear()
        self.next_track_queued = False

    def get_queue_count(self) -> int:
        """Get the number of tracks in the queue

        :return: The number of tracks in the queue deque
        :rtype: int
        """

        self.logger.debug('In get_queue_count()')
        return len(self.queue)

    def get_history_count(self) -> int:
        """Get the number of tracks in the history deque

        :return: The number of tracks in the history deque
        :rtype: int
        """

        self.logger.debug('In get_history_count()')
        return len(self.history)

    def sync(self) -> None:
        """Synchronise the buffer with the queue

        Overwrite the buffer with the current queue.
        This is useful when pausing or stopping to ensure
        the resulting PlaybackNearlyFinished request gets
        the correct.  In practice this will have already
        queued and there for missing from the current buffer

        :return: None
        """

        self.buffer = deepcopy(self.queue)
