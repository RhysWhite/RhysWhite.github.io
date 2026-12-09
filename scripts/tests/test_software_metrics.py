import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

PATH = Path(__file__).resolve().parents[1] / 'collect_software_metrics.py'
spec = importlib.util.spec_from_file_location('collector', PATH)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
P = m.read(m.DIR / 'projects.json')
STAMP = '2026-12-10T03:00:00Z'

class MetricsTests(unittest.TestCase):
    def fixtures(self, url):
        if 'api.github.com/repos/' in url:
            return {'full_name':'RhysWhite/nexcision', 'stargazers_count':2, 'forks_count':0}
        if 'pypistats.org' in url:
            return {'data':{'last_month':250}}
        if 'api.anaconda.org' in url:
            return {'name':'nexcision','downloads':90,'files':[{'ndownloads':999}]}
        if 'zenodo.org/api/records/' in url:
            n = int(url.split('/')[-1]); doi = '10.5281/zenodo.'+str(n)
            return {'doi':doi,'stats':{'all_versions':{'unique_views':11,'unique_downloads':7},'this_version':{'unique_views':2,'unique_downloads':1}}}
        if 'api.crossref.org' in url:
            return {'message':{'DOI':'10.1099/mgen.0.001926','is-referenced-by-count':0}}
        raise AssertionError(url)

    def fake_pages(self,url):
        owner={'login':'rhyswhite','type':'User'}; user={'login':'external','type':'User'}; bot={'login':'automation[bot]','type':'Bot'}
        if '/contributors?' in url:
            return [owner,user,user,bot,{'type':'Anonymous'}]
        return [{'user':owner},{'user':user},{'user':user,'pull_request':{}},{'user':bot},{'user':None}]

    def test_all_sources_and_real_zero(self):
        with patch.object(m,'get',side_effect=self.fixtures),patch.object(m,'pages',side_effect=self.fake_pages):
            rows=m.collect_project('nexcision',P['nexcision'],STAMP)
        by={r['metric']:r for r in rows}
        self.assertEqual(len(by),12)
        self.assertTrue(all(r['status']=='ok' for r in rows))
        self.assertEqual(by['citations']['value'],0)
        self.assertEqual(by['forks']['value'],0)
        self.assertEqual(by['downloads']['value'],90)
        self.assertEqual(by['zenodo_views']['value'],11)
        self.assertEqual(by['benchmark_downloads']['value'],7)
        self.assertEqual(by['external_issues']['value'],1)
        self.assertEqual(by['external_prs']['value'],1)
        self.assertEqual(by['external_contributors']['value'],1)
        self.assertEqual(m.latest(m.canonical(rows),'nexcision')['metrics']['citations']['value'],0)

    def test_failed_attempt_retains_last_value_and_date(self):
        old=m.row('nexcision','stars','2026-09-01T00:00:00Z',1,'ok','https://api.github.com/repos/RhysWhite/nexcision')
        with patch.object(m,'get',side_effect=OSError('secret should not be logged')),patch.object(m,'pages',side_effect=OSError('offline')):
            rows=m.collect_project('nexcision',P['nexcision'],STAMP)
        self.assertTrue(all(r['value'] is None and r['status']=='unavailable' for r in rows))
        latest=m.latest(m.canonical([old]+rows),'nexcision')['metrics']['stars']
        self.assertEqual((latest['value'],latest['as_of'],latest['status'],latest['attempted_at']),(1,old['observed_at'],'stale',STAMP))

    def test_no_journal_or_benchmark_archive_for_branchsnv(self):
        with patch.object(m,'get',side_effect=OSError('offline')),patch.object(m,'pages',return_value=[]):
            rows=m.collect_project('branchsnv',P['branchsnv'],STAMP)
        by={r['metric']:r for r in rows}
        for key in ('citations','benchmark_views','benchmark_downloads'):
            self.assertEqual(by[key]['status'],'not_applicable')
            self.assertIsNone(by[key]['value'])

    def test_weekly_engagement_only(self):
        with patch.object(m,'get') as get,patch.object(m,'pages',side_effect=self.fake_pages):
            rows=m.collect_project('nexcision',P['nexcision'],STAMP,True)
        get.assert_not_called(); self.assertEqual({r['metric'] for r in rows},set(m.ENGAGEMENT))

    def test_legacy_zenodo_aggregate(self):
        def get(url):
            if 'zenodo.org' in url:
                return {'doi':'10.5281/zenodo.'+url.split('/')[-1],'stats':{'unique_views':15,'unique_downloads':8,'version_views':100,'version_downloads':200}}
            return self.fixtures(url)
        with patch.object(m,'get',side_effect=get),patch.object(m,'pages',return_value=[]):
            rows=m.collect_project('nexcision',P['nexcision'],STAMP)
        self.assertEqual(next(r['value'] for r in rows if r['metric']=='zenodo_downloads'),8)

    def test_invalid_counts_not_coerced(self):
        for value in (None,True,-1,1.5,'3'):
            with self.assertRaises(ValueError): m.count(value)

    def test_historical_import_and_idempotence(self):
        history=m.historical(P)
        self.assertEqual(len(m.canonical(history)),55)
        self.assertEqual(m.canonical(history+history),m.canonical(history))
        self.assertEqual({r['metric'] for r in history},{'stars','forks','downloads','pypi_downloads'})
        self.assertEqual(m.latest(m.canonical(history),'nexcision')['metrics']['pypi_downloads']['value'],30)
        self.assertEqual(m.latest(m.canonical(history),'branchsnv')['metrics']['downloads']['value'],119)

    def test_pagination(self):
        next_url='https://api.github.com/repos/a/b/issues?page=2'
        with patch.object(m,'request',side_effect=[([{'id':1}],f'<{next_url}>; rel="next"'),([{'id':2}],'')]):
            self.assertEqual(list(m.pages('https://api.github.com/repos/a/b/issues')),[{'id':1},{'id':2}])
        with patch.object(m,'request',return_value=([{}],'<https://elsewhere.invalid/>; rel="next"')):
            with self.assertRaises(ValueError): list(m.pages('https://api.github.com/repos/a/b/issues'))

    def test_review_not_zero_until_reviewed_and_excludes_tool_paper(self):
        review={k:{'reviewed_on':None,'studies':[]} for k in P}
        self.assertEqual(m.reviewed_rows(P,review),[])
        review['nexcision']['reviewed_on']='2026-09-01'
        self.assertEqual(m.reviewed_rows(P,review)[0]['value'],0)
        review['nexcision']['studies']=[{'doi':P['nexcision']['publication_doi'],'title':'Tool paper','evidence':'self'}]
        with self.assertRaises(ValueError): m.reviewed_rows(P,review)

    def test_quarterly_candidates_do_not_create_verified_use(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(m,'DIR',Path(tmp)),patch.object(m,'get',return_value={'resultList':{'result':[{'doi':'10.1234/xyz','title':'Mention'}]},'hitCount':1}) as get:
            m.candidates(P,STAMP)
            d=m.read(Path(tmp)/'study-candidates.json'); self.assertEqual(d['nexcision']['reported_hits'],1)
            self.assertEqual(d['nexcision']['quarter'],'2026-Q4'); self.assertEqual(get.call_count,2)
            m.candidates(P,STAMP); self.assertEqual(get.call_count,2)
            self.assertFalse((Path(tmp)/'verified-studies.json').exists())

    def test_wrong_doi_and_wrong_package_rejected(self):
        def get(url):
            if 'crossref' in url: return {'message':{'DOI':'10.1234/wrong','is-referenced-by-count':99}}
            if 'anaconda' in url: return {'name':'other','downloads':99}
            return self.fixtures(url)
        with patch.object(m,'get',side_effect=get),patch.object(m,'pages',return_value=[]):
            rows=m.collect_project('nexcision',P['nexcision'],STAMP)
        by={r['metric']:r for r in rows}
        for k in ('downloads','citations'): self.assertEqual(by[k]['status'],'unavailable')

if __name__=='__main__': unittest.main()
