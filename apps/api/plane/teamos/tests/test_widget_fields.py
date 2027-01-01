# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""The company's own fields in the dashboards' widgets (widget_fields.py, ADR 0046)."""

import pytest

from plane.db.models import Issue, IssueLabel, Label
from plane.teamos import widgets
from plane.teamos.models import Dashboard, Field, FieldOption, FieldValue

from .harbour import client_for
from .test_dashboards import LIST, add, behind, board, figures, make, one, value, widget_url  # noqa: F401


@pytest.fixture
def visits(board):  # noqa: F811
    """The board's work items with what a visit leaves on them.

    - Late (Hugo's, unstarted, overdue): Outcome Agreed, Location "Deira ", Surveyor Hugo, Signed yes, Amount 5.
    - Guest's (unstarted): Outcome Declined, Location "deira.", Signed no.
    - Closed (completed): Outcome Agreed, Location "Al Quoz".
    - Survey, of the other project: nothing.
    Spare is a field no work item carries.
    """
    ws = board["ws"]
    made = {
        key: Field.objects.create(workspace=ws, key=key, label=key.capitalize(), type=kind)
        for key, kind in (
            ("outcome", "choice"),
            ("location", "text"),
            ("surveyor", "person"),
            ("signed", "checkbox"),
            ("amount", "number"),
            ("spare", "text"),
        )
    }
    agreed, declined = (
        FieldOption.objects.create(field=made["outcome"], label=label, position=n)
        for n, label in enumerate(("Agreed", "Declined"))
    )

    def give(name, **given):
        issue = Issue.objects.get(name=name)
        for key, (column, what) in given.items():
            FieldValue.objects.create(workspace=ws, issue=issue, field=made[key], **{column: what})

    give(
        "Late",
        outcome=("value_option", agreed),
        location=("value_text", "Deira "),
        surveyor=("value_user", board["handler"]),
        signed=("value_bool", True),
        amount=("value_number", 5),
    )
    give("Guest's", outcome=("value_option", declined), location=("value_text", "deira."), signed=("value_bool", False))
    give("Closed", outcome=("value_option", agreed), location=("value_text", "Al Quoz"))
    return {"fields": made, "agreed": agreed, "declined": declined, **board}


def fields_offered(read):
    """The keys of the company's own fields the editor offers, without Plane's state and label after them."""
    return [f["key"] for f in read["fields"] if not f["key"].startswith("plane:")]


def label(work_item, name):
    issue = Issue.objects.get(name=work_item)
    made, _ = Label.objects.get_or_create(name=name, project=issue.project, workspace=issue.workspace)
    IssueLabel.objects.create(issue=issue, label=made, project=issue.project, workspace=issue.workspace)
    return made


def bars(answer):
    return [(bar["label"], bar["total"]) for bar in answer["bars"]]


def names(group):
    return sorted(item["name"] for item in group["work_items"])


def counted(someone, where, project=None, name="Counted"):
    return figures(someone, "count", {"where": where}, name=name, project=project)["value"]


def refusal(someone, config, kind="count"):
    made = make(someone, name=f"Refused {Dashboard.objects.count()}")
    answer = client_for(someone).post(
        widget_url(made["id"]), {"kind": kind, "title": "T", "config": config}, format="json"
    )
    assert answer.status_code == 400, answer.json()
    return answer.json()["error"]


