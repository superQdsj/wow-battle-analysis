"""Collect WCL v2 raw pages for one dungeon boss pull."""
from pathlib import Path
import json
import os
from tempfile import TemporaryDirectory
from time import sleep
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from . import paths


HOST = 'https://www.warcraftlogs.com'
FIGHTS = '''query($code:String!,$fight:Int!){reportData{report(code:$code){
    code title startTime endTime revision
    fights(fightIDs:[$fight]){id name encounterID startTime endTime kill keystoneLevel
        friendlyPlayers friendlySpecs dungeonPulls{id name encounterID startTime endTime kill
            enemyNPCs{id gameID minimumInstanceID maximumInstanceID}}}
}}}'''
MASTER = '''query($code:String!){reportData{report(code:$code){
    revision masterData{logVersion gameVersion lang actors{id gameID name type subType petOwner server}
        abilities{gameID name type}}
}}}'''
EVENTS = '''query($code:String!,$fight:Int!,$start:Float!,$end:Float!,$type:EventDataType!,
                  $side:HostilityType,$resources:Boolean!){reportData{report(code:$code){
    revision events(fightIDs:[$fight],startTime:$start,endTime:$end,dataType:$type,
             hostilityType:$side,includeResources:$resources,useActorIDs:true,useAbilityIDs:true,limit:10000){
        data nextPageTimestamp
    }
}}}'''
STREAMS = (
    ('casts-friendlies', 'Casts', 'Friendlies', False),
    ('casts-enemies', 'Casts', 'Enemies', False),
    ('damage-taken', 'DamageTaken', 'Friendlies', True),
    ('buffs', 'Buffs', None, False),
    ('healing', 'Healing', None, True),
)

EVIDENCE_ROOT = '/data/reportData/report'


def read_report(path):
    return json.loads(path.read_bytes())['data']['reportData']['report']


def next_event_cursor(page, cursor, stop):
    following = page['nextPageTimestamp']
    if following is not None and not cursor < following <= stop:
        raise ValueError('Invalid pagination cursor')
    return following


def load_events(raw, *metadata_revisions):
    streams = {}
    revisions = set(metadata_revisions)
    for stem, *_ in STREAMS:
        records = []
        pages = sorted(raw.glob(f'{stem}-*.json'), key=lambda p: int(p.stem.rsplit('-', 1)[1]))
        if not pages:
            raise ValueError(f'Missing stream {stem}')
        cursor = None
        for page, path in enumerate(pages, 1):
            if path.name != f'{stem}-{page:02}.json' or (page > 1 and cursor is None):
                raise ValueError(f'Unexpected page {path}')
            report = read_report(path)
            revisions.add(report.get('revision'))
            event_page = report['events']
            for row, event in enumerate(event_page['data']):
                if page > 1 and event['timestamp'] < cursor:
                    raise ValueError(f'Event before cursor: {path} row {row}')
                records.append({**event, 'ref':f'{path.name}#{EVIDENCE_ROOT}/events/data/{row}'})
            following = event_page['nextPageTimestamp']
            if following is not None and cursor is not None and following <= cursor:
                raise ValueError(f'Non-increasing page cursor: {path}')
            cursor = following
        if cursor is not None:
            raise ValueError(f'Incomplete stream {stem}')
        streams[stem] = sorted(records, key=lambda event: event['timestamp'])
    if len(revisions) > 1:
        raise ValueError(f'Inconsistent WCL revisions in {raw}: {revisions}')
    return streams


