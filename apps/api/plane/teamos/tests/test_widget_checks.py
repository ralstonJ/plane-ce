# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""What ADR 0047 adds to the dashboards: conditions on dates (widget_fields.py), the checklist (widget_checks.py), the
work item list's columns (widget_lists.py), a Number's target, and a dashboard that counts everyone's work items."""

import datetime

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from plane.db.models import Issue, IssueActivity, IssueAssignee, IssueLabel, Label, ProjectMember
from plane.teamos import dashboards, setup_file, widget_fields
from plane.teamos.create_rules import access_of
from plane.teamos.field_values import zone_of
from plane.teamos.models import Dashboard, Field, FieldOption, FieldValue, WorkItemTemplate, WorkItemTemplateField
from plane.teamos.permissions import workspace_today

from .harbour import client_for
from .test_dashboards import add, behind, board, figures, make, one, value, widget_url  # noqa: F401
from .test_widget_fields import counted, names, refusal


def give(field, name, **column):
    issue = Issue.objects.get(name=name)
    FieldValue.objects.create(workspace=field.workspace, issue=issue, field=field, **column)


def labelled(name, *work_items):
    made = None
    for issue in Issue.objects.filter(name__in=work_items):
        made, _ = Label.objects.get_or_create(name=name, project=issue.project, workspace=issue.workspace)
        IssueLabel.objects.create(issue=issue, label=made, project=issue.project, workspace=issue.workspace)
    return made


def in_days(ws, days):
    return workspace_today(ws) + datetime.timedelta(days=days)


@pytest.fixture
def papers(board):  # noqa: F811
    """The board's work items of Claims with two documents, Licence (which expires) and Letter (which does not):

    - Late: Licence Checked and expired yesterday, Letter Requested.
    - Guest's: Licence Checked, expiring in 20 days, Letter with no value.
    - Closed: Licence with no value, Letter Checked; its visit was at 09:00 today where the workspace is.
    """
    ws = board["ws"]
    made = {
        key: Field.objects.create(workspace=ws, key=key, label=label, type=kind)
        for key, label, kind in (
            ("licence", "Licence", "choice"),
            ("licence_expiry", "Licence expiry", "date"),
            ("letter", "Letter", "choice"),
            ("visit", "Visit", "datetime"),
            ("note", "Note", "text"),
        )
    }
    options = {
        (key, label): FieldOption.objects.create(field=made[key], label=label, position=n)
        for key in ("licence", "letter")
        for n, label in enumerate(("Requested", "Checked"))
    }
    give(made["licence"], "Late", value_option=options["licence", "Checked"])
    give(made["licence_expiry"], "Late", value_date=in_days(ws, -1))
    give(made["letter"], "Late", value_option=options["letter", "Requested"])
    give(made["licence"], "Guest's", value_option=options["licence", "Checked"])
    give(made["licence_expiry"], "Guest's", value_date=in_days(ws, 20))
    give(made["letter"], "Closed", value_option=options["letter", "Checked"])
    give(made["note"], "Closed", value_text="Paid")
    give(made["visit"], "Closed", value_datetime=at_nine(ws))
    return {"fields": made, "options": options, **board}


def at_nine(ws, days=0):
    return datetime.datetime.combine(in_days(ws, days), datetime.time(9), tzinfo=zone_of(ws))


ROWS = [{"field": "licence", "date": "licence_expiry"}, {"field": "letter", "date": ""}]
COLUMNS = [
    {"label": "Missing", "counts": ["none", "is:Requested"]},
    {"label": "Expired", "counts": ["past"]},
    {"label": "Soon", "counts": ["d30"]},
    {"label": "Checked", "counts": ["is:Checked"]},
]


def lines(answer):
    return [(row["label"], row["cells"]) for row in answer["rows"]]