@pytest.mark.django_db
class TestCountedByAField:
    def test_a_bar_for_each_option_of_a_choice_field(self, visits):
        head, project = visits["head"], visits["project"]
        made = make(head, project=str(project.id))
        widget = add(head, made["id"], kind="bar", title="Outcomes", config={"by": "field:outcome", "stack": True})
        answer = value(head, made["id"], widget["id"])
        assert bars(answer) == [("Agreed", 2), ("Declined", 1)]
        assert (answer["by"], answer["by_label"], answer["total"], answer["more"]) == ("field:outcome", "Outcome", 3, 0)
        assert answer["bars"][0]["id"] == str(visits["agreed"].id) and answer["notes"] == []
        assert answer["stack"] is True and answer["bars"][0]["counts"] == {
            "backlog": 0,
            "unstarted": 1,
            "started": 0,
            "completed": 1,
            "cancelled": 0,
        }
        [group] = behind(head, made["id"], widget["id"], bar=str(visits["agreed"].id))["groups"]
        assert (group["label"], group["total"], names(group)) == ("Agreed", 2, ["Closed", "Late"])

    def test_the_work_items_with_no_value_are_the_last_bar(self, visits):
        head = visits["head"]
        made = make(head)
        widget = add(head, made["id"], kind="bar", title="Outcomes", config={"by": "field:outcome"})["id"]
        answer = value(head, made["id"], widget)
        assert bars(answer) == [("Agreed", 2), ("Declined", 1), ("No value", 1)]
        assert answer["bars"][2]["id"] is None and "counts" not in answer["bars"][0]
        [group] = behind(head, made["id"], widget, bar="none")["groups"]
        assert (group["label"], names(group)) == ("No value", ["Survey"])
        for wrong in ({}, {"bar": "nothing"}, {"bar": str(visits["project"].id)}):
            refused = client_for(head).get(widget_url(made["id"], widget) + "items/", wrong)
            assert refused.status_code == 400 and refused.json()["error"] == "Bar: the id of one of the chart's bars."

    def test_a_text_is_one_bar_whatever_its_case_spacing_and_final_full_stop(self, visits):
        head, project = visits["head"], visits["project"]
        made = make(head, project=str(project.id))
        widget = add(head, made["id"], kind="bar", title="Where", config={"by": "field:location"})["id"]
        answer = value(head, made["id"], widget)
        assert bars(answer) == [("Deira", 2), ("Al Quoz", 1)]
        [group] = behind(head, made["id"], widget, bar=answer["bars"][0]["id"])["groups"]
        assert (group["label"], names(group)) == ("Deira", ["Guest's", "Late"])

    def test_a_person_and_a_checkbox(self, visits):
        project = visits["project"]
        by_person = figures(visits["head"], "bar", {"by": "field:surveyor"}, project=project)
        assert bars(by_person) == [("Handler", 1), ("No value", 2)]
        assert by_person["bars"][0]["id"] == str(visits["handler"].id)
        by_tick = figures(visits["head"], "bar", {"by": "field:signed"}, name="Signed", project=project)
        assert [(b["id"], b["label"], b["total"]) for b in by_tick["bars"]] == [
            ("no", "No", 1),
            ("yes", "Yes", 1),
            (None, "No value", 1),
        ]

    def test_someone_who_is_no_admin_counts_their_own(self, visits):
        """Hugo is counted the work items assigned to him (ADR 0043): "Late" alone, whatever the field."""
        made = make(visits["head"], sharing="workspace", project=str(visits["project"].id))
        widget = add(visits["head"], made["id"], kind="bar", title="Outcomes", config={"by": "field:outcome"})["id"]
        assert bars(value(visits["handler"], made["id"], widget)) == [("Agreed", 1)]
        declined = client_for(visits["handler"]).get(
            widget_url(made["id"], widget) + "items/", {"bar": str(visits["declined"].id)}
        )
        assert declined.status_code == 400

    def test_bars_drawn_sideways(self, visits):
        head = visits["head"]
        made = make(head, project=str(visits["project"].id))
        widget = add(head, made["id"], kind="bar_rows", title="Outcomes", config={"show": "field:outcome"})["id"]
        answer = value(head, made["id"], widget)
        assert answer["bars"] == [
            {"id": str(visits["agreed"].id), "label": "Agreed", "total": 2},
            {"id": str(visits["declined"].id), "label": "Declined", "total": 1},
        ]
        assert (answer["show"], answer["by_label"], answer["total"]) == ("field:outcome", "Outcome", 3)
        [group] = behind(head, made["id"], widget, bar=str(visits["declined"].id))["groups"]
        assert (group["label"], names(group)) == ("Declined", ["Guest's"])

    def test_a_table_with_a_row_for_each_value(self, visits):
        answer = figures(visits["head"], "table", {"rows": "field:outcome"})
        rows = [(r["label"], r["total"], r["pending"], r["completed"], r["overdue"]) for r in answer["rows"]]
        assert rows == [("Agreed", 2, 1, 1, 1), ("Declined", 1, 1, 0, 0), ("No value", 1, 1, 0, 0)]
        assert (answer["rows_by"], answer["rows_label"], answer["notes"]) == ("field:outcome", "Outcome", [])
        assert answer["totals"]["total"] == 4
        timed = figures(visits["head"], "table", {"rows": "field:outcome", "columns": "measures"}, name="Timed")
        assert [(r["label"], r["completed"]) for r in timed["rows"]] == [("Agreed", 1)]
        assert timed["rows_label"] == "Outcome"
        usual = figures(visits["head"], "table", name="Usual")
        assert (usual["rows_by"], usual["rows_label"]) == ("project", None)

    def test_a_field_that_has_gone_says_so(self, visits):
        head = visits["head"]
        made = make(head)
        config = {"by": "field:spare"}
        bar = add(head, made["id"], kind="bar", title="Spare", config=config)["id"]
        table = add(head, made["id"], kind="table", title="Spare", config={"rows": "field:spare"})["id"]
        Field.objects.filter(key="spare").delete()
        answer = value(head, made["id"], bar)
        assert (answer["bars"], answer["by_label"], answer["notes"]) == ([], None, [widgets.GONE_FIELD])
        answer = value(head, made["id"], table)
        assert (answer["rows"], answer["rows_label"], answer["notes"]) == ([], None, [widgets.GONE_FIELD])

    def test_a_retired_field_is_still_counted(self, visits):
        head = visits["head"]
        made = make(head, project=str(visits["project"].id))
        widget = add(head, made["id"], kind="bar", title="Outcomes", config={"by": "field:outcome"})["id"]
        Field.objects.filter(key="outcome").update(retired_at="2026-01-01T00:00:00Z")
        assert bars(value(head, made["id"], widget)) == [("Agreed", 2), ("Declined", 1)]

    def test_what_it_counts_by_is_a_choice_of_its_own_or_a_field(self, visits):
        said = (
            "Count by: choose one of state_group, priority, assignee, project, label, age, or a field of the workspace "
            "(field:<its key>)."
        )
        # A number has too many values to be bars; "nothing" is no field.
        for wrong in ("field:amount", "field:nothing", "field:", "outcome"):
            assert refusal(visits["head"], {"by": wrong}, kind="bar") == said
        assert refusal(visits["head"], {"rows": "field:amount"}, kind="table") == (
            "A row per: choose one of project, assignee, or a field of the workspace (field:<its key>)."
        )
        assert refusal(visits["head"], {"show": "priority"}, kind="bar_rows") == (
            "Show: choose one of state, open_assignee, or a field of the workspace (field:<its key>)."
        )


