"""Event selection and the pull window shared by every analysis.

``loaded`` is the tuple returned by ``collector.read_sample``:
``(meta, fight, pull, master, streams)``. ``Pull`` exposes the facts each
pipeline used to rebuild by hand: the party with specs, actor and ability
names, and the boss window (``pull.startTime``–``pull.endTime``) used for
offsets and truncation.
"""
from collections import defaultdict


class Pull:
    """Read-only view of one cached boss pull."""

    def __init__(self, loaded):
        self.meta, self.fight, self.pull, self.master, self.streams = loaded
        self.start, self.end = self.pull['startTime'], self.pull['endTime']
        self.names = {ability['gameID']: ability['name'] for ability in self.master['abilities']}
        self.actors = {actor['id']: actor for actor in self.master['actors']}
        self.party = party(self.fight, self.actors)
        self.schools = schools(self.master)

    @property
    def duration(self):
        return self.end - self.start

    def offset(self, stamp):
        """Milliseconds since the pull start; ``None`` stays ``None``."""
        return None if stamp is None else stamp - self.start

    def in_window(self, stamp):
        return self.start <= stamp <= self.end

    def player_casts(self, kind='cast'):
        return [event for event in self.streams['casts-friendlies']
                if event['type'] == kind and event['sourceID'] in self.party]

    def casts_by_source(self):
        return by_field(self.player_casts(), 'sourceID')


def party(fight, actors):
    """Friendly players with their spec, in fight order. ``actors`` is keyed by actor ID."""
    return {actor_id: {**actors[actor_id], 'spec': spec}
            for actor_id, spec in zip(fight['friendlyPlayers'], fight['friendlySpecs'], strict=True)}


def schools(master):
    """Ability ID → WCL school bitmask from master data (``type``); unparsable types are left out."""
    found = {}
    for ability in master['abilities']:
        try:
            found[ability['gameID']] = int(ability.get('type'))
        except (TypeError, ValueError):
            continue
    return found


def by_field(events, name):
    grouped = defaultdict(list)
    for event in events:
        grouped[event[name]].append(event)
    return grouped


def has_target_hp(event):
    """Return True only when the event carries valid target hitPoints and maxHitPoints."""
    expected_actor = 1 if event.get('sourceID') == event.get('targetID') else 2
    max_hp = event.get('maxHitPoints')
    return (
        event.get('resourceActor') == expected_actor
        and 'hitPoints' in event
        and 'maxHitPoints' in event
        and event['hitPoints'] is not None
        and max_hp is not None
        and max_hp > 0
    )