@pytest.mark.django_db
class TestDates:
    def test_a_date_is_past_near_or_further_away(self, papers):
        head, project = papers["head"], papers["project"]

        def ask(how, days="", field="licence_expiry"):
            where = [{"field": field, "how": how, "value": days}]
            return counted(head, where, project, f"{field} {how} {days}")

        # Not before today: the one 20 days away, and the one with no date at all.
        assert (ask("past"), ask("not_past")) == (1, 2)
        # Today's end is in, and the day it says: 20 days away is within 20 and not beyond it.
        assert (ask("within", "19"), ask("within", "20"), ask("within", 30)) == (0, 1, 1)
        assert (ask("beyond", "19"), ask("beyond", "20")) == (1, 0)
        assert (ask("any"), ask("none")) == (2, 1)

    def test_a_condition_on_a_field_that_has_gone_matches_nothing(self, papers):
        """Also "is not": a list of who may be paid must not let everyone in. Nobody has a value of it, though."""
        head, ws = papers["head"], papers["ws"]
        items = Issue.objects.filter(project=papers["project"])
        for how, wanted in (("is", "Received"), ("is_not", "Received"), ("not_past", ""), ("past", ""), ("any", "")):
            where = [{"field": "gone", "how": how, "value": wanted}]
            assert not widget_fields.matching(items, ws, where).exists(), how
        lacks = [{"field": "gone", "how": "none", "value": ""}]
        assert widget_fields.matching(items, ws, lacks).count() == items.count()
        either = [{"field": "gone", "how": "is_not", "value": "x"}, {"field": "letter", "how": "none", "value": ""}]
        assert 0 < widget_fields.matching(items, ws, either, "any").count() < items.count()
        assert counted(head, [{"field": "letter", "how": "none"}], papers["project"], "Still asked") > 0

    def test_a_date_and_time_is_asked_by_the_workspaces_day(self, papers):
        """09:00 today is not before today, whatever the hour is now, and is within the next day."""
        head, project, ws = papers["head"], papers["project"], papers["ws"]

        def ask(how, value=""):
            where = [{"field": "visit", "how": how, "value": value}]
            return counted(head, where, project, f"{how} {value} {Dashboard.objects.count()}")

        assert (ask("past"), ask("within", "1"), ask("beyond", "1")) == (0, 1, 0)
        FieldValue.objects.filter(field__key="visit").update(value_datetime=at_nine(ws, -1))
        assert (ask("past"), ask("within", "1")) == (1, 0)
        FieldValue.objects.filter(field__key="visit").update(value_datetime=at_nine(ws, 2))
        assert (ask("within", "1"), ask("within", "2"), ask("beyond", "1")) == (0, 1, 1)

    def test_the_days_are_saved_as_text_and_checked(self, papers):
        head = papers["head"]
        made = make(head)
        where = [{"field": "licence_expiry", "how": "within", "value": 30}]
        saved = add(head, made["id"], config={"where": where})["config"]
        assert saved["where"] == [{"field": "licence_expiry", "how": "within", "value": "30"}]
        assert saved["match"] == "all"
        for wrong in ("", "0", "soon", "-3", "4000", True, 2.5):
            assert refusal(head, {"where": [{"field": "licence_expiry", "how": "within", "value": wrong}]}) == (
                'Only where: "Licence expiry" is in the next (days): a number of days, 1 to 3650.'
            )
        assert refusal(head, {"where": [{"field": "licence_expiry", "how": "is", "value": "2026-01-01"}]}) == (
            'Only where: "Licence expiry" is a date field: choose one of is before today, is not before today, '
            "is in the next (days), is further away than (days), has a value, has no value."
        )
        assert refusal(head, {"where": [{"field": "note", "how": "past"}]}) == (
            'Only where: "Note" is a text field: choose one of is, is not, contains, has a value, has no value.'
        )

    def test_one_of_the_conditions_is_enough(self, papers):
        head, project = papers["head"], papers["project"]
        where = [{"field": "licence_expiry", "how": "past"}, {"field": "letter", "how": "none"}]
        every = figures(head, "count", {"where": where}, name="Every", project=project)
        either = figures(head, "count", {"where": where, "match": "any"}, name="Either", project=project)
        assert (every["value"], either["value"]) == (0, 2)
        assert figures(head, "count", {"match": "any"}, name="None asked", project=project)["value"] == 3
        assert refusal(head, {"where": where, "match": "some"}) == "Only where: choose one of all, any."


