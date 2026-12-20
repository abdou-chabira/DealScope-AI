"""Nightly competitor tracking fans out one task per company."""

from unittest.mock import patch

import pytest

from apps.analysis.tasks import track_all_competitor_changes, track_competitor_changes_for_company

pytestmark = pytest.mark.django_db


def test_nightly_task_fans_out_one_task_per_company(company, foreign_company):
    with patch("apps.analysis.tasks.track_competitor_changes_for_company.delay") as delay:
        result = track_all_competitor_changes()

    assert result == {"queued": 2}
    assert {call.args[0] for call in delay.call_args_list} == {company.id, foreign_company.id}


def test_company_task_tolerates_deleted_company(company):
    company_id = company.id
    company.delete()

    with patch("apps.analysis.tasks.track_company_competitors") as track:
        result = track_competitor_changes_for_company(company_id)

    assert result["changes_detected"] == 0
    track.assert_not_called()
