# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Plane's calendar by any date of a work item (calendar_days.py): its groups and days through Plane's own
lists, the dates it offers, and a work item moved to another day."""

import datetime
import uuid

import pytest

from plane.db.models import Cycle, CycleIssue, Issue, Module, ModuleIssue
from plane.teamos.models import Audit, FieldValue

from .harbour import client_for
from .test_work_item_templates import add
from .test_work_items import create

DECEMBER = "2026-12-01;after,2026-12-31;before"


@pytest.fixture
def visits(claims):
    """The Claims project with a default template of two dates, in a workspace four hours ahead of UTC."""
    claims["ws"].timezone = "Asia/Dubai"
    claims["ws"].save()
    answer = add(
        claims,
        is_default=True,
        fields=[
            {"label": "Workshop name", "type": "text"},
            {"label": "Visited", "type": "datetime"},
            {"label": "Report due", "type": "date"},
        ],
    )
    assert answer.status_code == 201, answer.json()
    return {**claims, "template": answer.json()}


def url(visits):
    return f"/api/teamos/workspaces/harbour/projects/{visits['project'].id}/calendar-dates/"


def names(visits, who="handler"):
    answer = client_for(visits[who]).get(url(visits))
    assert answer.status_code == 200, answer.json()
    return {date["label"]: date["name"] for date in answer.json()["dates"]}


def visit(visits, name, **values):
    answer = create(visits, name=name, teamos={"values": values})
    assert answer.status_code == 201, answer.json()
    return answer.json()["id"]


def ask(visits, group=None, days=DECEMBER, name=None, who="handler", rest="", **params):
    """Plane's own list of work items, as its calendar asks for it."""
    query = {"per_page": 4, "cursor": "4:0:0", name or group: days, **params}
    if group:
        query["group_by"] = group
    path = f"/api/workspaces/harbour/projects/{visits['project'].id}/{rest or 'issues'}/"
    return client_for(visits[who]).get(path, query)


def by_day(answer):
    assert answer.status_code == 200, answer.json()
    return {day: [i["name"] for i in group["results"]] for day, group in answer.json()["results"].items()}


@pytest.mark.django_db
class TestTheDatesOffered:
    def test_the_date_fields_of_the_templates_and_the_template_that_has_each(self, visits):
        answer = client_for(visits["handler"]).get(url(visits)).json()["dates"]
        assert [(d["label"], d["key"], d["type"], d["template_id"]) for d in answer] == [
            ("Visited", "visited", "datetime", visits["template"]["id"]),
            ("Report due", "report_due", "date", visits["template"]["id"]),
        ]
        assert all(d["name"] == "teamos_day_" + uuid.UUID(hex=d["name"][11:]).hex for d in answer)

    def test_a_date_only_its_work_items_still_have_is_offered_without_a_template(self, visits):
        visit(visits, "Old", visited="2026-12-14T09:00")
        client_for(visits["head"]).delete(
            f"/api/teamos/workspaces/harbour/projects/{visits['project'].id}/templates/{visits['template']['id']}/"
        )
        answer = client_for(visits["handler"]).get(url(visits)).json()["dates"]
        assert [(d["label"], d["template_id"]) for d in answer] == [("Report due", None), ("Visited", None)]

    def test_only_a_member_of_the_project_reads_them(self, visits):
        assert client_for(visits["newcomer"]).get(url(visits)).status_code == 403