@pytest.mark.django_db
class TestTheChecklist:
    def test_a_row_a_document_and_a_column_a_state_of_it(self, papers):
        head = papers["head"]
        made = make(head, project=str(papers["project"].id))
        widget = add(head, made["id"], kind="checklist", title="Papers", config={"rows": ROWS, "columns": COLUMNS})
        assert widget["config"]["rows"] == ROWS and widget["config"]["columns"] == COLUMNS
        answer = value(head, made["id"], widget["id"])
        # Late's licence is checked and past its date: it is expired, and not checked as well. A letter has no
        # date, so it is counted nothing under Expired and Soon, which is not 0.
        assert lines(answer) == [("Licence", [1, 1, 1, 1]), ("Letter", [2, None, None, 1])]
        # Its fields are read together, not one at a time.
        with CaptureQueriesContext(connection) as queries:
            value(head, made["id"], widget["id"])
        assert sum('FROM "teamos_field"' in q["sql"] for q in queries) == 1
        assert [(c["label"], c["tone"]) for c in answer["columns"]] == [
            ("Missing", None),
            ("Expired", "danger"),
            ("Soon", "warning"),
            ("Checked", None),
        ]
        # No sum of a column: it would count a work item once for each of its documents.
        assert "totals" not in answer
        assert (answer["total"], answer["notes"]) == (3, [])

        def cell(row, column):
            [group] = behind(head, made["id"], widget["id"], bar=row, point=column)["groups"]
            return group["label"], names(group)

        assert cell("licence", 1) == ("Licence: Expired", ["Late"])
        assert cell("licence", 3) == ("Licence: Checked", ["Guest's"])
        assert cell("letter", 0) == ("Letter: Missing", ["Guest's", "Late"])
        for wrong in ({}, {"bar": "letter"}, {"bar": "letter", "point": 1}, {"bar": "note", "point": 0}):
            refused = client_for(head).get(widget_url(made["id"], widget["id"]) + "items/", wrong)
            assert refused.status_code == 400 and refused.json()["error"] == (
                "Bar and point: the row and the column of one of the checklist's figures."
            )
        assert (
            client_for(head)
            .get(widget_url(made["id"], widget["id"]) + "items/", {"bar": "letter", "point": 9})
            .status_code
            == 400
        )

    def test_with_no_columns_chosen_one_for_each_thing_its_rows_say(self, papers):
        answer = figures(papers["head"], "checklist", {"rows": ROWS}, project=papers["project"])
        assert [c["label"] for c in answer["columns"]] == [
            "Requested",
            "Checked",
            "No value",
            "Past its date",
            "In the next 30 days",
        ]
        assert lines(answer) == [("Licence", [0, 1, 1, 1, 1]), ("Letter", [1, 1, 1, None, None])]
        only = figures(papers["head"], "checklist", {"rows": ROWS[1:]}, name="Letters", project=papers["project"])
        assert [c["label"] for c in only["columns"]] == ["Requested", "Checked", "No value"]

    def test_a_work_item_misses_only_what_its_template_asks_for(self, papers):
        """A template puts its labels on what it makes, so what carries them is asked for that template's fields:
        Closed is a "Partner", who is asked for a letter and for no licence."""
        ws, project = papers["ws"], papers["project"]
        for name, fields, work_items in (("Partner", ["letter"], ["Closed"]), ("Yard", ["licence", "letter"], [])):
            template = WorkItemTemplate.objects.create(workspace=ws, project=project, name=name)
            label = labelled(name, *work_items) or Label.objects.create(name=name, project=project, workspace=ws)
            template.labels.add(label)
            for n, key in enumerate(fields):
                WorkItemTemplateField.objects.create(template=template, field=papers["fields"][key], position=n)
        config = {"rows": ROWS, "columns": [{"label": "", "counts": ["none"]}]}
        answer = figures(papers["head"], "checklist", config, project=project)
        # Late and Guest's carry no template's label, so they are asked for everything, as before.
        assert lines(answer) == [("Licence", [0]), ("Letter", [1])]
        WorkItemTemplate.objects.update(deleted_at=timezone.now())
        again = figures(papers["head"], "checklist", config, name="Again", project=project)
        assert lines(again) == [("Licence", [1]), ("Letter", [1])]

    def test_what_cannot_be_counted_is_refused_with_the_reason(self, papers):
        head = papers["head"]

        def refused(rows=ROWS, columns=()):
            return refusal(head, {"rows": rows, "columns": list(columns)}, kind="checklist")

        assert refused(rows=[]) == "Rows: choose at least one choice field."
        assert refused(rows="licence") == "Rows: a list, each with a field and, if it has one, its date."
        assert refused(rows=[{"field": "note"}]) == "Rows: each is a choice field of the workspace."
        assert refused(rows=[ROWS[0], ROWS[0]]) == 'Rows: "Licence" is there twice.'
        assert refused(rows=[{"field": "licence", "date": "note"}]) == (
            'Rows: the date of "Licence" is a date field of the workspace, or none.'
        )
        assert refused(columns=[{"label": "Empty", "counts": []}]) == 'Column "Empty": choose what it counts.'
        assert refused(columns=[{"counts": ["is:Lost"]}]) == 'Column 1: no field of its rows has the option "Lost".'
        assert refused(columns=[{"counts": ["later"]}]) == (
            "Column 1: choose from none, past, d30, d60, d90, or is:<an option>."
        )
        assert refused(rows=ROWS[1:], columns=[{"label": "Expired", "counts": ["past"]}]) == (
            'Column "Expired": "Past its date" needs a row with a date beside its field.'
        )
        assert refused(columns=[COLUMNS[0]] * 9) == "Columns: 8 at most."
        assert refused(columns=[{"label": "x" * 41, "counts": ["none"]}]) == (
            "Columns: a label is a text of up to 40 characters."
        )

    def test_a_field_that_has_gone_says_so(self, papers):
        head = papers["head"]
        made = make(head, project=str(papers["project"].id))
        widget = add(head, made["id"], kind="checklist", title="Papers", config={"rows": ROWS})["id"]
        FieldValue.objects.filter(field__key="letter").delete()
        Field.objects.filter(key="letter").delete()
        answer = value(head, made["id"], widget)
        assert [row["label"] for row in answer["rows"]] == ["Licence"]
        assert answer["notes"] == ['The field "letter" is no longer in the workspace: change the rows.']

    def test_the_editor_is_offered_what_it_may_count(self, papers):
        made = make(papers["head"], project=str(papers["project"].id))
        read = client_for(papers["head"]).get(one(made["id"])).json()
        kind = next(k for k in read["kinds"] if k["kind"] == "checklist")
        assert kind["parts"] == ["checklist"] and kind["options"] == [] and kind["filters"]
        assert [mark["id"] for mark in read["marks"]] == ["none", "past", "d30", "d60", "d90"]
        assert [match["id"] for match in read["matches"]] == ["all", "any"]


