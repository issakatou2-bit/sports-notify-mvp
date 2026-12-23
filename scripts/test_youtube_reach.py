"""表示回数とクリック率（Reporting API、12/4〜）：ジョブは1度だけ作り、報告は1度だけ読む。"""
from datetime import date
from unittest.mock import patch

import youtube_reach as reach

CSV = ("date,channel_id,video_id,live_or_on_demand,subscribed_status,country_code,"
       "video_thumbnail_impressions,video_thumbnail_impressions_ctr\n"
       "20261205,UCx,Lnar4TBD-YA,on_demand,subscribed,JP,1000,0.05\n"
       "20261205,UCx,Lnar4TBD-YA,on_demand,unsubscribed,JP,3000,0.03\n"
       "20261205,UCx,gYqJRjcB1Q0,on_demand,unsubscribed,US,500,0.02\n")


class Call:
    def __init__(self, value):
        self.value = value

    def execute(self):
        return self.value


class FakeApi:
    def __init__(self, jobs=()):
        self.jobs_list, self.created = list(jobs), []
        self.reports = [dict(id='r1', startTime='2026-12-05T08:00:00Z', downloadUrl='https://example/r1')]

    def jobs(self):
        api = self

        class Jobs:
            def list(self):
                return Call({'jobs': api.jobs_list})

            def create(self, body):
                api.created.append(body)
                job = dict(id='job1', reportTypeId=body['reportTypeId'])
                api.jobs_list.append(job)
                return Call(job)

            def reports(self):
                class Reports:
                    def list(self, jobId):
                        assert jobId == 'job1'
                        return Call({'reports': api.reports})
                return Reports()
        return Jobs()


def test_job_once_reports_once_and_ctr():
    api, store = FakeApi(), {}
    with patch.object(reach, 'download', return_value=CSV) as fetch:
        reach.run(api, store, date(2026, 12, 7))
        reach.run(api, store, date(2026, 12, 7))
    assert api.created == [dict(reportTypeId='channel_reach_basic_a1', name='collespo reach')]
    assert fetch.call_count == 1 and store['reports_done'] == ['r1']
    day = store['videos']['Lnar4TBD-YA']['2026-12-05']
    assert day == dict(impressions=4000, clicks=140.0)
    assert reach.ctr(store['videos']['Lnar4TBD-YA']) == (4000, 3.5)
    assert reach.ctr(store['videos']['gYqJRjcB1Q0']) == (500, 2.0)


def test_existing_job_is_reused_and_old_days_dropped():
    api = FakeApi(jobs=[dict(id='job1', reportTypeId='channel_reach_basic_a1')])
    store = {'videos': {'old': {'2026-08-01': dict(impressions=1, clicks=0.0)}}}
    with patch.object(reach, 'download', return_value=CSV):
        reach.run(api, store, date(2026, 12, 7))
    assert api.created == [] and 'old' not in store['videos']


if __name__ == '__main__':
    import pytest
    raise SystemExit(pytest.main([__file__, '-q', '-p', 'no:cacheprovider']))