def read_window_pages(directory, stem, fight_id, start, stop, *, revision=None):
    """Read one paginated event stream collected for the window ``start``..``stop``.

    Used for supplementary caches such as the friendly casts between two bosses.
    Pages must be numbered consecutively, belong to ``fight_id``, stay inside the
    window, advance the cursor and share one log revision (``revision`` when given).
    Returns ``(events, revision)``; each event carries its ``ref``.
    """
    pages = sorted(directory.glob(f'{stem}-*.json'), key=lambda path: int(path.stem.rsplit('-', 1)[1]))
    if not pages:
        raise ValueError(f'Missing {stem} pages: {directory}')
    cursor = start
    events = []
    revisions = set()
    for number, path in enumerate(pages, 1):
        if cursor is None or path.name != f'{stem}-{number:02}.json':
            raise ValueError(f'Unexpected window page {path}')
        report = read_report(path)
        revisions.add(report.get('revision'))
        if revision is not None and report.get('revision') != revision:
            raise ValueError(f'Window page revision differs from the report: {path}')
        paginator = report['events']
        for index, event in enumerate(paginator['data']):
            if event['fight'] != fight_id or not cursor <= event['timestamp'] <= stop:
                raise ValueError(f'Out-of-window event at {path}:{index}')
            events.append({**event, 'ref': f'{path.name}#{EVIDENCE_ROOT}/events/data/{index}'})
        following = paginator['nextPageTimestamp']
        if following is not None and not cursor < following <= stop:
            raise ValueError(f'Invalid window cursor at {path}')
        cursor = following
    if cursor is not None or len(revisions) != 1:
        raise ValueError(f'Incomplete or inconsistent window pages: {directory}')
    return events, next(iter(revisions))


class PullSelectionError(ValueError):
    pass


def choose_pull(report, fight_id, pull_id, encounter_id):
    fights = [fight for fight in report['fights'] if fight['id'] == fight_id]
    if len(fights) != 1:
        raise ValueError(f'Expected one fight with ID {fight_id}')
    fight, = fights
    choices = [pull for pull in fight['dungeonPulls'] if pull['encounterID'] == encounter_id
               and (pull_id is None or pull['id'] == pull_id)]
    if pull_id is None and len(choices) > 1:
        kills = [pull for pull in choices if pull['kill']]
        if len(kills) == 1:
            return fight, kills[0]
    if len(choices) != 1:
        raise PullSelectionError(
            f"Expected one boss pull. Candidate IDs: {[p['id'] for p in choices]}. Set pull in the manifest.")
    return fight, choices[0]


RANKINGS = '''query($encounter:Int!,$page:Int!){worldData{encounter(id:$encounter){
    id name fightRankings(page:$page)
}}}'''


