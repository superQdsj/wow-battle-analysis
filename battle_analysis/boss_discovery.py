"""Identify encounter actors and spell evidence in read-only WCL pull caches."""
import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field

from . import collector, paths
from .events import Pull, has_target_hp

PULL_DIRECTORY = re.compile(r'(?P<code>[^-]+)-(?P<fight>\d+)-(?P<encounter>\d+)-(?P<pull>\d+|auto)$')
SUPPLEMENTARY_DIRECTORY = re.compile(
    r'(?:(?P<code>[^-]+)-\d+|plus\d+)-(?P<encounter>\d+)-(?:debuffs|interrupts)(?:-|$)'
)
SUPPLEMENTARY_STREAMS = ('debuffs', 'interrupts')
ACTIVITY_TYPES = {'begincast', 'cast', 'damage', 'interrupt'}
MELEE_SPELLS = {1, -8}  # Both IDs are used for WCL melee damage.
PLAYER_ENVIRONMENT_SPELLS = {145629}  # Anti-Magic Zone
REF_LIMIT = 3


def load_knowledge(path=paths.BOSS_ABILITIES):
    document = json.loads(paths.resolve(path).read_bytes())
    if document.get('schemaVersion') != 1:
        raise ValueError(f'Unsupported boss knowledge schema: {path}')
    return document


def pull_directories(encounter_id, cache):
    return sorted(path for path in paths.resolve(cache).glob(f'*-{encounter_id}-*') if path.is_dir())


def _is_friendly_actor(pull, identifier):
    return identifier in pull.party or pull.actors.get(identifier, {}).get('petOwner') in pull.party


def _read_pull(directory, encounter_id):
    match = PULL_DIRECTORY.fullmatch(directory.name)
    if match:
        sample = {'code': match['code'], 'fight': int(match['fight'])}
        if match['pull'] != 'auto':
            sample['pull'] = int(match['pull'])
    else:
        # Explicitly supplied exports can use arbitrary names.
        metadata = collector.read_report(directory/'fights.json')
        fights = [fight['id'] for fight in metadata['fights']
                  if any(pull['encounterID'] == encounter_id for pull in fight['dungeonPulls'])]
        if len(fights) != 1:
            raise ValueError(f'Expected one fight for encounter {encounter_id}: {directory}')
        sample = {'code': metadata['code'], 'fight': fights[0]}
    return Pull(collector.read_sample(directory, sample, encounter_id))


def _pilot_report_codes():
    # The older supplementary pages record fight IDs and timestamps but omit
    # the report code. The pilot manifest identifies their sample labels.
    return {row['id']: row['code'] for row in json.loads(paths.KINGS_REST_PILOT.read_bytes())}


def _supplementary_matches(pulls, directories, encounter_id=None):
    """Match one optional stream to a pull before resolving report-local actor IDs."""
    matches = defaultdict(list)
    pilot_codes = _pilot_report_codes()
    codes = {pull.meta['code'] for pull in pulls.values()}
    code_by_dir = {raw: pull.meta['code'] for raw, pull in pulls.items()}
    for directory in directories:
        named_report = SUPPLEMENTARY_DIRECTORY.match(directory.name)
        if named_report and encounter_id is not None and int(named_report['encounter']) != encounter_id:
            continue
        for stem in SUPPLEMENTARY_STREAMS:
            pages = sorted(directory.glob(f'{stem}-*.json'))
            if not pages:
                continue
            reports = [collector.read_report(path) for path in pages]
            prefix = directory.name.split('-', 1)[0]
            reported_codes = {report['code'] for report in reports if report.get('code')}
            if len(reported_codes) > 1:
                raise ValueError(f'Supplementary pages contain multiple reports: {directory}')
            hint = (code_by_dir.get(directory) or pilot_codes.get(prefix)
                    or (named_report['code'] if named_report else None) or (prefix if prefix in codes else None))
            code = next(iter(reported_codes), hint)
            rows = [row for report in reports for row in report['events']['data']]
            if not rows:
                continue
            fights = {row['fight'] for row in rows}
            if len(fights) != 1:
                raise ValueError(f'Supplementary pages contain multiple fights: {directory}')
            fight_id, = fights
            revision = reports[0].get('revision')
            candidates = [
                (raw, pull) for raw, pull in pulls.items()
                if (directory not in pulls or directory == raw)
                and (code is None or code == pull.meta['code'])
                and fight_id == pull.fight['id']
                and (pull.meta.get('revision') is None or revision is None or pull.meta['revision'] == revision)
                and any(pull.in_window(row['timestamp']) for row in rows)
            ]
            if len(candidates) > 1:
                raise ValueError(f'Ambiguous supplementary pages in {directory}: '
                                 + ', '.join(raw.name for raw, _ in candidates))
            if candidates:
                raw, pull = candidates[0]
                events, _ = collector.read_window_pages(directory, stem, fight_id,
                                                        pull.fight['startTime'], pull.fight['endTime'])
                matches[raw].append((directory, stem, [row for row in events if pull.in_window(row['timestamp'])]))
    return matches