@pytest.mark.django_db
class TestOnlyWhere:
    def test_a_field_is_or_is_not_a_value(self, visits):
        head, project = visits["head"], visits["project"]
        assert counted(head, [{"field": "outcome", "how": "is", "value": "Agreed"}], project) == 2
        assert counted(head, [{"field": "outcome", "how": "is_not", "value": "Agreed"}], project, "Not") == 1
        # With no value, a work item is not Agreed either: "Survey" is counted with "Guest's".
        assert counted(head, [{"field": "outcome", "how": "is_not", "value": "Agreed"}], name="All") == 2
        assert counted(head, [{"field": "signed", "how": "is", "value": "Yes"}], project, "Signed") == 1
        assert counted(head, [{"field": "signed", "how": "is", "value": "no"}], project, "Unsigned") == 1

    def test_a_text_whatever_its_case_spacing_and_final_full_stop(self, visits):
        head, project = visits["head"], visits["project"]
        assert counted(head, [{"field": "location", "how": "is", "value": " DEIRA"}], project) == 2
        assert counted(head, [{"field": "location", "how": "is", "value": "Deira."}], project, "Stopped") == 2
        assert counted(head, [{"field": "location", "how": "contains", "value": "quoz"}], project, "Part") == 1
        assert counted(head, [{"field": "location", "how": "is", "value": "Dei"}], project, "Whole") == 0
        assert counted(head, [{"field": "location", "how": "is_not", "value": "deira"}], project, "Not") == 1

    def test_a_field_has_a_value_or_none(self, visits):
        head = visits["head"]
        assert counted(head, [{"field": "outcome", "how": "none"}]) == 1
        assert counted(head, [{"field": "surveyor", "how": "any"}], name="Surveyed") == 1
        assert counted(head, [{"field": "amount", "how": "none", "value": "kept out"}], name="Unpriced") == 3
        assert counted(head, [{"field": "spare", "how": "any"}], name="Spare") == 0

    def test_every_condition_is_met(self, visits):
        head, project = visits["head"], visits["project"]
        both = [
            {"field": "outcome", "how": "is", "value": "Agreed"},
            {"field": "location", "how": "is", "value": "Deira"},
        ]
        made = make(head, project=str(project.id))
        number = add(head, made["id"], config={"where": both})
        assert value(head, made["id"], number["id"])["value"] == 1
        [group] = behind(head, made["id"], number["id"])["groups"]
        assert names(group) == ["Late"]
        # The other kinds take the same conditions: a chart counts only those work items.
        chart = add(head, made["id"], kind="bar", title="By state", config={"where": both})
        assert value(head, made["id"], chart["id"])["total"] == 1
        listed = add(head, made["id"], kind="list", title="Listed", config={"where": both})
        assert [item["name"] for item in value(head, made["id"], listed["id"])["items"]] == ["Late"]

    def test_a_condition_is_saved_as_the_field_spells_it(self, visits):
        made = make(visits["head"])
        where = [
            {"field": "outcome", "how": "is", "value": "  agreed "},
            {"field": "amount", "how": "any", "value": "9"},
        ]
        widget = add(visits["head"], made["id"], config={"where": where})
        assert widget["config"]["where"] == [
            {"field": "outcome", "how": "is", "value": "Agreed"},
            {"field": "amount", "how": "any", "value": ""},
        ]
        assert add(visits["head"], made["id"], title="Plain")["config"]["where"] == []

    def test_a_condition_that_cannot_be_asked_is_refused_with_the_reason(self, visits):
        head = visits["head"]
        said = {
            "A list": "Only where: a list of conditions, each with field, how and value.",
            "A field": "Only where: choose a field of the workspace, or the state or a label.",
        }
        assert refusal(head, {"where": "outcome"}) == said["A list"]
        assert refusal(head, {"where": ["outcome"]}) == said["A list"]
        assert refusal(head, {"where": [{"field": "nothing", "how": "any"}]}) == said["A field"]
        assert refusal(head, {"where": [{"how": "any"}]}) == said["A field"]
        assert refusal(head, {"where": [{"field": "surveyor", "how": "is", "value": "Hugo"}]}) == (
            'Only where: "Surveyor" is a person field: choose one of has a value, has no value.'
        )
        assert refusal(head, {"where": [{"field": "outcome", "how": "contains", "value": "Agr"}]}) == (
            'Only where: "Outcome" is a choice field: choose one of is, is not, has a value, has no value.'
        )
        assert refusal(head, {"where": [{"field": "outcome", "how": "is", "value": " "}]}) == (
            'Only where: "Outcome" is: give the value, 255 characters at most.'
        )
        assert refusal(head, {"where": [{"field": "outcome", "how": "is", "value": "Maybe"}]}) == (
            'Only where: "Outcome" has no option "Maybe". Its options: Agreed, Declined.'
        )
        assert refusal(head, {"where": [{"field": "signed", "how": "is", "value": "true"}]}) == (
            'Only where: "Signed" is a checkbox: yes, or no.'
        )
        eleven = [{"field": "outcome", "how": "any"}] * 11
        assert refusal(head, {"where": eleven}) == "Only where: 10 conditions at most."

    def test_a_saved_condition_on_a_field_that_has_gone_matches_nothing(self, visits):
        head = visits["head"]
        made = make(head)
        has = add(head, made["id"], config={"where": [{"field": "spare", "how": "any"}]})["id"]
        lacks = add(head, made["id"], title="Lacks", config={"where": [{"field": "spare", "how": "none"}]})["id"]
        Field.objects.filter(key="spare").delete()
        assert value(head, made["id"], has)["value"] == 0
        assert value(head, made["id"], lacks)["value"] == 4


