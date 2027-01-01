# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""A workspace's setup as a file (setup_file.py): what the export holds, and what the import brings back."""

import json

import pytest

from plane.db.models import Label, Project, ProjectMember, State, Workspace, WorkspaceMember
from plane.teamos import setup_file
from plane.teamos.create_rules import access_of
from plane.teamos.errors import TeamosError
from plane.teamos.models import Audit, Dashboard, Field, IntakeHook, KpiScore, Person, WorkItemTemplate

from .conftest import make_project
from .harbour import client_for
from .test_dashboards import add, make
from .test_kpis import form  # noqa: F401 (the fixture: Harbour with its goals)
from .test_work_item_templates import add as add_template

pytestmark = pytest.mark.django_db

HOOKS = "/api/teamos/workspaces/harbour/projects/{}/hooks/"
NONE = dict.fromkeys(setup_file.KINDS, 0)


@pytest.fixture
def setup(claims):
    """Claims (CLM) with a template of three fields, a hook that fills them, and a shared dashboard that times
    its work items between two of them."""
    head, project = claims["head"], claims["project"]
    Label.objects.filter(id=claims["urgent"].id).update(color="#ff0000")
    label, state = claims["urgent"], claims["todo"]
    made = add_template(
        claims,
        name="Shift",
        about=None,
        description_html=None,
        title="Shift {Workshop}",
        is_default=True,
        state_id=str(state.id),
        priority="high",
        label_ids=[str(label.id)],
        fields=[
            {"label": "Clock in", "type": "datetime", "required": True},
            {"label": "Clock out", "type": "datetime"},
            {"label": "Workshop", "type": "choice", "options": ["North", "South"]},
        ],
    )
    assert made.status_code == 201, made.json()
    hook = client_for(head).post(
        HOOKS.format(project.id),
        {
            "name": "Shifts",
            "template_id": made.json()["id"],
            "mapping": {"external_id": "{id}", "fields": {"clock_in": "{start}", "clock_out": "{end}"}},
        },
        format="json",
    )
    assert hook.status_code == 201, hook.json()
    board = make(head, name="Shifts", sharing="workspace", project=str(project.id))
    client_for(head).patch(
        f"/api/teamos/workspaces/harbour/dashboards/{board['id']}/",
        {"time": {"start": "clock_in", "end": "clock_out"}},
        format="json",
    )
    add(head, board["id"], kind="count", title="Done", config={"measure": "completed", "period": "30d"}, width=4)
    add(head, board["id"], kind="bar", title="By state")
    return {**claims, "secret": hook.json()["secret"]}


def wipe(company):
    """As on a clean database: the workspace and its people, none of its setup."""
    IntakeHook.objects.all().delete()
    Dashboard.objects.all().delete()
    WorkItemTemplate.objects.all().delete()
    Field.objects.all().delete()
    Project.objects.filter(workspace=company["ws"]).delete()


def test_the_export_names_things_and_holds_no_secret(setup):
    document = setup_file.exported(setup["ws"])
    text = json.dumps(document, default=str)
    assert setup["secret"] not in text and "secret" not in text and str(setup["project"].id) not in text
    assert document["teamos_setup"] == 1
    [project] = document["projects"]
    assert (project["identifier"], project["labels"]) == ("CLM", [{"name": "Urgent", "color": "#ff0000"}])
    assert [(s["name"], s["group"]) for s in project["states"]] == [("Todo", "unstarted")]
    assert [(f["key"], f["type"], f["options"]) for f in document["fields"]] == [
        ("clock_in", "datetime", []),
        ("clock_out", "datetime", []),
        ("workshop", "choice", ["North", "South"]),
    ]
    [template] = document["templates"]
    assert template["fields"] == [
        {"key": "clock_in", "required": True},
        {"key": "clock_out", "required": False},
        {"key": "workshop", "required": False},
    ]
    assert (template["project"], template["state"], template["labels"]) == ("CLM", "Todo", ["Urgent"])
    [board] = document["dashboards"]
    assert (board["project"], board["sharing"], board["time_start"], board["time_end"]) == (
        "CLM",
        "workspace",
        "clock_in",
        "clock_out",
    )
    assert [(w["kind"], w["title"], w["width"]) for w in board["widgets"]] == [
        ("count", "Done", 4),
        ("bar", "By state", 6),
    ]
    [hook] = document["hooks"]
    assert (hook["project"], hook["template"], hook["mapping"]["fields"]) == (
        "CLM",
        "Shift",
        {"clock_in": "{start}", "clock_out": "{end}"},
    )


