#!/usr/bin/env python3
"""Public research-software metrics. No dependencies beyond Python 3.10+.

Append real observations, retain last known good values with their dates, and
never treat failures as zeros. Historical boast snapshots are imported once
without modifying the original records. No publication-usage counts are inferred
from search hits. All timestamps are UTC.
"""
from __future__ import annotations
import argparse
import csv
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timezone, date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIR = ROOT / 'data/impact'
UA = 'RhysWhiteWebsite/1.0 (+https://rhyswhite.github.io/)'
# Metric name, provider, window. Downloads are deliberately not combined.
METRICS = {
    'stars': ('GitHub', 'point-in-time'),
    'forks': ('GitHub', 'point-in-time'),
    'pypi_downloads': ('PyPI Stats', 'trailing 30 days'),
    'downloads': ('Anaconda.org', 'cumulative'),
    'zenodo_views': ('Zenodo', 'all versions; unique views'),
    'zenodo_downloads': ('Zenodo', 'all versions; unique downloads'),
    'benchmark_views': ('Zenodo', 'all versions; unique views'),
    'benchmark_downloads': ('Zenodo', 'all versions; unique downloads'),
    'citations': ('Crossref', 'cumulative; journal article DOI only'),
    'external_issues': ('GitHub', 'currently visible issues, all states'),
    'external_prs': ('GitHub', 'currently visible pull requests, all states'),
    'external_contributors': ('GitHub', 'identified default-branch commit contributors'),
    'verified_studies': ('Manual review', 'verified external journal articles'),
}
ENGAGEMENT = ('external_issues', 'external_prs', 'external_contributors')
FIELDS = ['project', 'metric', 'observed_at', 'value', 'status', 'provider', 'source', 'window', 'detail']

def read(path, default=None):
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else default

def write(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    tmp.replace(path)

def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')

def count(value):
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError('expected a nonnegative integer count')
    return value

def request(url):
    headers = {'User-Agent': UA, 'Accept': 'application/json'}
    if urllib.parse.urlsplit(url).netloc == 'api.github.com':
        headers['Accept'] = 'application/vnd.github+json'
        token = os.getenv('GITHUB_TOKEN')
        if token:
            headers['Authorization'] = 'Bearer ' + token
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=35) as response:
        return json.load(response), response.headers.get('Link', '')

def get(url):
    return request(url)[0]

def pages(url):
    """Follow GitHub pagination, rejecting unexpected hosts/incomplete scans."""
    visited = set()
    while url:
        if url in visited or len(visited) >= 100 or urllib.parse.urlsplit(url).netloc != 'api.github.com':
            raise ValueError('pagination incomplete or unexpected URL')
        visited.add(url)
        result, links = request(url)
        if not isinstance(result, list):
            raise ValueError('expected paginated list')
        yield from result
        match = re.search(r'<([^>]+)>;\s*rel="next"', links)
        url = match.group(1) if match else None

def row(project, metric, stamp, value, status, source, detail=''):
    provider, window = METRICS[metric]
    return dict(zip(FIELDS, [project, metric, stamp, value, status, provider, source, window, detail]))

def external(user, owner):
    if not isinstance(user, dict):
        return False
    login = user.get('login', '')
    return bool(login and login.lower() != owner.lower() and user.get('type') == 'User' and not login.lower().endswith('[bot]'))