@pytest.mark.django_db
class TestOnlyWhereOfPlane:
    """Conditions on what Plane keeps by name: the state and the labels."""

    def test_the_state_of_this_name(self, visits):
        head, project = visits["head"], visits["project"]
        assert counted(head, [{"field": "plane:state", "how": "is", "value": "done"}], project) == 1
        assert counted(head, [{"field": "plane:state", "how": "is_not", "value": "Done"}], project, "Not done") == 2
        both = [
            {"field": "plane:state", "how": "is", "value": "Done"},
            {"field": "outcome", "how": "is", "value": "Agreed"},
        ]
        assert counted(head, both, project, "Done and agreed") == 1

    def test_a_label_of_this_name(self, visits):
        head, project = visits["head"], visits["project"]
        label("Late", "Workshop")
        label("Late", "Dubai")
        label("Closed", "Insurer")

        def ask(how, value="", name=""):
            return counted(head, [{"field": "plane:label", "how": how, "value": value}], project, f"{how} {name}")

        assert (ask("is", "workshop"), ask("is_not", "Workshop"), ask("any"), ask("none")) == (1, 2, 2, 1)
        Label.objects.get(name="Insurer").delete()
        assert (ask("any", name="again"), ask("none", name="again")) == (1, 2)

    def test_the_name_is_saved_as_plane_spells_it(self, visits):
        label("Late", "Workshop")
        made = make(visits["head"], project=str(visits["project"].id))
        where = [
            {"field": "plane:state", "how": "is", "value": " done "},
            {"field": "plane:label", "how": "is_not", "value": "WORKSHOP"},
            {"field": "plane:label", "how": "any", "value": "Workshop"},
        ]
        assert add(visits["head"], made["id"], config={"where": where})["config"]["where"] == [
            {"field": "plane:state", "how": "is", "value": "Done"},
            {"field": "plane:label", "how": "is_not", "value": "Workshop"},
            {"field": "plane:label", "how": "any", "value": ""},
        ]

    def test_one_that_cannot_be_asked_is_refused_with_the_reason(self, visits):
        head = visits["head"]

        def refused(**condition):
            return refusal(head, {"where": [condition]})

        assert refused(field="plane:state", how="none") == "Only where: State: choose one of is, is not."
        assert refused(field="plane:label", how="contains", value="Work") == (
            "Only where: Label: choose one of is, is not, has a value, has no value."
        )
        assert refused(field="plane:state", how="is") == "Only where: State is: choose one."
        assert refused(field="plane:label", how="is", value="Nope") == (
            'Only where: no project of the workspace has the label "Nope".'
        )
        assert refused(field="plane:priority", how="is", value="high") == (
            "Only where: choose a field of the workspace, or the state or a label."
        )

    def test_the_editor_offers_the_names_of_the_dashboards_project(self, visits):
        label("Late", "Workshop")
        label("Survey", "Elsewhere")
        head = visits["head"]

        def offered(someone, made):
            read = client_for(someone).get(one(made["id"])).json()
            return {f["key"]: (f["label"], f["options"], f["hows"]) for f in read["fields"] if "plane:" in f["key"]}

        mine = offered(head, make(head, project=str(visits["project"].id)))
        assert mine["plane:label"] == ("Label", ["Urgent", "Workshop"], ["is", "is_not", "any", "none"])
        name, states, hows = mine["plane:state"]
        assert (name, hows) == ("State", ["is", "is_not"]) and "Done" in states and "Triage" not in states
        everywhere = offered(head, make(head, name="Everywhere"))
        assert everywhere["plane:label"][1] == ["Elsewhere", "Urgent", "Workshop"]
        # Todo is a state of both projects, and is offered once.
        assert [state.lower() for state in everywhere["plane:state"][1]].count("todo") == 1
        # Harper opens every shared dashboard, and is told no name of a project she is not in.
        assert offered(visits["hr"], make(head, name="S", sharing="workspace", project=str(visits["survey"].id))) == {}

    def test_a_field_called_as_one_of_them_says_it_is_a_field(self, visits):
        Field.objects.filter(key="outcome").update(label="State")
        made = make(visits["head"], project=str(visits["project"].id))
        read = client_for(visits["head"]).get(one(made["id"])).json()
        assert [f["label"] for f in read["fields"] if "State" in f["label"]] == ["State (field)", "State"]