@pytest.mark.django_db
class TestTheCalendar:
    def test_the_work_items_are_on_the_day_of_the_date_chosen(self, visits):
        # Half past midnight in Dubai is the evening before in UTC: the day is the workspace's.
        visit(visits, "Late", visited="2026-12-31T00:30", report_due="2026-12-02")
        visit(visits, "Early", visited="2026-12-01T00:00")
        visit(visits, "January", visited="2027-01-01T00:00", report_due="2026-12-02")
        visit(visits, "Undated")
        date = names(visits)
        answer = ask(visits, date["Visited"])
        assert by_day(answer) == {"2026-12-01": ["Early"], "2026-12-31": ["Late"]}
        group = answer.json()["results"]["2026-12-31"]
        assert group["total_results"] == 1
        # Each says its day, which the page keeps it by.
        assert group["results"][0][date["Visited"]] == "2026-12-31"
        assert {day: sorted(n) for day, n in by_day(ask(visits, date["Report due"])).items()} == {
            "2026-12-02": ["January", "Late"]
        }

    def test_more_of_one_day_are_asked_for_without_the_group(self, visits):
        for number in range(6):
            visit(visits, f"Visit {number}", visited=f"2026-12-14T0{number}:00")
        visit(visits, "Next day", visited="2026-12-15T00:00")
        date = names(visits)["Visited"]
        first = ask(visits, date).json()["results"]["2026-12-14"]
        assert (len(first["results"]), first["total_results"]) == (4, 6)
        more = ask(visits, name=date, days="2026-12-14", cursor="4:1:0")
        assert more.status_code == 200, more.json()
        assert len(more.json()["results"]) == 2
        shown = {i["name"] for i in first["results"]} | {i["name"] for i in more.json()["results"]}
        assert shown == {f"Visit {number}" for number in range(6)}

    @pytest.mark.parametrize("moment", ["created_at", "updated_at", "completed_at"])
    def test_planes_own_moments_are_on_the_persons_day(self, visits, moment):
        made = visit(visits, "Made")
        at = datetime.datetime(2026, 12, 14, 21, 0, tzinfo=datetime.timezone.utc)
        Issue.objects.filter(id=made).update(**{moment: at})
        assert by_day(ask(visits, f"teamos_day_{moment}")) == {"2026-12-14": ["Made"]}
        visits["handler"].user_timezone = "Asia/Dubai"
        visits["handler"].save()
        assert by_day(ask(visits, f"teamos_day_{moment}")) == {"2026-12-15": ["Made"]}

    def test_the_start_date_is_planes_own_group(self, visits):
        Issue.objects.filter(id=visit(visits, "Started")).update(start_date="2026-12-14")
        visit(visits, "Not started")
        assert by_day(ask(visits, "start_date")) == {"2026-12-14": ["Started"]}

    def test_a_cycles_and_a_modules_calendar_too(self, visits):
        inside = visit(visits, "Inside", visited="2026-12-14T09:00")
        visit(visits, "Outside", visited="2026-12-14T09:00")
        Issue.objects.filter(id=inside).update(target_date="2026-12-20")
        of = {"project": visits["project"], "workspace": visits["ws"]}
        cycle = Cycle.objects.create(name="Week 51", owned_by=visits["head"], **of)
        module = Module.objects.create(name="North", **of)
        CycleIssue.objects.create(cycle=cycle, issue_id=inside, **of)
        ModuleIssue.objects.create(module=module, issue_id=inside, **of)
        date = names(visits)["Visited"]
        for rest in (f"cycles/{cycle.id}/cycle-issues", f"modules/{module.id}/issues"):
            assert by_day(ask(visits, date, rest=rest)) == {"2026-12-14": ["Inside"]}, rest
            # Plane's own due date, whose calendar in a cycle failed in Plane v1.5.0
            assert by_day(ask(visits, "target_date", rest=rest)) == {"2026-12-20": ["Inside"]}, rest

    def test_a_guest_gets_only_the_work_items_plane_shows_them(self, visits):
        visit(visits, "Theirs", visited="2026-12-14T09:00")
        date = names(visits)["Visited"]
        visits["project"].guest_view_all_features = False
        visits["project"].save()
        assert by_day(ask(visits, date, who="hr")) == {}

    def test_what_is_not_a_date_or_a_day_is_refused(self, visits):
        text = FieldValue.objects.get(issue_id=visit(visits, "One"), field__key="workshop_name").field
        date = names(visits)["Visited"]
        for group in ("teamos_day_", "teamos_day_name", f"teamos_day_{uuid.uuid4().hex}", f"teamos_day_{text.id.hex}"):
            answer = ask(visits, group)
            assert answer.status_code == 400, group
            assert answer.json()["detail"].endswith("choose another date."), group
        # The same id written another way is not the name of the group.
        assert ask(visits, "teamos_day_" + str(uuid.UUID(hex=date[11:]))).status_code == 400
        for days in ("soon", "2026-12-01;after", "2026-12-01;after,2026-13-01;before", "a;b;c"):
            assert ask(visits, date, days=days).status_code == 400, days