def _qualified_rows(pull, directory, supplementary):
    # WCL can return the same row in more than one stream (for example aura
    # removals). Keep the maximum multiplicity in any one stream to preserve
    # identical simultaneous hits when they are distinct rows on the same page.
    seen = Counter()
    streams = [(directory, stem, rows) for stem, rows in pull.streams.items()]
    streams.extend(supplementary)
    for raw, stem, events in streams:
        counts = Counter()
        for event in events:
            row = {**event, 'ref': f"{raw.name}/{event['ref']}"}
            if event['type'] == 'interrupt' or stem not in {'casts-friendlies', 'casts-enemies'}:
                signature = tuple(sorted((key, value) for key, value in event.items() if key != 'ref'))
                try:
                    counts[signature] += 1
                except TypeError:
                    signature = json.dumps({key: value for key, value in event.items() if key != 'ref'},
                                           sort_keys=True)
                    counts[signature] += 1
                if counts[signature] <= seen[signature]:
                    continue
            yield stem, row
        seen |= counts


def _npc_candidates(pull, raw_dir, rows):
    fight_index = next(i for i, fight in enumerate(pull.meta['fights']) if fight is pull.fight)
    pull_index = next(i for i, entry in enumerate(pull.fight['dungeonPulls']) if entry is pull.pull)
    root = collector.EVIDENCE_ROOT
    units = {}
    for i, npc in enumerate(pull.pull.get('enemyNPCs') or []):
        actor = pull.actors.get(npc['id'], {})
        if npc['id'] == -1 or not npc['gameID'] or _is_friendly_actor(pull, npc['id']):
            continue
        ref = f'{raw_dir}/fights.json#{root}/fights/{fight_index}/dungeonPulls/{pull_index}/enemyNPCs/{i}'
        units[npc['id']] = {**npc, 'name': actor.get('name', str(npc['gameID'])),
                            'subType': actor.get('subType'), 'inEnemyNPCs': True, 'ref': ref}

    for stem, event in rows:
        for field in ('sourceID', 'targetID'):
            identifier = event.get(field)
            actor = pull.actors.get(identifier, {})
            if (identifier in units or _is_friendly_actor(pull, identifier) or not identifier or identifier < 0
                    or actor.get('gameID') == 0
                    or event.get('sourceIsFriendly' if field == 'sourceID' else 'targetIsFriendly') is True):
                continue
            enemy_source = field == 'sourceID' and (stem == 'casts-enemies' or event.get('sourceIsFriendly') is False)
            enemy_target = field == 'targetID' and event.get('targetIsFriendly') is False
            if actor.get('type') in {'NPC', 'Boss', 'Pet'} or (not actor and (enemy_source or enemy_target)):
                units[identifier] = {'id': identifier, 'gameID': actor.get('gameID'),
                                     'name': actor.get('name', f'Actor {identifier}'),
                                     'subType': actor.get('subType'), 'inEnemyNPCs': False, 'ref': event['ref']}
    return units