def test_the_import_brings_it_back_on_a_clean_workspace(setup):
    document = json.loads(json.dumps(setup_file.exported(setup["ws"]), default=str))
    wipe(setup)
    access = access_of(setup["admin"], setup["ws"])
    answer = setup_file.applied(access, document)
    assert answer["made"] == {**NONE, "projects": 1, "fields": 3, "templates": 1, "dashboards": 1, "hooks": 1}
    assert answer["already"] == NONE
    # The only thing to do by hand: the hook's secret, which nobody was shown.
    # The org structure is the instance admin's, and this admin is not one: left out whole, with the one reason.
    left_out, note = answer["notes"]
    assert left_out.startswith("The org structure was left out: ")
    assert note == (
        'The hook "Shifts" of CLM keeps its address and has a secret nobody was shown: replace the secret; it needs '
        "nothing else."
    )
    # What came back is what was exported.
    again = setup_file.exported(setup["ws"])
    for kind in ("fields", "templates", "dashboards", "hooks", *setup_file.ORG):
        assert again[kind] == document[kind], kind
    # A project comes back with its states and labels; Plane gives a state without a colour its own.
    [was], [now] = document["projects"], again["projects"]
    assert (now["identifier"], now["name"], now["labels"]) == (was["identifier"], was["name"], was["labels"])
    assert [(s["name"], s["group"]) for s in now["states"]] == [(s["name"], s["group"]) for s in was["states"]]
    hook = IntakeHook.objects.get()
    assert str(hook.id) == document["hooks"][0]["id"]
    assert hook.secret_hash and hook.secret_hash != "" and not hook.paused
    assert Dashboard.objects.get().owner == setup["admin"]
    # A second run adds nothing.
    second = setup_file.applied(access, document)
    assert second["made"] == NONE
    assert second["already"] == {**NONE, "projects": 1, "fields": 3, "templates": 1, "dashboards": 1, "hooks": 1}
    assert second["notes"] == [left_out]


def test_what_cannot_be_made_is_left_out_with_its_reason(setup):
    document = json.loads(json.dumps(setup_file.exported(setup["ws"]), default=str))
    wipe(setup)
    document["projects"] = []  # the file names a project it does not hold
    document["dashboards"][0]["project"] = None
    document["dashboards"][0]["widgets"].append({"kind": "gone", "title": "Old"})
    document["hooks"][0] = {**document["hooks"][0], "had_credentials": True}
    answer = setup_file.applied(access_of(setup["admin"], setup["ws"]), document)
    assert answer["made"] == {**NONE, "fields": 3, "dashboards": 1}
    assert 'The template "Shift" was left out: its project, "CLM", is not in the workspace' in answer["notes"]
    assert any(n.startswith('The widget "Old" of the dashboard "Shifts" was left out:') for n in answer["notes"])
    assert any(n.startswith('The dashboard "Shifts" times its work items in progress:') for n in answer["notes"])
    assert Dashboard.objects.get().widgets.count() == 2


def test_only_an_admin_imports_and_only_a_setup_file(setup):
    with pytest.raises(TeamosError) as refused:
        setup_file.applied(access_of(setup["handler"], setup["ws"]), {"teamos_setup": 1})
    assert str(refused.value.detail) == "Only an admin of the workspace imports a setup file."
    with pytest.raises(TeamosError) as refused:
        setup_file.applied(access_of(setup["admin"], setup["ws"]), {"projects": []})
    assert "This is not a TeamOS setup file of version 1" in str(refused.value.detail)


def test_states_by_themselves_go_to_the_project_they_name(setup):
    """A States page's file through the command: each state goes to the project it names."""
    document = {
        "teamos_setup": 1,
        "states": [
            {"project": "CLM", "name": "Killed", "group": "cancelled"},
            {"project": "NOPE", "name": "Killed", "group": "cancelled"},
        ],
    }
    answer = setup_file.applied(access_of(setup["admin"], setup["ws"]), document)
    assert answer["made"] == {**NONE, "states": 1}
    assert answer["notes"] == ['The state "Killed" was left out: its project, "NOPE", is not in the workspace']
    made = State.objects.get(project=setup["project"], name="Killed")
    assert (made.group, made.color, made.default) == ("cancelled", "#60646C", False)
    assert Project.objects.filter(workspace=setup["ws"]).count() == 1