def collect_project(key, p, stamp, engagement_only=False):
    rows = []
    def run(url, keys, fn):
        try:
            values = fn()
            for metric in keys:
                try:
                    rows.append(row(key, metric, stamp, count(values[metric]), 'ok', url))
                except (ValueError, KeyError, TypeError):
                    rows.append(row(key, metric, stamp, None, 'unavailable', url, 'Missing or invalid count'))
        except Exception as exc:
            # Never print tokens or response bodies; source URL has no secrets.
            print(f'::warning::{key} {", ".join(keys)}: {type(exc).__name__}', file=sys.stderr)
            rows.extend(row(key, m, stamp, None, 'unavailable', url, type(exc).__name__) for m in keys)
    repo = f'https://api.github.com/repos/{p["repository"]}'
    package = p['package']
    if not engagement_only:
        def repo_counts():
            d = get(repo)
            if d['full_name'].lower() != p['repository'].lower():
                raise ValueError('repository identity mismatch')
            return {'stars': d['stargazers_count'], 'forks': d['forks_count']}
        run(repo, ['stars', 'forks'], repo_counts)
        url = f'https://pypistats.org/api/packages/{package}/recent'
        run(url, ['pypi_downloads'], lambda: {'pypi_downloads': get(url)['data']['last_month']})
        url = f'https://api.anaconda.org/package/bioconda/{package}'
        def conda():
            d = get(url)
            # The package-level downloads field is not the sum of file counts.
            if d.get('name', '').lower() != package.lower():
                raise ValueError('package identity mismatch')
            return {'downloads': d['downloads']}
        run(url, ['downloads'], conda)
        for kind, prefix in [('software', 'zenodo'), ('benchmark', 'benchmark')]:
            keys = [prefix + '_views', prefix + '_downloads']
            record = p[f'zenodo_{kind}_record']
            doi = p[f'zenodo_{kind}_doi']
            if not record:
                rows.extend(row(key, m, stamp, None, 'not_applicable', '', 'No archive configured') for m in keys)
                continue
            url = f'https://zenodo.org/api/records/{record}'
            def zenodo():
                d = get(url)
                if str(d.get('doi', '')).lower() != doi.lower():
                    raise ValueError('archive DOI mismatch')
                stats = d['stats']
                # Current nested all_versions or Zenodo's legacy flat aggregate fields.
                all_versions = stats.get('all_versions', stats)
                return {keys[0]: all_versions.get('unique_views'), keys[1]: all_versions.get('unique_downloads')}
            run(url, keys, zenodo)
        doi = p.get('publication_doi')
        if doi:
            url = 'https://api.crossref.org/works/' + urllib.parse.quote(doi, safe='')
            def crossref():
                d = get(url)['message']
                if d['DOI'].lower() != doi.lower():
                    raise ValueError('publication DOI mismatch')
                return {'citations': d['is-referenced-by-count']}
            run(url, ['citations'], crossref)
        else:
            rows.append(row(key, 'citations', stamp, None, 'not_applicable', '', 'No journal publication DOI configured'))
    issue_url = repo + '/issues?state=all&per_page=100'
    def issues():
        entries = [i for i in pages(issue_url) if external(i.get('user'), p['owner'])]
        return {'external_issues': sum('pull_request' not in i for i in entries),
                'external_prs': sum('pull_request' in i for i in entries)}
    run(issue_url, ['external_issues', 'external_prs'], issues)
    url = repo + '/contributors?per_page=100&anon=false'
    run(url, ['external_contributors'], lambda: {'external_contributors': len({u['login'].lower() for u in pages(url) if external(u, p['owner'])})})
    return rows

def historical(projects):
    """Import only equivalent metrics, not preprint/software citation counts."""
    rows = []
    for key, p in projects.items():
        for path in sorted((ROOT / 'impact/snapshots' / key).glob('*.json')):
            d = read(path)
            for result in d.get('results', []):
                ident = result.get('identity', '').lower()
                for m in result.get('outcome', {}).get('metrics', []):
                    name = m.get('name')
                    window = m.get('window', {})
                    metric = None
                    if ident == ('github:' + p['repository']).lower() and name in ('stars', 'forks'):
                        metric = name
                    elif ident == 'pypi:' + p['package'] and name == 'downloads' and window.get('kind') == 'trailing' and window.get('days') == 30:
                        metric = 'pypi_downloads'
                    elif ident == 'conda:bioconda/' + p['package'] and name == 'downloads' and window.get('kind') == 'cumulative':
                        metric = 'downloads'
                    if metric:
                        try:
                            value = count(m['value']['value'])
                        except (ValueError, KeyError, TypeError):
                            continue
                        rows.append(row(key, metric, m.get('as_of') or d['created_at'], value, 'ok', m.get('source', ''), 'Imported from ' + path.name))
    return rows

