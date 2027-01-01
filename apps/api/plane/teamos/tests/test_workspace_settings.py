# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""The workspace's own settings (workspace_settings.py): read by every member, changed by an admin or a role
that may manage the company set-up, each change written to the audit trail."""

import pytest

from plane.teamos import workspace_settings
from plane.teamos.models import Audit, Setting

from .harbour import client_for

URL = "/api/teamos/workspaces/harbour/settings/"


def values(body):
    return {row["key"]: row["value"] for row in body["settings"]}


@pytest.mark.django_db
class TestReading:
    def test_every_member_reads_the_defaults(self, company):
        answer = client_for(company["handler"]).get(URL)
        assert answer.status_code == 200
        body = answer.json()
        assert values(body) == {
            "industry": "",
            "working_week": {"days": ["mon", "tue", "wed", "thu", "fri"], "start": "09:00", "end": "18:00"},
            "level_term": "Level",
            "open_task_limit": 10,
            "escalation_days": 2,
            "archive_days": 30,
            "notification_days": 90,
            "delivery_days": 30,
            "audit_days": 0,
        }
        assert body["can_edit"] is False
        assert body["terms"] == {"level": "Level", "levels": "Levels"}
        term = next(row for row in body["settings"] if row["key"] == "level_term")
        assert term == {
            "key": "level_term",
            "value": "Level",
            "default": "Level",
            "kind": "text",
            "label": "What a step of the ladder is called",
            "help": "Level, Band, Grade, or the company's own word. The Org structure page uses it in its labels.",
            "min": 1,
            "max": 30,
            "editable": False,
            "admin_only": None,
            "choices": [],
        }
        industry = next(row for row in body["settings"] if row["key"] == "industry")
        assert industry["kind"] == "choice"
        assert industry["choices"][0] == {"value": "Accounting", "label": "Accounting"}
        assert len(industry["choices"]) == len(workspace_settings.INDUSTRIES)

    def test_a_stored_value_that_no_longer_passes_has_its_default(self, company):
        Setting.objects.create(workspace=company["ws"], key="open_task_limit", value=5000)
        assert workspace_settings.get(company["ws"], "open_task_limit") == 10

    def test_someone_outside_the_workspace_is_refused(self, company, create_user):
        from .harbour import user

        assert client_for(user("stranger")).get(URL).status_code == 403


@pytest.mark.django_db
class TestChanging:
    def test_hr_changes_them_and_the_trail_says_so(self, company):
        answer = client_for(company["hr"]).patch(
            URL, {"open_task_limit": 12, "level_term": "  Band ", "archive_days": 30}, format="json"
        )
        assert answer.status_code == 200
        body = answer.json()
        assert body["changed"] == ["open_task_limit", "level_term"]
        assert values(body)["level_term"] == "Band"
        assert body["terms"] == {"level": "Band", "levels": "Bands"}
        row = Audit.objects.get(workspace=company["ws"], area="settings")
        assert row.action == "settings_changed"
        assert row.actor_user == company["hr"]
        assert row.summary == (
            "Changed settings: Open tasks before a warning, 10 → 12; "
            'What a step of the ladder is called, "Level" → "Band"'
        )
        assert row.before == {"open_task_limit": 10, "level_term": "Level"}
        assert row.after == {"open_task_limit": 12, "level_term": "Band"}
        assert workspace_settings.get(company["ws"], "level_term") == "Band"

    def test_an_admin_changes_them(self, company):
        answer = client_for(company["admin"]).patch(URL, {"escalation_days": 0}, format="json")
        assert answer.status_code == 200
        assert values(answer.json())["escalation_days"] == 0

    def test_only_an_admin_changes_how_long_the_audit_trail_keeps_a_change(self, company):
        reason = workspace_settings.SETTINGS["audit_days"].admin_only
        hr = client_for(company["hr"])
        editable = {row["key"]: row["editable"] for row in hr.get(URL).json()["settings"]}
        assert editable["audit_days"] is False and editable["notification_days"] is True
        answer = hr.patch(URL, {"audit_days": 30, "notification_days": 60}, format="json")
        assert answer.status_code == 403
        assert answer.json() == {"error": reason, "code": "admin_only"}
        assert not Setting.objects.exists()
        # Sent unchanged, it is not a change, and the rest is saved.
        assert hr.patch(URL, {"audit_days": 0, "notification_days": 60}, format="json").json()["changed"] == [
            "notification_days"
        ]
        admin = client_for(company["admin"])
        assert {row["key"]: row["editable"] for row in admin.get(URL).json()["settings"]}["audit_days"] is True
        assert admin.patch(URL, {"audit_days": 365}, format="json").json()["changed"] == ["audit_days"]

    def test_nothing_changed_writes_nothing(self, company):
        answer = client_for(company["hr"]).patch(URL, {"open_task_limit": 10}, format="json")
        assert answer.json()["changed"] == []
        assert not Audit.objects.filter(area="settings").exists()
        assert not Setting.objects.exists()

    def test_a_member_who_may_not_edit_the_chart_is_refused(self, company):
        answer = client_for(company["handler"]).patch(URL, {"open_task_limit": 12}, format="json")
        assert answer.status_code == 403
        assert answer.json()["error"] == workspace_settings.NOT_ALLOWED
        assert not Setting.objects.exists()

    @pytest.mark.parametrize(
        ("change", "reason"),
        [
            ({"open_task_limit": 0}, "Open tasks before a warning: type a number from 1 to 200."),
            ({"open_task_limit": "12"}, "Open tasks before a warning: type a whole number."),
            ({"open_task_limit": True}, "Open tasks before a warning: type a whole number."),
            ({"archive_days": 3651}, "Days after Done before a ticket is archived: type a number from 0 to 3650."),
            ({"level_term": "   "}, "What a step of the ladder is called: from 1 to 30 characters."),
            ({"level_term": 3}, "What a step of the ladder is called: type a word."),
            (
                {"colour": "red"},
                'There is no setting "colour". The settings are: industry, working_week, '
                "level_term, open_task_limit, escalation_days, archive_days, notification_days, delivery_days, audit_days.",
            ),
        ],
    )
    def test_a_refused_value_says_why_and_saves_nothing(self, company, change, reason):
        answer = client_for(company["hr"]).patch(URL, {"escalation_days": 5, **change}, format="json")
        assert answer.status_code == 400
        body = answer.json()
        assert body["error"] == reason
        assert body["fields"] == {next(iter(change)): reason}
        assert not Setting.objects.exists()
        assert not Audit.objects.filter(area="settings").exists()

    def test_the_body_must_be_an_object(self, company):
        answer = client_for(company["hr"]).patch(URL, [1], format="json")
        assert answer.status_code == 400
        assert answer.json()["error"] == "Send the settings to change as a JSON object: {key: value}."


@pytest.mark.django_db
class TestTheWordForALevel:
    @pytest.mark.parametrize(
        ("word", "plural"),
        [("Level", "Levels"), ("Band", "Bands"), ("Class", "Classes"), ("Category", "Categories"), ("Day", "Days")],
    )
    def test_its_plural(self, word, plural):
        assert workspace_settings.plural(word) == plural

    def test_the_structure_answer_carries_it(self, company):
        client_for(company["hr"]).patch(URL, {"level_term": "Grade"}, format="json")
        body = client_for(company["handler"]).get("/api/teamos/workspaces/harbour/structure/").json()
        assert body["terms"] == {"level": "Grade", "levels": "Grades"}


WEEK = {"days": ["mon", "tue", "wed", "thu", "fri"], "start": "09:00", "end": "18:00"}


@pytest.mark.django_db
class TestTheIndustry:
    def test_only_the_super_user_changes_the_industry_and_the_working_week(self, company):
        admin = client_for(company["admin"])  # an admin of the workspace, not the instance admin
        editable = {row["key"]: row["editable"] for row in admin.get(URL).json()["settings"]}
        assert editable["industry"] is False and editable["working_week"] is False
        assert editable["notification_days"] is True
        for key, value in (("industry", "Insurance"), ("working_week", {**WEEK, "days": ["mon"]})):
            answer = admin.patch(URL, {key: value}, format="json")
            assert answer.status_code == 403
            assert answer.json() == {"error": workspace_settings.COMPANY_SUPER_USER_ONLY, "code": "super_user_only"}
        assert not Setting.objects.exists()

    def test_one_is_picked_and_changed_but_not_cleared(self, company):
        hr = client_for(company["hr"])
        answer = hr.patch(URL, {"industry": "Insurance"}, format="json")
        assert answer.json()["changed"] == ["industry"]
        assert workspace_settings.get(company["ws"], "industry") == "Insurance"
        assert hr.patch(URL, {"industry": "Other"}, format="json").json()["changed"] == ["industry"]
        summaries = list(Audit.objects.filter(area="settings").order_by("created_at").values_list("summary", flat=True))
        assert summaries == [
            'Changed settings: Industry, none → "Insurance"',
            'Changed settings: Industry, "Insurance" → "Other"',
        ]

    @pytest.mark.parametrize("value", ["Space travel", "insurance", "", 3, None])
    def test_one_off_the_list_is_refused(self, company, value):
        answer = client_for(company["hr"]).patch(URL, {"industry": value}, format="json")
        assert answer.status_code == 400
        assert answer.json()["error"] == "Industry: pick one from the list."


@pytest.mark.django_db
class TestTheWorkingWeek:
    def test_the_default_is_monday_to_friday_nine_to_six(self, company):
        week = workspace_settings.working_week(company["ws"])
        assert week.weekdays == frozenset({0, 1, 2, 3, 4})
        assert (week.start.isoformat(), week.end.isoformat()) == ("09:00:00", "18:00:00")
        from datetime import date

        assert week.is_working_day(date(2026, 12, 18)) and not week.is_working_day(date(2026, 12, 19))

    def test_a_sunday_to_thursday_week_is_saved_in_week_order(self, company):
        sent = {"days": ["thu", "sun", "mon", "tue", "wed", "mon"], "start": "08:30", "end": "17:30"}
        answer = client_for(company["hr"]).patch(URL, {"working_week": sent}, format="json")
        assert answer.status_code == 200
        assert values(answer.json())["working_week"] == {
            "days": ["mon", "tue", "wed", "thu", "sun"],
            "start": "08:30",
            "end": "17:30",
        }
        row = Audit.objects.get(area="settings")
        assert row.summary == (
            "Changed settings: Working days and hours, Monday to Friday, 09:00 to 18:00 → "
            "Sunday to Thursday, 08:30 to 17:30"
        )
        assert workspace_settings.working_week(company["ws"]).weekdays == frozenset({6, 0, 1, 2, 3})

    def test_the_same_week_sent_again_is_not_a_change(self, company):
        answer = client_for(company["hr"]).patch(URL, {"working_week": dict(WEEK)}, format="json")
        assert answer.json()["changed"] == []
        assert not Setting.objects.exists()

    def test_the_default_is_not_shared_between_reads(self, company):
        workspace_settings.get(company["ws"], "working_week")["days"].append("sat")
        assert workspace_settings.get(company["ws"], "working_week") == WEEK

    @pytest.mark.parametrize(
        ("week", "reason"),
        [
            ({**WEEK, "days": []}, "Working days and hours: pick at least one working day."),
            (
                {**WEEK, "days": ["monday"]},
                "Working days and hours: the days are among mon, tue, wed, thu, fri, sat, sun.",
            ),
            ({**WEEK, "start": "9:00"}, "Working days and hours: the start time is a time of day, such as 09:00."),
            ({**WEEK, "end": "24:00"}, "Working days and hours: the end time is a time of day, such as 09:00."),
            ({**WEEK, "end": "09:00"}, "Working days and hours: the day ends after it starts."),
            ({"days": ["mon"]}, "Working days and hours: send the days, the start time and the end time."),
            ("Mon-Fri", "Working days and hours: send the days, the start time and the end time."),
        ],
    )
    def test_a_refused_week_says_why(self, company, week, reason):
        answer = client_for(company["hr"]).patch(URL, {"working_week": week}, format="json")
        assert answer.status_code == 400
        assert answer.json()["error"] == reason
        assert not Setting.objects.exists()

    @pytest.mark.parametrize(
        ("days", "words"),
        [
            (["mon", "tue", "wed", "thu", "fri"], "Monday to Friday"),
            (["mon", "tue", "wed", "thu", "sun"], "Sunday to Thursday"),
            (["mon", "wed", "fri"], "Monday, Wednesday and Friday"),
            (["sat", "sun"], "Saturday and Sunday"),
            (["tue"], "Tuesday"),
            (list(workspace_settings.DAYS), "Every day"),
        ],
    )
    def test_the_days_in_words(self, days, words):
        assert workspace_settings.days_in_words(days) == words