@pytest.mark.django_db
class TestTheListsColumns:
    def test_the_fields_and_what_plane_keeps(self, papers):
        labelled("Yard", "Late")
        IssueActivity.objects.create(
            issue=Issue.objects.get(name="Late"),
            project=papers["project"],
            workspace=papers["ws"],
            field="state",
            verb="updated",
        )
        days = {"Late": 3, "Guest's": 8, "Closed": 1}
        now = timezone.now()
        for name, back in days.items():
            Issue.objects.filter(name=name).update(created_at=now - datetime.timedelta(days=back))
        IssueActivity.objects.filter(field="state").update(created_at=now - datetime.timedelta(days=2))
        columns = ["licence", "licence_expiry", "plane:labels", "plane:waiting", "plane:outstanding", "plane:state"]
        config = {
            "columns": columns,
            "outstanding": {"rows": ROWS, "counts": ["none", "is:Requested", "past"]},
            "sort": "waiting",
        }
        answer = figures(papers["head"], "list", config, project=papers["project"])
        assert [(c["id"], c["label"], c["type"]) for c in answer["columns"]][:2] == [
            ("licence", "Licence", "choice"),
            ("licence_expiry", "Licence expiry", "date"),
        ]
        assert [c["type"] for c in answer["columns"]][2:] == ["labels", "waiting", "outstanding", "state"]
        # The longest in its state first: Guest's since it was made, Late since its last change of state.
        assert [(item["name"], item["values"]["plane:waiting"]) for item in answer["items"]] == [
            ("Guest's", 8),
            ("Late", 2),
            ("Closed", 1),
        ]
        by_name = {item["name"]: item["values"] for item in answer["items"]}
        assert by_name["Late"]["licence"] == "Checked" and by_name["Late"]["plane:labels"] == "Yard"
        assert by_name["Late"]["licence_expiry"] == in_days(papers["ws"], -1).isoformat()
        assert by_name["Late"]["plane:outstanding"] == ["Licence", "Letter"]
        assert by_name["Guest's"]["plane:outstanding"] == ["Letter"]
        assert by_name["Closed"]["plane:outstanding"] == ["Licence"] and "licence" not in by_name["Closed"]
        assert by_name["Closed"]["plane:state"] == "Done"

    def test_in_the_order_of_a_date_field(self, papers):
        config = {"sort": "field:licence_expiry", "columns": ["licence_expiry"]}
        answer = figures(papers["head"], "list", config, project=papers["project"])
        assert [item["name"] for item in answer["items"]] == ["Late", "Guest's", "Closed"]
        assert refusal(papers["head"], {"sort": "field:note"}, kind="list").startswith("Order: choose one of due,")
        by_name = figures(papers["head"], "list", {"sort": "name"}, name="A to Z", project=papers["project"])
        assert [item["name"] for item in by_name["items"]] == ["Closed", "Guest's", "Late"]

    def test_with_none_chosen_it_is_the_list_it_was(self, papers):
        answer = figures(papers["head"], "list", project=papers["project"])
        assert answer["columns"] == [] and answer["items"][0]["values"] == {}

    def test_a_column_that_cannot_be_shown_is_refused_with_the_reason(self, papers):
        head = papers["head"]
        assert refusal(head, {"columns": ["nothing"]}, kind="list") == (
            "Columns: choose fields of the workspace, or what Plane keeps."
        )
        assert refusal(head, {"columns": "licence"}, kind="list") == "Columns: a list of fields, by their keys."
        assert refusal(head, {"columns": ["plane:outstanding"]}, kind="list") == (
            "Outstanding: choose the fields it looks at."
        )
        assert refusal(head, {"columns": ["licence"] * 7}, kind="list") == "Columns: 6 at most."

    def test_a_column_whose_field_has_gone_is_not_shown(self, papers):
        head = papers["head"]
        made = make(head, project=str(papers["project"].id))
        config = {"columns": ["note", "licence"], "sort": "field:visit"}
        widget = add(head, made["id"], kind="list", title="Files", config=config)["id"]
        FieldValue.objects.filter(field__key__in=["note", "visit"]).delete()
        Field.objects.filter(key__in=["note", "visit"]).delete()
        answer = value(head, made["id"], widget)
        assert [c["id"] for c in answer["columns"]] == ["licence"] and len(answer["items"]) == 3


