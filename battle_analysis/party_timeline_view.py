"""Package the offline party timeline viewer with its data in a single HTML file."""
import json

from . import paths


def pack_fight(fight):
    spell_names, ref_bases = {}, {}
    players = []
    for player in fight['players']:
        casts = []
        for cast in player['casts']:
            base, _, index = cast['ref'].rpartition('/')
            spell_names[cast['spellId']] = cast['name']
            page_id = ref_bases.setdefault(base, len(ref_bases))
            casts.append([cast['offsetMs'], cast['spellId'], page_id, int(index)])
        players.append({**player, 'casts': casts})
    return {**fight, 'players': players, 'spellNames': spell_names, 'castRefBases': list(ref_bases)}


def pack_profile(spec):
    # The browser displays up to five repeated patterns per scope. The JSON export retains all members.
    cohorts = []
    for cohort in spec['cohorts']:
        patterns = [p for p in cohort['patterns'] if p['groupCount'] >= 2][:5]
        cohorts.append({**cohort, 'patterns': [{k: v for k, v in p.items() if k != 'members'} for p in patterns]})
    return {**spec, 'cohorts': cohorts}


def render_html(result):
    view = {**result,
            'encounters': [{**boss, 'fights': [pack_fight(row) for row in boss['fights']]}
                           for boss in result['encounters']],
            'specProfiles': [{**boss, 'profiles': [pack_profile(spec) for spec in boss['profiles']]}
                             for boss in result['specProfiles']]}
    # WCL names are external input. A literal '<' could terminate the script tag.
    payload = json.dumps(view, ensure_ascii=False, separators=(',', ':')).replace('<', '\\u003c')
    template = (paths.REPO_ROOT/'battle_analysis'/'party_timeline_view.html').read_text(encoding='utf-8')
    return template.replace('<!-- DATA -->', payload, 1)