@pytest.mark.django_db
class TestMovingAWorkItem:
    def move(self, visits, who="handler", **body):
        return client_for(visits[who]).post(url(visits), body, format="json")

    def value(self, item, key="visited"):
        return FieldValue.objects.get(issue_id=item, field__key=key)

    def test_a_date_and_time_keeps_its_time_and_the_change_is_audited(self, visits):
        item = visit(visits, "One", visited="2026-12-14T09:30", report_due="2026-12-20")
        date = names(visits)
        answer = self.move(visits, date=date["Visited"], work_item=item, day="2026-12-18")
        assert (answer.status_code, answer.json()) == (200, {"day": "2026-12-18"})
        # 09:30 in Dubai
        assert self.value(item).value_datetime == datetime.datetime(2026, 12, 18, 5, 30, tzinfo=datetime.timezone.utc)
        assert Audit.objects.get(action="fields_changed").summary.endswith(
            'Visited, "2026-12-14 09:30" → "2026-12-18 09:30"'
        )
        assert self.move(visits, date=date["Report due"], work_item=item, day="2026-12-21").status_code == 200
        assert self.value(item, "report_due").value_date == datetime.date(2026, 12, 21)

    def test_one_without_the_date_gets_the_day_from_midnight(self, visits):
        item = visit(visits, "One")
        assert self.move(visits, date=names(visits)["Visited"], work_item=item, day="2026-12-18").status_code == 200
        assert by_day(ask(visits, names(visits)["Visited"])) == {"2026-12-18": ["One"]}
        assert self.value(item).value_datetime == datetime.datetime(2026, 12, 17, 20, 0, tzinfo=datetime.timezone.utc)

    def test_a_time_sent_with_the_day_is_the_new_time_of_it(self, visits):
        item = visit(visits, "One", visited="2026-12-14T09:30", report_due="2026-12-20")
        date = names(visits)
        to = {"date": date["Visited"], "work_item": item}
        assert self.move(visits, **to, day="2026-12-14", time="15:45").status_code == 200
        # 15:45 in Dubai
        assert self.value(item).value_datetime == datetime.datetime(2026, 12, 14, 11, 45, tzinfo=datetime.timezone.utc)
        # Half past midnight there is the evening before in UTC, and still that day of the calendar.
        assert self.move(visits, **to, day="2026-12-18", time="00:30").status_code == 200
        assert by_day(ask(visits, date["Visited"])) == {"2026-12-18": ["One"]}
        for time in ("24:00", "9:30", "09:60", "09:30\n", "soon", "", 930):
            refused = self.move(visits, **to, day="2026-12-18", time=time)
            assert refused.status_code == 400, time
            assert refused.json()["error"] == 'Send "time" as HH:MM, from 00:00 to 23:59.', time
        dated = self.move(visits, date=date["Report due"], work_item=item, day="2026-12-18", time="09:30")
        assert dated.status_code == 400
        assert dated.json()["error"] == '"Report due" is a date without a time, so it takes no "time".'
        assert self.value(item, "report_due").value_date == datetime.date(2026, 12, 20)

    def test_what_cannot_be_moved_is_refused_with_the_reason(self, visits):
        item = visit(visits, "One", visited="2026-12-14T09:30")
        date = names(visits)["Visited"]
        for name in ("teamos_day_created_at", "target_date", None):
            assert self.move(visits, date=name, work_item=item, day="2026-12-18").json()["error"] == (
                "Only a work item's own date is changed by moving it on the calendar."
            )
        assert self.move(visits, date=date, work_item=item, day="soon").status_code == 400
        assert self.move(visits, date=date, work_item=str(uuid.uuid4()), day="2026-12-18").status_code == 404
        # hr is a guest of the project and did not create it.
        refused = self.move(visits, who="hr", date=date, work_item=item, day="2026-12-18")
        assert refused.status_code == 403
        assert "changes its fields" in refused.json()["error"]
        bare = Issue.objects.create(name="Bare", project=visits["project"], workspace=visits["ws"])
        gone = self.move(visits, date=date, work_item=str(bare.id), day="2026-12-18")
        assert gone.status_code == 404
        assert "has no field" in gone.json()["error"]


@pytest.mark.django_db
def test_the_search_offers_the_work_items_without_the_date(visits):
    visit(visits, "Dated", visited="2026-12-14T09:30")
    visit(visits, "Undated")
    Issue.objects.create(name="Without fields", project=visits["project"], workspace=visits["ws"])
    Issue.objects.filter(name="Undated").update(start_date="2026-12-14")

    def found(name):
        path = f"/api/workspaces/harbour/projects/{visits['project'].id}/search-issues/"
        answer = client_for(visits["handler"]).get(path, {"workspace_search": "false", "teamos_day_none": name})
        assert answer.status_code == 200, answer.json()
        return sorted(i["name"] for i in answer.json())

    assert found(names(visits)["Visited"]) == ["Undated"]
    assert found("start_date") == ["Dated", "Without fields"]
    assert found("teamos_day_created_at") == []
    assert found("target_date") == ["Dated", "Undated", "Without fields"]
