"""Read Warcraft Logs rankings and screen eligible, distinct Mythic+ rosters."""
from collections import Counter
import json
from pathlib import Path
import sys
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(1, str(ROOT/'phase8'))
from collect import HOST, auth_token


def graphql(token, statement, variables=None):
    request = Request(HOST+'/api/v2/client', json.dumps({'query':statement,'variables':variables or {}}).encode(),
                      {'Authorization':'Bearer '+token,'Content-Type':'application/json'})
    with urlopen(request,timeout=50) as response:
        return json.load(response)


def fetch_rankings(token, first, last):
    from concurrent.futures import ThreadPoolExecutor
    query = 'query($page:Int!){worldData{encounter(id:61762){id name zone{id name} fightRankings(page:$page)}}}'
    destination = ROOT/'phase9'/'rankings'
    destination.mkdir(exist_ok=True)

    def page(number):
        result = graphql(token, query, {'page':number})
        if result.get('errors'):
            raise ValueError(result['errors'])
        (destination/f'page-{number:02}.json').write_text(json.dumps(result,ensure_ascii=False)+'\n')
        return result['data']['worldData']['encounter']['fightRankings']

    with ThreadPoolExecutor(max_workers=4) as pool:
        for result in pool.map(page, range(first,last+1)):
            print(result['page'], Counter(row.get('bracketData') for row in result['rankings']),flush=True)


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('first',type=int)
    parser.add_argument('last',type=int)
    args=parser.parse_args()
    fetch_rankings(auth_token(),args.first,args.last)