class TestThePagesExportAndImport:
    """Each page exports what it shows and imports it back: States, Templates and Hooks of a project, a
    dashboard."""

    def test_states_go_from_one_project_to_another(self, setup):
        head, ws, project = client_for(setup["head"]), setup["ws"], setup["project"]
        url = "/api/teamos/workspaces/harbour/projects/{}/states/file/"
        State.objects.filter(id=setup["todo"].id).update(default=True)
        more = (("On hold", "unstarted", "#E5852A"), ("Killed", "cancelled", "#9AA4BC"))
        for n, (name, group, color) in enumerate(more):
            State.objects.create(project=project, workspace=ws, name=name, group=group, color=color, sequence=20 + n)
        file = head.get(url.format(project.id))
        assert file.status_code == 200, file.json()
        document = file.json()
        assert sorted(document) == ["exported_at", "states", "teamos_setup"]
        # In the project's order, each naming its project; Plane's Triage is in no file.
        assert [(s["project"], s["name"], s["group"], s["default"]) for s in document["states"]] == [
            ("CLM", "Todo", "unstarted", True),
            ("CLM", "On hold", "unstarted", False),
            ("CLM", "Killed", "cancelled", False),
        ]
        assert document["states"][1]["color"] == "#E5852A"

        # Into another project, whichever project the states were of: those it lacks, after its own.
        other = make_project(setup, name="Depot", identifier="DEP")
        ProjectMember.objects.create(project=other, workspace=ws, member=setup["head"], role=20)
        State.objects.filter(project=other, name="Backlog").update(default=True)
        mine = State.objects.create(
            project=other, workspace=ws, name="ON HOLD", group="started", color="#111111", sequence=99999
        )
        document["states"] += [
            {"project": "CLM", "name": "Parked", "group": "waiting"},
            {"name": " ", "group": "started"},
        ]
        answer = head.post(url.format(other.id), document, format="json")
        assert answer.status_code == 200, answer.json()
        assert answer.json()["made"] == {"states": 2} and answer.json()["already"] == {"states": 1}
        assert answer.json()["notes"] == [
            'The state "Parked" was left out: its group, "waiting", is not one of backlog, unstarted, started, '
            "completed, cancelled",
            'The state " " was left out: it has no name',
        ]
        names = list(State.objects.filter(project=other).order_by("sequence").values_list("name", flat=True))
        assert names == ["Backlog", "To do", "Doing", "Done", "Dropped", "ON HOLD", "Todo", "Killed"]
        # The one that was there, in another case, is as it was; the project keeps its own default.
        mine.refresh_from_db()
        assert (mine.name, mine.group, mine.color) == ("ON HOLD", "started", "#111111")
        assert list(State.objects.filter(project=other, default=True).values_list("name", flat=True)) == ["Backlog"]
        killed = State.objects.get(project=other, name="Killed")
        assert (killed.group, killed.color) == ("cancelled", "#9AA4BC")
        said = list(Audit.objects.filter(action="state_added").order_by("created_at").values_list("summary", flat=True))
        assert said == [
            'Added the state "Todo" to the Depot project, from a setup file',
            'Added the state "Killed" to the Depot project, from a setup file',
        ]
        # Again: nothing more.
        again = head.post(url.format(other.id), document, format="json").json()
        assert again["made"] == {"states": 0} and again["already"] == {"states": 3}
        assert State.objects.filter(project=other).count() == 8

        # Only an admin of the project, or of the workspace, and only a file that holds states.
        handler = client_for(setup["handler"])
        refused = handler.get(url.format(project.id))
        assert refused.status_code == 403
        assert refused.json()["error"] == (
            "Only an admin of the Claims project, or of the workspace, exports and imports its states."
        )
        assert handler.post(url.format(project.id), document, format="json").status_code == 403
        empty = head.post(url.format(other.id), {"teamos_setup": 1, "templates": []}, format="json")
        assert empty.status_code == 400
        assert empty.json()["error"] == "This file holds no states: export one from a page like this one."

    def test_templates_go_from_one_project_to_another(self, setup):
        head = client_for(setup["head"])
        file = head.get(f"/api/teamos/workspaces/harbour/projects/{setup['project'].id}/templates/file/")
        assert file.status_code == 200
        document = file.json()
        assert sorted(document) == ["exported_at", "fields", "teamos_setup", "templates"]
        assert [t["name"] for t in document["templates"]] == ["Shift"] and len(document["fields"]) == 3
        # Into another project of the admin's, whichever project the file's templates were of.
        other = make_project(setup, name="Depot", identifier="DEP")
        ProjectMember.objects.create(project=other, workspace=setup["ws"], member=setup["head"], role=20)
        into = f"/api/teamos/workspaces/harbour/projects/{other.id}/templates/file/"
        answer = head.post(into, document, format="json")
        assert answer.status_code == 200, answer.json()
        assert answer.json()["made"] == {"fields": 0, "templates": 1}
        assert answer.json()["already"] == {"fields": 3, "templates": 0}
        made = WorkItemTemplate.objects.get(project=other)
        assert (made.name, made.is_default) == ("Shift", True)
        # The other project has no state called Todo and no label called Urgent: said, not refused.
        assert any("has no starting state" in note for note in answer.json()["notes"])
        assert head.post(into, document, format="json").json()["already"] == {"fields": 3, "templates": 1}
        # Only who changes the project's templates exports and imports them.
        handler = client_for(setup["handler"])
        assert (
            handler.get(f"/api/teamos/workspaces/harbour/projects/{setup['project'].id}/templates/file/").status_code
            == 403
        )
        refused = handler.post(
            f"/api/teamos/workspaces/harbour/projects/{setup['project'].id}/templates/file/", document, format="json"
        )
        assert refused.status_code == 403

    def test_hooks_come_with_the_template_they_fill(self, setup):
        head = client_for(setup["head"])
        url = HOOKS.format(setup["project"].id) + "file/"
        document = head.get(url).json()
        assert setup["secret"] not in json.dumps(document)
        assert [h["name"] for h in document["hooks"]] == ["Shifts"] and [t["name"] for t in document["templates"]] == [
            "Shift"
        ]
        other = make_project(setup, name="Depot", identifier="DEP")
        ProjectMember.objects.create(project=other, workspace=setup["ws"], member=setup["head"], role=20)
        answer = head.post(HOOKS.format(other.id) + "file/", document, format="json")
        assert answer.status_code == 200, answer.json()
        assert answer.json()["made"] == {"fields": 0, "templates": 1, "hooks": 1}
        hook = IntakeHook.objects.get(project=other)
        assert hook.template.project_id == other.id and hook.mapping["fields"] == {
            "clock_in": "{start}",
            "clock_out": "{end}",
        }
        # The address is taken by the hook it was exported from: this one has its own.
        [note] = [n for n in answer.json()["notes"] if n.startswith('The hook "Shifts"')]
        assert "has a new address" in note
        assert client_for(setup["handler"]).get(url).status_code == 403
        # A file of another page's.
        empty = head.post(url, {"teamos_setup": 1, "dashboards": []}, format="json")
        assert empty.status_code == 400
        assert empty.json()["error"] == "This file holds no hooks: export one from a page like this one."

    def test_a_dashboard_is_exported_and_imported_as_ones_own(self, setup):
        board = Dashboard.objects.get()
        document = (
            client_for(setup["handler"]).get(f"/api/teamos/workspaces/harbour/dashboards/{board.id}/file/").json()
        )
        assert [d["name"] for d in document["dashboards"]] == ["Shifts"] and len(
            document["dashboards"][0]["widgets"]
        ) == 2
        # Who does not see it does not export it.
        assert (
            client_for(setup["newcomer"]).get(f"/api/teamos/workspaces/harbour/dashboards/{board.id}/file/").status_code
            == 404
        )
        document["dashboards"][0]["name"] = "Shifts, mine"
        admin = client_for(setup["admin"])
        ProjectMember.objects.create(project=setup["project"], workspace=setup["ws"], member=setup["admin"], role=20)
        answer = admin.post("/api/teamos/workspaces/harbour/dashboards/file/", document, format="json")
        assert answer.status_code == 200, answer.json()
        assert answer.json() == {"made": {"dashboards": 1}, "already": {"dashboards": 0}, "notes": []}
        mine = Dashboard.objects.get(name="Shifts, mine")
        assert (mine.owner, mine.project, mine.time_start, mine.widgets.count()) == (
            setup["admin"],
            setup["project"],
            "clock_in",
            2,
        )
        # Whoever may add a dashboard imports one, as their own.
        theirs = client_for(setup["handler"]).post(
            "/api/teamos/workspaces/harbour/dashboards/file/", document, format="json"
        )
        assert theirs.json()["made"] == {"dashboards": 1}
        assert Dashboard.objects.filter(name="Shifts, mine", owner=setup["handler"]).exists()