class WCL:
    def __init__(self):
        self.token = None

    def query(self, statement, variables):
        if self.token is None:
            credentials = ['WCL_CLIENT_ID', 'WCL_CLIENT_SECRET']
            if not all(os.environ.get(key) for key in credentials):
                raise ValueError('An uncached WCL request requires WCL_CLIENT_ID and WCL_CLIENT_SECRET')
            body = urlencode({'grant_type':'client_credentials', 'client_id':os.environ[credentials[0]],
                              'client_secret':os.environ[credentials[1]]}).encode()
            self.token = json.loads(request_bytes(Request(HOST+'/oauth/token', body)))['access_token']
        payload = json.dumps({'query':statement,'variables':variables}).encode()
        request = Request(HOST+'/api/v2/client', payload,
                          {'Authorization':'Bearer '+self.token,'Content-Type':'application/json'})
        body = request_bytes(request)
        document = json.loads(body)
        if document.get('errors'):
            raise ValueError(f"WCL GraphQL error: {document['errors']}")
        return document['data'], body

    def collect(self, code, fight_id, encounter_id, path, pull_id):
        def report(statement, variables, filename):
            data, body = self.query(statement, variables)
            result = data['reportData']['report']
            if result is None:
                raise ValueError(f'WCL did not return report {code}')
            (path/filename).write_bytes(body)
            return result

        metadata = report(FIGHTS, {'code':code,'fight':fight_id}, 'fights.json')
        if metadata['code'] != code:
            raise ValueError(f'WCL returned a different report for {code}')
        _, pull = choose_pull(metadata, fight_id, pull_id, encounter_id)
        revisions = {metadata['revision'], report(MASTER, {'code':code}, 'master-data.json')['revision']}
        for stem, kind, side, resources in STREAMS:
            cursor, stop, page = pull['startTime'], pull['endTime'], 1
            while True:
                filename = f'{stem}-{page:02}.json'
                record = report(EVENTS, {'code':code,'fight':fight_id,'start':cursor,'end':stop,
                                         'type':kind,'side':side,'resources':resources}, filename)
                revisions.add(record['revision'])
                next_cursor = next_event_cursor(record['events'], cursor, stop)
                if next_cursor is None:
                    break
                cursor, page = next_cursor, page+1
        if len(revisions) != 1:
            raise ValueError(f'Report changed during collection: {revisions}')

    def ranking_page(self, encounter_id, number, cache):
        path = cache/f'rankings-{encounter_id}'/f'page-{number:04}.json'
        if path.is_file():
            rankings = json.loads(path.read_bytes())
        else:
            data, _ = self.query(RANKINGS, {'encounter':encounter_id,'page':number})
            encounter = data['worldData']['encounter']
            if not encounter or encounter['id'] != encounter_id:
                raise ValueError(f'WCL did not return ranking encounter {encounter_id}')
            rankings = encounter['fightRankings']
            if rankings['page'] != number:
                raise ValueError(f'WCL returned the wrong rankings page for {number}')
            path.parent.mkdir(parents=True, exist_ok=True)
            with TemporaryDirectory(dir=path.parent) as staging:
                pending = Path(staging)/path.name
                pending.write_text(json.dumps(rankings, ensure_ascii=False))
                pending.replace(path)
        if rankings['page'] != number:
            raise ValueError(f'Wrong rankings page in cache: {path}')
        return rankings


def request_bytes(request):
    for attempt in range(3):
        try:
            with urlopen(request, timeout=60) as response:
                return response.read()
        except HTTPError as error:
            if error.code not in {429, 500, 502, 503, 504} or attempt == 2:
                raise
            retry = error.headers.get('Retry-After', '')
            sleep(min(30, int(retry)) if retry.isdecimal() else 2**attempt)
        except (URLError, TimeoutError):
            if attempt == 2:
                raise
            sleep(2**attempt)


def read_sample(raw, sample, encounter_id):
    metadata = read_report(raw/'fights.json')
    if metadata['code'] != sample['code']:
        raise ValueError(f"Cache report does not match {sample['code']}: {raw}")
    fight, pull = choose_pull(metadata, sample['fight'], sample.get('pull'), encounter_id)
    master = read_report(raw/'master-data.json')
    streams = load_events(raw, metadata.get('revision'), master.get('revision'))
    if any(event['fight'] != fight['id'] or not pull['startTime'] <= event['timestamp'] <= pull['endTime']
           for events in streams.values() for event in events):
        raise ValueError(f'Cache events are outside the selected pull: {raw}')
    return metadata, fight, pull, master['masterData'], streams


def cached_sample(client, sample, encounter_id, cache, root, offline):
    legacy = paths.resolve(sample['raw'], root) if sample.get('raw') else None
    if legacy is not None and legacy.exists():
        return legacy, read_sample(legacy, sample, encounter_id)
    code, fight, pull = sample['code'], sample['fight'], sample.get('pull')
    path = cache/f"{code}-{fight}-{encounter_id}-{pull if pull is not None else 'auto'}"
    if path.exists():
        return path, read_sample(path, sample, encounter_id)
    if offline:
        raise ValueError(f"Missing raw cache for {code} fight {fight}: {path}")
    cache.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=cache) as staging:
        pending = Path(staging)/'raw'
        pending.mkdir()
        client.collect(code, fight, encounter_id, pending, pull)
        loaded = read_sample(pending, sample, encounter_id)
        try:
            pending.rename(path)
        except OSError:
            if path.is_dir():
                return path, read_sample(path, sample, encounter_id)
            raise
    return path, loaded