def _classify(pull, units, rows, encounter):
    classes = {}
    for field, label in [('bossNpcIds', 'boss'), ('encounterAddNpcIds', 'encounter_add'),
                         ('knownTrashNpcIds', 'co_pulled_trash')]:
        for identifier, unit in units.items():
            if unit['gameID'] in encounter.get(field, []):
                classes[identifier] = label, 'knowledge'

    activity, first_seen, summoned, casts = defaultdict(list), {}, {}, Counter()
    for _, event in rows:
        source, target = event.get('sourceID'), event.get('targetID')
        for identifier in (source, target):
            if identifier in units:
                first_seen.setdefault(identifier, event)
        if source in units and event['type'] in ACTIVITY_TYPES:
            activity[source].append(event)
            if event['type'] in {'begincast', 'cast'} and event.get('abilityGameID') not in MELEE_SPELLS:
                casts[source] += 1
        if event['type'] == 'summon' and target in units:
            summoned[target] = event

    for identifier, unit in units.items():
        if unit['subType'] == 'Boss':
            classes.setdefault(identifier, ('boss', 'master_data_boss'))
        elif unit['name'].casefold() == pull.pull.get('name', '').casefold():
            classes.setdefault(identifier, ('boss', 'encounter_name'))
    if units and not any(label == 'boss' for label, _ in classes.values()):
        candidates = units.keys() - classes.keys()
        if candidates:
            primary = max(candidates, key=lambda identifier: (casts[identifier], len(activity[identifier]), -identifier))
            classes[primary] = 'boss', 'highest_cast_activity'

    first_boss_cast = min((event['timestamp'] for identifier, (label, _) in classes.items() if label == 'boss'
                           for event in activity[identifier] if event['type'] in {'begincast', 'cast'}),
                          default=None)
    summon_sources = {identifier for identifier, (label, _) in classes.items() if label == 'boss'}
    for identifier, unit in units.items():
        event = first_seen.get(identifier)
        if identifier not in classes:
            summon = summoned.get(identifier)
            owner = pull.actors.get(identifier, {}).get('petOwner')
            if classes.get(owner, (None,))[0] == 'co_pulled_trash':
                classes[identifier] = 'co_pulled_trash', 'trash_owner'
            elif summon and summon.get('sourceID') in summon_sources:
                classes[identifier] = 'encounter_add', 'boss_summon'
                event = summon
            elif event and first_boss_cast is not None and event['timestamp'] > max(pull.start + 10000, first_boss_cast):
                classes[identifier] = 'encounter_add', 'first_seen_after_opener'
            elif event and activity[identifier] and activity[identifier][-1]['timestamp'] <= pull.start + pull.duration / 2:
                classes[identifier] = 'co_pulled_trash', 'early_activity'
            else:
                classes[identifier] = 'co_pulled_trash', 'unclassified_encounter_relationship'
        unit['classification'], unit['classificationBasis'] = classes[identifier]
        if event:
            unit['firstSeenOffsetMs'] = pull.offset(event['timestamp'])
            unit['firstSeenRef'] = event['ref']
    return units


@dataclass
class PullDiscovery:
    raw_dir: str
    pull: Pull
    npcs: dict
    supplementary: dict
    spell_events: list = field(default_factory=list)
    activity: list = field(default_factory=list)
    melee: Counter = field(default_factory=Counter)
    melee_refs: list = field(default_factory=list)
    player_excluded: Counter = field(default_factory=Counter)
    player_refs: list = field(default_factory=list)
    player_environment_events: list = field(default_factory=list)
    health_snapshots: list = field(default_factory=list)

    @property
    def pull_id(self):
        return self.raw_dir.rsplit('/', 1)[-1]


def discover_pull(pull, directory, encounter, supplementary=()):
    """Collect traceable observations in one pull without changing raw event objects."""
    raw_dir = directory.name
    rows = sorted(_qualified_rows(pull, directory, supplementary), key=lambda row: row[1]['timestamp'])
    units = _classify(pull, _npc_candidates(pull, raw_dir, rows), rows, encounter)
    player_environment = PLAYER_ENVIRONMENT_SPELLS | set(encounter.get('playerEnvironmentSpellIds', []))
    supplementary_paths = defaultdict(set)
    for directory_path, stem, _ in supplementary:
        supplementary_paths[stem].add(paths.display(directory_path))
    result = PullDiscovery(paths.display(directory), pull, units,
                           {stem: sorted(values) for stem, values in sorted(supplementary_paths.items())})
    health_targets = set(encounter.get('healingTargetNpcIds', []))
    for stem, event in rows:
        kind = event['type']
        if health_targets and stem == 'healing' and kind == 'heal' and has_target_hp(event):
            target = event.get('targetID')
            npc_id = pull.actors.get(target, {}).get('gameID')
            if npc_id in health_targets:
                hp, maximum = event['hitPoints'], event['maxHitPoints']
                result.health_snapshots.append({
                    'offsetMs': pull.offset(event['timestamp']), 'targetId': target, 'targetNpcGameId': npc_id,
                    'targetInstance': event.get('targetInstance'), 'hitPoints': hp, 'maxHitPoints': maximum,
                    'healthPercent': round(100 * hp / maximum, 2), 'ref': event['ref'],
                })
        source = event.get('sourceID')
        npc = units.get(source)
        friendly = _is_friendly_actor(pull, source)
        environment = source == -1 or (source in pull.actors and pull.actors[source].get('gameID') == 0
                                        and not friendly)
        spell = event.get('abilityGameID')
        owner_instance = event.get('sourceInstance')
        owner_marker = event.get('sourceMarker')
        # A friendly interrupt also provides evidence for the enemy spell it stopped.
        interrupted = kind == 'interrupt' and event.get('targetID') in units and event.get('extraAbilityGameID')
        if interrupted:
            npc = units[event['targetID']]
            spell = event['extraAbilityGameID']
            owner_instance = event.get('targetInstance')
            owner_marker = event.get('targetMarker')
        if npc is not None:
            classification, npc_id, owner = npc['classification'], npc['gameID'], npc['id']
            if owner_instance is None and npc.get('minimumInstanceID') == npc.get('maximumInstanceID'):
                owner_instance = npc.get('minimumInstanceID')
        elif environment and spell not in player_environment:
            classification, npc_id, owner = 'environment', 0, source
        else:
            if environment or friendly:
                result.player_excluded[kind] += 1
                if len(result.player_refs) < REF_LIMIT:
                    result.player_refs.append(event['ref'])
            if environment and spell in player_environment:
                result.player_environment_events.append((spell, kind, event['ref']))
            continue
        if spell is None:
            continue
        observation = {key: event[key] for key in ('type', 'ref', 'sourceID', 'targetID', 'abilityGameID',
                                                    'extraAbilityGameID') if key in event}
        observation.update(offsetMs=pull.offset(event['timestamp']), spellId=spell, ownerId=owner,
                           ownerInstance=owner_instance, sourceNpcGameId=npc_id, sourceClass=classification)
        if owner_marker is not None:
            observation['ownerMarker'] = owner_marker
        if npc is not None and kind in ACTIVITY_TYPES:
            result.activity.append(observation)
        if spell in MELEE_SPELLS:
            result.melee[classification] += 1
            if len(result.melee_refs) < REF_LIMIT:
                result.melee_refs.append(event['ref'])
        else:
            result.spell_events.append(observation)
    return result