@pytest.mark.django_db
class TestNumbersAndBars:
    def test_a_number_out_of_a_target_and_in_red(self, papers):
        head = papers["head"]
        answer = figures(head, "count", {"target": 80, "alert": True}, project=papers["project"])
        assert (answer["value"], answer["target"], answer["alert"]) == (3, 80, True)
        plain = figures(head, "count", name="Plain", project=papers["project"])
        assert (plain["target"], plain["alert"]) == (None, False)
        for wrong in (0, "80", True, 1.5):
            assert refusal(head, {"target": wrong}) == "Target: a whole number, 1 to 1,000,000, or none."
        assert refusal(head, {"target": 5, "measure": "total_time"}) == (
            "Target: only for a number of work items, not for a time."
        )

    def test_a_bar_for_each_label(self, papers):
        labelled("Yard", "Late", "Closed")
        labelled("Partner", "Closed")
        head = papers["head"]
        made = make(head, project=str(papers["project"].id))
        config = {"by": "label", "stack": True, "labels": {"completed": "Approved"}}
        widget = add(head, made["id"], kind="bar", title="By kind", config=config)["id"]
        answer = value(head, made["id"], widget)
        assert [(b["id"], b["label"], b["total"]) for b in answer["bars"]] == [
            ("Yard", "Yard", 2),
            ("Partner", "Partner", 1),
            (None, "No label", 1),
        ]
        assert answer["bars"][0]["counts"]["completed"] == 1 and answer["total"] == 3
        assert [g["label"] for g in answer["groups"]] == ["Backlog", "Todo", "In progress", "Approved", "Cancelled"]
        [yard] = behind(head, made["id"], widget, bar="Yard")["groups"]
        [none] = behind(head, made["id"], widget, bar="none")["groups"]
        assert (names(yard), none["label"], names(none)) == (["Closed", "Late"], "No label", ["Guest's"])


