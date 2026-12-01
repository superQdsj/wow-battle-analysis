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

    def party_buffs(self):
        return [event for event in self.streams['buffs'] if event['targetID'] in self.party]

    def spec_of(self, actor_id):
        return self.party[actor_id]['spec'] if actor_id in self.party else None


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


def select(stream, kind, sources, abilities, targets=None):
    """Events of one type from ``sources`` with ``abilities``, optionally onto ``targets``."""
    return [row for row in stream if row['type'] == kind and row['sourceID'] in sources
            and row['abilityGameID'] in abilities and (targets is None or row['targetID'] in targets)]


def by_field(events, name):
    grouped = defaultdict(list)
    for event in events:
        grouped[event[name]].append(event)
    return grouped


def hit_batches(hits, tolerance=80):
    """Observed timestamp batches per (source, ability), anchored at each batch's first hit.

    These are batches, not mechanic pulses: a DoT's ticks form batches too.
    """
    groups = []
    last = {}
    for hit in hits:
        key = hit['sourceID'], hit['abilityGameID']
        group = last.get(key)
        if group is None or hit['timestamp'] - group[0]['timestamp'] > tolerance:
            group = []
            groups.append(group)
            last[key] = group
        group.append(hit)
    return groups


def hit_amount(hit):
    """Damage that reached the player, absorbed or not."""
    return hit.get('amount', 0) + hit.get('absorbed', 0)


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


def is_lethal_damage(event):
    """True when a damage event has overkill or drops valid target HP to 0 with positive damage."""
    if (event.get('overkill') or 0) > 0:
        return True
    return has_target_hp(event) and event['hitPoints'] == 0 and (event.get('amount') or 0) > 0
