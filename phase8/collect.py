"""Collect WCL v2 raw pages for one dungeon boss pull."""
import argparse
from pathlib import Path
import json
import os
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from mechanics import CONFIG, encounter, read_config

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

def choose_pull(report, pull_id, encounter_id):
    fight, = report['fights']
    choices = [pull for pull in fight['dungeonPulls'] if pull['encounterID'] == encounter_id
               and (pull_id is None or pull['id'] == pull_id)]
    if len(choices) != 1:
        raise ValueError(f"Expected one dungeon boss pull, found IDs {[p['id'] for p in choices]}. Use --pull to select an attempt.")
    pull, = choices
    return fight, pull

def auth_token():
    body = urlencode({'grant_type':'client_credentials', 'client_id':os.environ['WCL_CLIENT_ID'],
                      'client_secret':os.environ['WCL_CLIENT_SECRET']}).encode()
    with urlopen(HOST+'/oauth/token', body, timeout=40) as response:
        return json.load(response)['access_token']

def collect(code, fight_id, path, pull_id=None, encounter_id=None, config_path=CONFIG):
    encounter_id, _ = encounter(read_config(config_path), encounter_id)
    path.mkdir(parents=True, exist_ok=True)
    if any(path.iterdir()):
        raise ValueError(f'Collection directory must be empty: {path}')
    token = auth_token()

    def query(statement, variables, filename):
        request = Request(HOST+'/api/v2/client', json.dumps({'query':statement,'variables':variables}).encode(),
                          {'Authorization':'Bearer '+token,'Content-Type':'application/json'})
        with urlopen(request, timeout=60) as response:
            body = response.read()
        document = json.loads(body)
        if document.get('errors'):
            raise ValueError(document['errors'])
        record = document['data']['reportData']['report']
        if record is None:
            raise ValueError('WCL did not return the requested report')
        (path/filename).write_bytes(body)
        return record

    metadata = query(FIGHTS, {'code':code, 'fight':fight_id}, 'fights.json')
    fight, pull = choose_pull(metadata, pull_id, encounter_id)
    print(f"{metadata['title']} fight={fight_id} +{fight['keystoneLevel']} pull={pull['id']} encounter={encounter_id} {pull['startTime']}..{pull['endTime']}", flush=True)
    revisions = {metadata['revision'], query(MASTER, {'code':code}, 'master-data.json')['revision']}
    for stem, kind, side, resources in STREAMS:
        cursor, stop, page = pull['startTime'], pull['endTime'], 1
        while True:
            filename = f'{stem}-{page:02}.json'
            data = query(EVENTS, {'code':code,'fight':fight_id,'start':cursor,'end':stop,'type':kind,
                                  'side':side,'resources':resources}, filename)
            revisions.add(data['revision'])
            events = data['events']
            next_cursor = events['nextPageTimestamp']
            print(filename, len(events['data']), next_cursor, flush=True)
            if next_cursor is None:
                break
            if not cursor < next_cursor <= stop:
                raise ValueError(f'Invalid pagination cursor for {filename}: {next_cursor}')
            cursor, page = next_cursor, page+1
    if len(revisions) != 1:
        raise ValueError(f'Report changed during collection: {revisions}')

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('code')
    parser.add_argument('fight', type=int)
    parser.add_argument('raw', type=Path)
    parser.add_argument('--pull', type=int)
    parser.add_argument('--encounter', type=int)
    parser.add_argument('--config', type=Path, default=CONFIG)
    args = parser.parse_args()
    collect(args.code, args.fight, args.raw, args.pull, args.encounter, args.config)