@pytest.mark.django_db
class TestCountingEveryone:
    """A dashboard an admin lets count everyone's work items. Hugo is in Claims, where Late alone is his."""

    def shared(self, papers, **more):
        return make(papers["head"], sharing="workspace", project=str(papers["project"].id), **more)

    def test_its_viewers_are_counted_every_work_item_of_its_project(self, papers):
        head, hugo = papers["head"], papers["handler"]
        own = self.shared(papers)
        every = self.shared(papers, name="Everyone's", counts_everyone=True)
        assert (own["counts_everyone"], every["counts_everyone"]) == (False, True)
        for made, total in ((own, 1), (every, 3)):
            number = add(head, made["id"])["id"]
            assert value(hugo, made["id"], number)["value"] == total
            assert behind(hugo, made["id"], number)["groups"][0]["total"] == total
            papers_table = add(head, made["id"], kind="checklist", title="Papers", config={"rows": ROWS})["id"]
            assert value(hugo, made["id"], papers_table)["total"] == total
        IssueAssignee.objects.create(
            issue=Issue.objects.get(name="Closed"), assignee=head, project=papers["project"], workspace=papers["ws"]
        )
        by_person = add(head, every["id"], kind="bar", title="Who", config={"by": "assignee"})["id"]
        assert {bar["label"] for bar in value(hugo, every["id"], by_person)["bars"]} == {
            "Handler",
            "Head",
            "Unassigned",
        }

    def test_never_more_than_they_could_open_in_plane(self, papers):
        """A guest where guests see only their own is counted those they created, on such a dashboard too."""
        made = self.shared(papers, counts_everyone=True)
        number = add(papers["head"], made["id"])["id"]
        member = ProjectMember.objects.filter(project=papers["project"], member=papers["handler"])
        member.update(role=5)
        papers["project"].guest_view_all_features = False
        papers["project"].save()
        assert value(papers["handler"], made["id"], number)["value"] == 0
        member.update(is_active=False)
        assert client_for(papers["handler"]).get(one(made["id"])).status_code == 404

    def test_an_admin_alone_turns_it_on_and_its_owner_may_turn_it_off(self, papers):
        hugo, project = client_for(papers["handler"]), str(papers["project"].id)
        url = "/api/teamos/workspaces/harbour/dashboards/"
        refused = hugo.post(url, {"name": "Mine", "project": project, "counts_everyone": True}, format="json")
        assert refused.status_code == 403 and refused.json()["error"] == dashboards.EVERYONE_BY_ADMINS
        mine = make(papers["handler"], name="Mine", project=project)
        refused = hugo.patch(one(mine["id"]), {"counts_everyone": True}, format="json")
        assert refused.status_code == 403 and refused.json()["error"] == dashboards.EVERYONE_BY_ADMINS
        assert hugo.get(one(mine["id"])).json()["may_count_everyone"] is False
        assert client_for(papers["head"]).get(url).json()["may_count_everyone"] is True

        Dashboard.objects.filter(id=mine["id"]).update(counts_everyone=True)
        kept = hugo.patch(one(mine["id"]), {"name": "Mine still", "counts_everyone": True}, format="json")
        assert kept.status_code == 200 and kept.json()["dashboard"]["counts_everyone"] is True
        off = hugo.patch(one(mine["id"]), {"counts_everyone": False}, format="json")
        assert off.json()["dashboard"]["counts_everyone"] is False

    def test_it_goes_with_its_project(self, papers):
        head, hugo = client_for(papers["head"]), client_for(papers["handler"])
        none = head.post(
            "/api/teamos/workspaces/harbour/dashboards/", {"name": "All", "counts_everyone": True}, format="json"
        )
        assert none.status_code == 400
        assert none.json()["error"] == "Count everyone's work items: choose the dashboard's project first."
        made = self.shared(papers, counts_everyone=True)
        moved = head.patch(one(made["id"]), {"project": str(papers["survey"].id)}, format="json").json()["dashboard"]
        assert moved["counts_everyone"] is True
        gone = head.patch(one(made["id"]), {"project": None}, format="json").json()["dashboard"]
        assert gone["counts_everyone"] is False
        # An owner who is no admin and picks another project loses an admin's word for the first.
        mine = make(papers["handler"], name="Mine")
        Dashboard.objects.filter(id=mine["id"]).update(counts_everyone=True, project=papers["survey"])
        moved = hugo.patch(one(mine["id"]), {"project": str(papers["project"].id)}, format="json").json()["dashboard"]
        assert moved["counts_everyone"] is False

    def test_a_copy_of_one_counts_its_viewers_own(self, papers):
        made = self.shared(papers, counts_everyone=True)
        copied = make(papers["handler"], name="Copy", copy_of=made["id"], project=str(papers["project"].id))
        assert copied["counts_everyone"] is False

    def test_a_file_carries_it_and_only_an_admins_import_keeps_it(self, papers):
        made = self.shared(papers, counts_everyone=True)
        head = access_of(papers["head"], papers["ws"])
        saved = setup_file.dashboard_file(head, made["id"])
        assert saved["dashboards"][0]["counts_everyone"] is True
        saved["dashboards"][0]["name"] = "Brought"
        for someone, kept in ((papers["head"], True), (papers["handler"], False)):
            answer = client_for(someone).post("/api/teamos/workspaces/harbour/dashboards/file/", saved, format="json")
            assert answer.status_code < 300, answer.json()
            brought = Dashboard.objects.get(name="Brought", owner=someone)
            assert brought.counts_everyone is kept, answer.json()