class TestOrgStructureAndGoals:
    """The org structure and the goals go to another workspace: the clean database of another installation."""

    @pytest.fixture
    def elsewhere(self, form):  # noqa: F811
        """Harbour with its goals (test_kpis.form), and an empty workspace of the same instance admin."""
        other = Workspace.objects.create(name="Quay", owner=form["hr"], slug="quay")
        WorkspaceMember.objects.create(workspace=other, member=form["hr"], role=20)
        return {**form, "other": other}

    def test_the_file_holds_the_structure_and_the_goals_without_people(self, elsewhere):
        document = json.loads(json.dumps(setup_file.exported(elsewhere["ws"]), default=str))
        assert [(lv["name"], lv["rank"]) for lv in document["levels"]] == [("Manager", 1), ("Staff", 2)]
        assert document["departments"] == [
            {"name": "Claims", "lead_role": "Head of Claims"},
            {"name": "People", "lead_role": "HR Officer"},
        ]
        # A role comes after the one it reports to.
        assert [(r["name"], r["department"], r["level"], r["reports_to"]) for r in document["roles"]] == [
            ("Head of Claims", "Claims", "Manager", None),
            ("Handler", "Claims", "Staff", "Head of Claims"),
            ("HR Officer", "People", "Staff", "Head of Claims"),
        ]
        assert document["roles"][2]["can_edit_chart"] is True and document["roles"][1]["can_edit_chart"] is None
        text = json.dumps(document)
        assert "Lena" not in text and "@example.com" not in text and "mark" not in text
        assert document["company_goals"] and document["department_goals"] and document["goals"]
        assert sum(g["weight"] for g in document["goals"] if g["role"] == "Handler") == 100

    def test_they_come_back_in_an_empty_workspace(self, elsewhere):
        document = json.loads(json.dumps(setup_file.exported(elsewhere["ws"]), default=str))
        access = access_of(elsewhere["hr"], elsewhere["other"])
        answer = setup_file.applied(access, document)
        for kind in (*setup_file.ORG, *setup_file.GOALS):
            assert answer["made"][kind] == len(document[kind]) > 0, (kind, answer["notes"])
        again = json.loads(json.dumps(setup_file.exported(elsewhere["other"]), default=str))
        for kind in (*setup_file.ORG, *setup_file.GOALS):
            assert again[kind] == document[kind], kind
        # Nobody holds a role there, and nothing was marked.
        assert not Person.objects.filter(workspace=elsewhere["other"]).exists()
        assert not KpiScore.objects.filter(workspace=elsewhere["other"]).exists()
        second = setup_file.applied(access, document)
        assert all(second["made"][kind] == 0 for kind in setup_file.KINDS) and second["notes"] == []

    def test_the_pages_export_and_import_their_part(self, elsewhere):
        hr = client_for(elsewhere["hr"])
        org = hr.get("/api/teamos/workspaces/harbour/structure/file/").json()
        assert sorted(org) == ["departments", "exported_at", "levels", "roles", "teamos_setup"]
        # Lena, an admin of Harbour, changes its goals; Harper is the admin of the other workspace.
        goals = client_for(elsewhere["head"]).get("/api/teamos/workspaces/harbour/kpis/file/").json()
        assert sorted(goals) == ["company_goals", "department_goals", "exported_at", "goals", "teamos_setup"]
        # The goals before the structure they name: each is left out with its reason.
        early = hr.post("/api/teamos/workspaces/quay/kpis/file/", goals, format="json").json()
        assert early["made"]["goals"] == 0
        assert any("is not in the org chart" in note for note in early["notes"])
        made = hr.post("/api/teamos/workspaces/quay/structure/file/", org, format="json")
        assert made.status_code == 200, made.json()
        assert made.json()["made"] == {"departments": 2, "levels": 2, "roles": 3}
        then = hr.post("/api/teamos/workspaces/quay/kpis/file/", goals, format="json").json()
        assert then["made"]["goals"] == len(goals["goals"]), then["notes"]
        # Only the instance admin changes the org structure; only who changes the goals imports them.
        head = client_for(elsewhere["head"])
        assert head.get("/api/teamos/workspaces/harbour/structure/file/").status_code == 403
        assert head.post("/api/teamos/workspaces/harbour/structure/file/", org, format="json").status_code == 403
        assert client_for(elsewhere["handler"]).get("/api/teamos/workspaces/harbour/kpis/file/").status_code == 403
        wrong = hr.post("/api/teamos/workspaces/quay/structure/file/", goals, format="json")
        assert wrong.json()["error"] == "This file holds no org structure: export one from a page like this one."