def load_pulls(encounter_id, directories, encounter, *, supplementary_dirs=()):
    directories = sorted({paths.resolve(directory).resolve() for directory in directories})
    if not directories:
        raise ValueError(f'No cached pulls for encounter {encounter_id}')
    pulls = {directory: _read_pull(directory, encounter_id) for directory in directories}
    identities = {(pull.meta['code'], pull.fight['id'], pull.pull['id']) for pull in pulls.values()}
    if len(identities) != len(pulls):
        raise ValueError('The same report, fight and pull was supplied more than once')
    supplementary = sorted({paths.resolve(directory).resolve() for directory in supplementary_dirs})
    if len({directory.name for directory in set(directories + supplementary)}) != len(set(directories + supplementary)):
        raise ValueError('Raw cache directories must have unique names for evidence refs')
    matches = _supplementary_matches(pulls, supplementary, encounter_id) if supplementary else {}
    return [discover_pull(pull, raw, encounter, matches.get(raw, ())) for raw, pull in pulls.items()]


def _spell_stats(observations, total_pulls):
    refs = defaultdict(list)
    offsets = defaultdict(list)
    for pull_id, event in observations:
        kind = event['type']
        offsets[pull_id].append(event['offsetMs'])
        if len(refs[kind]) < REF_LIMIT:
            refs[kind].append(event['ref'])
    first = [min(values) for values in offsets.values()]
    last = [max(values) for values in offsets.values()]
    npc_ids = {event['sourceNpcGameId'] for _, event in observations}
    return {
        'sourceNpcGameIds': sorted(npc_ids - {None}),
        'sourceClasses': sorted({event['sourceClass'] for _, event in observations}),
        'eventTypeCounts': dict(sorted(Counter(event['type'] for _, event in observations).items())),
        'pullsObserved': len(offsets), 'totalPulls': total_pulls,
        'firstOffsetMsRange': [min(first), max(first)] if first else None,
        'lastOffsetMsRange': [min(last), max(last)] if last else None,
        'sampleRefsByEventType': dict(sorted(refs.items())),
    }


def matches_ability_source(event, ability):
    sources = ability.get('sourceNpcIds')
    role = ability.get('sourceRole')
    return ((sources is None or event['sourceNpcGameId'] in sources)
            and (role is None or event['sourceClass'] == role))