def reviewed_rows(projects, reviews):
    rows = []
    for key, p in projects.items():
        review = reviews[key]
        reviewed = review['reviewed_on']
        studies = review['studies']
        if reviewed is None:
            if studies:
                raise ValueError('Studies require a review date')
            continue
        date.fromisoformat(reviewed)
        if date.fromisoformat(reviewed) > datetime.now(timezone.utc).date():
            raise ValueError('review date is in the future')
        seen = set()
        for s in studies:
            doi = s['doi'].lower().removeprefix('https://doi.org/')
            if not re.fullmatch(r'10\.\d{4,9}/\S+', doi) or doi in seen or doi == p.get('publication_doi') or not s['title'].strip() or not s['evidence'].strip():
                raise ValueError('Each study needs a distinct external DOI, title and evidence of actual use')
            seen.add(doi)
        rows.append(row(key, 'verified_studies', reviewed + 'T00:00:00Z', len(seen), 'ok', '/data/impact/verified-studies.json', 'Manually reviewed; not a comprehensive census'))
    return rows

def candidates(projects, stamp):
    """Quarterly discovery, deliberately separate from verified external use."""
    existing = read(DIR / 'study-candidates.json', {})
    quarter = f'{stamp[:4]}-Q{(int(stamp[5:7])-1)//3+1}'
    for key, p in projects.items():
        if existing.get(key, {}).get('quarter') == quarter and existing[key].get('status') == 'ok':
            continue
        query = f'("{p["name"]}" OR "github.com/{p["repository"]}")'
        base = 'https://www.ebi.ac.uk/europepmc/webservices/rest/search?'
        cursor = '*'
        found = []
        try:
            for _ in range(10):
                url = base + urllib.parse.urlencode({'query': query, 'format': 'json', 'resultType': 'lite', 'pageSize': 100, 'cursorMark': cursor})
                d = get(url)
                for item in d['resultList']['result']:
                    found.append({k: item.get(k) for k in ('id', 'source', 'doi', 'title', 'authorString', 'pubYear')})
                nxt = d.get('nextCursorMark')
                if not nxt or nxt == cursor or len(found) >= d['hitCount']:
                    break
                cursor = nxt
            existing[key] = {'quarter': quarter, 'searched_at': stamp, 'query': query, 'status': 'ok', 'reported_hits': d['hitCount'], 'truncated': len(found) < d['hitCount'], 'candidates': found}
        except Exception as exc:
            print(f'::warning::{key} Europe PMC discovery: {type(exc).__name__}', file=sys.stderr)
            # Retain any previous successful candidate list, mark latest attempt.
            existing.setdefault(key, {}).update({'last_failed_attempt': stamp, 'failure': type(exc).__name__})
    write(DIR / 'study-candidates.json', existing)

def canonical(rows):
    # Preserve separate attempts; identical re-imports are idempotent.
    by_key = {(r['project'], r['metric'], r['observed_at']): r for r in rows}
    return sorted(by_key.values(), key=lambda r: (r['observed_at'], r['project'], r['metric']))

def latest(rows, project):
    metrics = {}
    for metric in METRICS:
        subset = [r for r in rows if r['project'] == project and r['metric'] == metric]
        if not subset:
            continue
        last = subset[-1]
        valid = next((r for r in reversed(subset) if r['status'] == 'ok'), None)
        if last['status'] == 'not_applicable':
            valid = None
        metrics[metric] = {'value': valid['value'] if valid else None,
                           'as_of': valid['observed_at'] if valid else None,
                           'provider': last['provider'], 'source': (valid or last)['source'],
                           'window': last['window'], 'status': ('stale' if valid and last['status'] != 'ok' else last['status']),
                           'attempted_at': last['observed_at'], 'detail': last['detail']}
    return {'metrics': metrics}

def render_data(rows, projects):
    write(DIR / 'history.json', rows)
    with (DIR / 'history.csv').open('w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, lineterminator='\n')
        w.writeheader()
        w.writerows(rows)
    for key in projects:
        write(DIR / f'{key}.json', latest(rows, key))

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--offline', action='store_true', help='Import archived observations and rebuild data; no network requests')
    ap.add_argument('--engagement-only', action='store_true', help='Refresh GitHub external engagement only')
    args = ap.parse_args()
    projects = read(DIR / 'projects.json')
    reviews = read(DIR / 'verified-studies.json')
    rows = read(DIR / 'history.json', []) + historical(projects) + reviewed_rows(projects, reviews)
    if not args.offline:
        stamp = now()
        for key, p in projects.items():
            rows.extend(collect_project(key, p, stamp, args.engagement_only))
        if not args.engagement_only:
            candidates(projects, stamp)
    rows = canonical(rows)
    render_data(rows, projects)
    print(f'{len(rows)} historical metric observations across {len(projects)} projects.')

if __name__ == '__main__':
    main()