@pytest.mark.django_db
class TestTheEditor:
    def test_a_dashboard_offers_the_fields_of_its_project(self, visits):
        head = client_for(visits["head"])
        made = make(visits["head"], project=str(visits["project"].id))
        read = head.get(one(made["id"])).json()
        # Spare is on no template and no work item of Claims: it is not offered here.
        assert fields_offered(read) == ["amount", "location", "outcome", "signed", "surveyor"]
        by_key = {f["key"]: f for f in read["fields"]}
        assert by_key["outcome"] == {
            "key": "outcome",
            "label": "Outcome",
            "type": "choice",
            "options": ["Agreed", "Declined"],
            "hows": ["is", "is_not", "any", "none"],
        }
        assert by_key["location"]["hows"] == ["is", "is_not", "contains", "any", "none"]
        assert by_key["amount"]["hows"] == ["any", "none"] and by_key["amount"]["options"] == []
        assert read["hows"][0] == {"id": "is", "label": "is"} and read["hows"][-1]["label"] == "has no value"
        kinds = {kind["kind"]: kind for kind in read["kinds"]}
        offered = [choice for choice in kinds["bar"]["options"][0]["choices"] if choice["id"].startswith("field:")]
        assert offered == [
            {"id": "field:location", "label": "Location"},
            {"id": "field:outcome", "label": "Outcome"},
            {"id": "field:signed", "label": "Signed"},
            {"id": "field:surveyor", "label": "Surveyor"},
        ]
        assert {"id": "field:outcome", "label": "Work items by Outcome"} in kinds["bar_rows"]["options"][0]["choices"]
        assert {"id": "field:outcome", "label": "Outcome"} in kinds["table"]["options"][0]["choices"]

    def test_a_dashboard_of_every_project_offers_the_fields_in_use(self, visits):
        Field.objects.filter(key="signed").update(retired_at="2026-01-01T00:00:00Z")
        Field.objects.filter(key="spare").update(label="Project")
        made = make(visits["head"])
        read = client_for(visits["head"]).get(one(made["id"])).json()
        assert fields_offered(read) == ["amount", "location", "outcome", "spare", "surveyor"]
        by = next(kind for kind in read["kinds"] if kind["kind"] == "bar")["options"][0]["choices"]
        # A field called as one of Plane's own choices says it is a field.
        assert [c["label"] for c in by if str(c["id"]).startswith("field:")] == [
            "Location",
            "Outcome",
            "Project (field)",
            "Surveyor",
        ]
        # The list of dashboards has no dashboard to offer fields for.
        assert client_for(visits["head"]).get(LIST).json()["fields"] == []

    def test_the_fields_of_a_project_the_reader_is_not_in_are_not_offered(self, visits):
        """Harper, the instance admin, opens any shared dashboard, and is told nothing of a project she is not in."""
        issue = Issue.objects.get(name="Survey")
        FieldValue.objects.create(workspace=visits["ws"], issue=issue, field=visits["fields"]["spare"], value_text="x")
        made = make(visits["head"], sharing="workspace", project=str(visits["survey"].id))
        assert fields_offered(client_for(visits["head"]).get(one(made["id"])).json()) == ["spare"]
        read = client_for(visits["hr"]).get(one(made["id"])).json()
        assert read["fields"] == []
        by = next(kind for kind in read["kinds"] if kind["kind"] == "bar")["options"][0]["choices"]
        assert [c["id"] for c in by] == ["state_group", "priority", "assignee", "project", "label", "age"]