def summarize(pulls, encounter):
    spells, creatures = defaultdict(list), defaultdict(list)
    names, schools = {}, {}
    melee, player = Counter(), Counter()
    melee_refs, player_refs = [], []
    player_environment_counts, player_environment_refs = defaultdict(Counter), defaultdict(list)
    for sample in pulls:
        for npc in sample.npcs.values():
            creatures[npc['gameID'], npc['name'], npc['classification']].append((sample.pull_id, npc))
        names.update(sample.pull.names)
        schools.update(sample.pull.schools)
        for event in sample.spell_events:
            spells[event['spellId']].append((sample.pull_id, event))
        melee.update(sample.melee)
        player.update(sample.player_excluded)
        melee_refs.extend(sample.melee_refs)
        player_refs.extend(sample.player_refs)
        for spell, kind, ref in sample.player_environment_events:
            player_environment_counts[spell][kind] += 1
            if len(player_environment_refs[spell]) < REF_LIMIT:
                player_environment_refs[spell].append(ref)

    total = len(pulls)
    known_trash = encounter.get('knownTrashAbilities', {})
    spell_rows = [{
        'abilityGameID': spell, 'name': names.get(spell, known_trash.get(str(spell), {}).get('name', str(spell))),
        'school': schools.get(spell), **_spell_stats(spells[spell], total),
    } for spell in sorted(spells)]
    npc_rows = [{
        'npcGameId': npc_id, 'name': name, 'classification': classification,
        'pullsObserved': len({pull_id for pull_id, _ in records}), 'totalPulls': total,
        'sampleRefs': [npc['ref'] for _, npc in records[:REF_LIMIT]],
    } for (npc_id, name, classification), records in
        sorted(creatures.items(), key=lambda item: (item[0][0] is None, item[0][0] or 0, item[0][1:]))]
    discovery = {
        'totalPulls': total, 'npcs': npc_rows, 'spells': spell_rows,
        'melee': {'eventCount': melee.total(), 'countsBySourceClass': dict(sorted(melee.items())),
                  'sampleRefs': melee_refs[:REF_LIMIT]},
        'playerExcluded': {'classification': 'player_excluded', 'eventCount': player.total(),
                           'eventTypeCounts': dict(sorted(player.items())), 'sampleRefs': player_refs[:REF_LIMIT],
                           'environmentSpells': [
                               {'abilityGameID': spell, 'name': names.get(spell, str(spell)),
                                'eventTypeCounts': dict(sorted(counts.items())),
                                'sampleRefs': player_environment_refs[spell]}
                               for spell, counts in sorted(player_environment_counts.items())
                           ]},
    }

    crosswalk, mapped_refs = [], set()
    for key, ability in encounter.get('abilities', {}).items():
        ids = ability['spellIds']
        npcs = set(ability.get('npcIds', []))
        records = [(pull_id, npc) for (game_id, _, _), values in creatures.items() if game_id in npcs
                   for pull_id, npc in values if npc['inEnemyNPCs']]
        observations = [row for spell in ids for row in spells[spell] if matches_ability_source(row[1], ability)]
        if not ids and npcs:
            observations.extend(row for values in spells.values()
                                for row in values if row[1]['sourceNpcGameId'] in npcs)
        mapped_refs.update(event['ref'] for _, event in observations)
        if observations:
            status, reason = 'matched_observed', 'Matched enemy or environment event evidence.'
        elif records:
            status, reason = 'matched_unit_only', 'Present in enemyNPCs metadata with no outgoing spell events.'
        else:
            status = 'not_observed_in_sample'
            reason = 'No matching events or encounter unit metadata in the sampled caches.'
        reason = f"{reason} {ability['note']}" if ability.get('note') else reason
        stats = _spell_stats(observations, total)
        if not observations:
            stats['pullsObserved'] = len({pull_id for pull_id, _ in records})
        crosswalk.append({
            'canonicalKey': key, **ability, 'status': status, 'reason': reason,
            'observedSpellIds': sorted({event['spellId'] for _, event in observations}),
            **stats, 'unitPullsObserved': len({pull_id for pull_id, _ in records}),
            'unitSampleRefs': [npc['ref'] for _, npc in records[:REF_LIMIT]],
        })
    for spell in spell_rows:
        spell_id = spell['abilityGameID']
        unmatched = [row for row in spells[spell_id] if row[1]['ref'] not in mapped_refs]
        if unmatched:
            trash = known_trash.get(str(spell_id))
            crosswalk.append({
                'canonicalKey': None, 'canonicalName': spell['name'], 'spellIds': [spell_id],
                'observedSpellIds': [spell_id], 'status': 'unmapped_discovered', **spell,
                **_spell_stats(unmatched, total),
                'reason': ('Known co-pulled trash ability.' if trash is not None
                           else 'Observed spell has no encounter journal mapping.'),
            })
            if trash and trash.get('wowheadUrl'):
                crosswalk[-1]['wowheadUrl'] = trash['wowheadUrl']
    return discovery, crosswalk
