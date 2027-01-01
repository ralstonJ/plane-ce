# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""A table from a file (intake_csv.py): how a CSV reads, what a plan makes of it (the states, fields, template and
hook the project lacks), and its rows through the hook, a part at a time."""

import base64
import io
import zipfile

import pytest

from plane.db.models import Issue, State
from plane.teamos import intake_csv, intake_hooks
from plane.teamos.models import Audit, Field, FieldValue, IntakeDelivery, IntakeHook, WorkItemTemplate

from .harbour import client_for
from .test_intake_hooks import survey, url

# A visit log as another tool exports it: a mark before the first heading, dates without their year, a comma inside
# a cell, and a row nobody named.
VISITS = (
    "\ufeffWorkshop Name,Attendees,Location,Visit Date,Outcome,Status\r\n"
    'Quay Motors,hugo,Port,Dec 23,"Assessed, all good",Planned\r\n'
    "Harbour Garage,lena,Old town,Dec 9,Assessment done,Completed\r\n"
    ",lena,Old town,Dec 9,,Planned\r\n"
    "Pier Auto,hugo,Port,Nov 16,,Completed\r\n"
)
NONE = {"created": 0, "updated": 0, "refused": 0, "ignored": 0}


def sent(content=VISITS, name="Visit log.csv", saved="2026-12-28", **more):
    raw = content.encode("utf-8") if isinstance(content, str) else content
    return {"name": name, "content": base64.b64encode(raw).decode("ascii"), "saved": saved, **more}


def table(claims, body, who="head"):
    return client_for(claims[who]).post(f"{url(claims)}csv/", body, format="json")


def rows(claims, hook, body, who="head"):
    return client_for(claims[who]).post(f"{url(claims)}{hook['id']}/csv/", body, format="json")


def plan_from(reading, **changes):
    """The plan the page sends when nothing it proposes is changed."""
    state = next((c for c in reading["columns"] if c["to"] == "state"), None)
    return {
        "hook": reading["names"]["hook"],
        "template": reading["names"]["template"],
        "columns": [{"name": c["name"], "to": c["to"], **c["field"]} for c in reading["columns"]],
        "found_by": reading["found_by"],
        "states": [
            {"name": v["value"], "group": v["group"]} for v in (state["values"] if state else []) if not v["state"]
        ],
        **changes,
    }


def set_up(claims, content=VISITS, **changes):
    reading = table(claims, sent(content)).json()
    answer = table(claims, sent(content, plan=plan_from(reading, **changes)))
    assert answer.status_code == 201, answer.json()
    return answer.json()["hook"]


def to(reading, **where):
    """The reading's columns with some sent elsewhere: to(reading, Location="nothing")."""
    return [
        {"name": c["name"], "to": where.get(c["name"].replace(" ", "_"), c["to"]), **c["field"]}
        for c in reading["columns"]
    ]


class TestDates:
    @pytest.mark.parametrize(
        "cell,read",
        [
            ("Dec 23", "2026-12-23"),
            ("December 23, 2026", "2026-12-23"),
            ("Wed, Dec 23, 2026", "2026-12-23"),
            ("23 Dec 2026", "2026-12-23"),
            ("23rd December", "2026-12-23"),
            ("2026-12-23", "2026-12-23"),
            ("2026-12-23 09:05", "2026-12-23T09:05"),
            ("December 23, 2026 10:30 PM", "2026-12-23T22:30"),
            ("December 23, 2026 12:15 AM (GMT+4)", "2026-12-23T00:15"),
            ("December 23, 2026 → December 25, 2026", "2026-12-23"),
            ("23/12/2026", "2026-12-23"),
            ("23.12.26", "2026-12-23"),
            ("2026/12/23", "2026-12-23"),
            # Only one reading of it is a day, whatever its column says.
            ("12/23/2026", "2026-12-23"),
            ("03/04/2026", "2026-04-03"),
            ("Feb 30", None),
            ("2026-02-30", None),
            ("Room 12", None),
            ("next week", None),
            ("1234", None),
            ("", None),
        ],
    )
    def test_a_cell_is_read_as_spreadsheets_and_notion_write_a_date(self, cell, read):
        assert intake_csv.day_of(cell, 2026) == read

    def test_a_date_that_could_be_two_days_follows_its_column(self):
        assert intake_csv.day_of("03/04/2026", 2026, day_first=False) == "2026-03-04"
        assert intake_csv.day_first_of(["03/04/2026", "23/04/2026"]) is True
        assert intake_csv.day_first_of(["03/04/2026", "04/23/2026"]) is False
        # Nothing settles it: the day is first.
        assert intake_csv.day_first_of(["03/04/2026", "05/06/2026"]) is True


@pytest.mark.django_db
class TestHowAFileReads:
    def test_a_file_answers_with_what_each_column_would_fill_and_makes_nothing(self, claims):
        answer = table(claims, sent())
        assert answer.status_code == 200, answer.json()
        body = answer.json()
        assert (body["file"], body["title"], body["rows"], body["year"]) == ("Visit log.csv", "Visit log", 4, 2026)
        assert {c["name"]: c["to"] for c in body["columns"]} == {
            "Workshop Name": "name",
            "Attendees": "field",
            "Location": "field",
            "Visit Date": "start_date",
            "Outcome": "field",
            "Status": "state",
        }
        columns = {c["name"]: c for c in body["columns"]}
        # A date is shown as it will be kept, with the year the file was saved in.
        assert columns["Visit Date"]["is_date"] is True
        assert columns["Visit Date"]["samples"] == ["Dec 23", "Dec 9", "Nov 16"]
        assert columns["Visit Date"]["read_as"] == ["2026-12-23", "2026-12-09", "2026-11-16"]
        assert columns["Outcome"]["filled"] == 2
        assert columns["Outcome"]["field"] == {"key": "outcome", "label": "Outcome", "type": "text", "known": False}
        # The states its rows name, which the project lacks, each with the group its name suggests.
        assert columns["Status"]["values"] == [
            {"value": "Planned", "rows": 2, "state": None, "group": "unstarted"},
            {"value": "Completed", "rows": 2, "state": None, "group": "completed"},
        ]
        # No two rows share a name, so a row is found again by it.
        assert body["found_by"] == ["Workshop Name"]
        assert body["names"] == {"hook": "Visit log", "template": "Visit log"}
        assert body["states"] == [{"name": "Todo", "group": "unstarted"}]
        assert not IntakeHook.objects.exists()
        assert not WorkItemTemplate.objects.exists()
        assert not Field.objects.exists()
        assert list(State.objects.filter(project=claims["project"]).values_list("name", flat=True)) == ["Todo"]

    def test_a_date_without_its_year_is_of_the_year_the_file_was_saved_in(self, claims):
        body = table(claims, sent(saved="2025-01-04")).json()
        assert body["year"] == 2025
        assert next(c for c in body["columns"] if c["name"] == "Visit Date")["read_as"][0] == "2025-12-23"

    def test_the_zip_notion_exports_is_read_its_csv_of_every_property(self, claims):
        packed = io.BytesIO()
        with zipfile.ZipFile(packed, "w") as archive:
            folder, made = (
                "Private & Shared/Quay — Visit Log 4332b43d9e628158957ee60d30f3745b",
                (2025, 12, 28, 11, 4, 0),
            )
            archive.writestr(zipfile.ZipInfo(f"{folder}.csv", made), "Workshop Name\r\nQuay Motors\r\n")
            archive.writestr(zipfile.ZipInfo(f"{folder}_all.csv", made), VISITS)
        body = table(claims, sent(packed.getvalue(), name="ExportBlock-34fe.zip", saved="2026-12-28")).json()
        assert body["title"] == "Quay — Visit Log"
        assert [c["name"] for c in body["columns"]][:2] == ["Workshop Name", "Attendees"]
        # The year is the export's own, not the day the zip reached this computer.
        assert body["year"] == 2025

    def test_a_field_the_workspace_has_is_used_again(self, claims):
        survey(claims)
        body = table(claims, sent("Task,Workshop name,Cover\r\nCheck the car,Quay,Motor\r\n")).json()
        columns = {c["name"]: c for c in body["columns"]}
        assert columns["Task"]["to"] == "name"
        assert columns["Workshop name"]["field"] == {
            "key": "workshop_name",
            "label": "Workshop name",
            "type": "text",
            "known": True,
        }
        assert columns["Cover"]["field"]["type"] == "choice"
        # The project has a template of the table's name already, and gets another name proposed.
        named = table(claims, sent("Task\r\nCheck the car\r\n", name="workshop survey.csv")).json()["names"]
        assert named == {"hook": "workshop survey", "template": "workshop survey (2)"}

    def test_headings_are_made_names_a_mapping_can_use(self, claims):
        body = table(claims, sent("Name,No.,,Name,{Cost}\r\nA,1,x,y,2\r\n")).json()
        assert [c["name"] for c in body["columns"]] == ["Name", "No", "Column 3", "Name 2", "Cost"]

    def test_a_spreadsheets_csv_with_semicolons_is_read(self, claims):
        body = table(claims, sent("Name;Lieu\r\nCafé du port;Quai\r\n".encode("cp1252"))).json()
        assert [c["name"] for c in body["columns"]] == ["Name", "Lieu"]
        assert body["columns"][0]["samples"] == ["Café du port"]

    @pytest.mark.parametrize(
        "content,reason",
        [
            (b"", '"Visit log.csv" is empty.'),
            ("Name,Place\r\n", '"Visit log.csv" has its headings and no rows under them.'),
            (
                b"PK\x03\x04 not a zip",
                '"Visit log.csv" is a zip that cannot be read: unzip it and choose its CSV file.',
            ),
            (
                b"\x00\x01\x02 a spreadsheet",
                '"Visit log.csv" is not a CSV file: export the table as CSV, not as a spreadsheet file.',
            ),
        ],
    )
    def test_what_is_no_table_is_refused_with_the_reason(self, claims, content, reason):
        answer = table(claims, sent(content))
        assert answer.status_code == 400
        assert answer.json()["error"] == reason

    def test_a_file_that_did_not_arrive_whole_is_refused(self, claims):
        answer = table(claims, {"name": "Visit log.csv", "content": "not base64!"})
        assert answer.status_code == 400
        assert answer.json()["error"] == '"Visit log.csv" did not arrive whole: choose the file again.'

    def test_a_file_too_large_is_refused(self, claims, monkeypatch):
        monkeypatch.setattr(intake_csv, "MAX_FILE", 20)
        answer = table(claims, sent())
        assert answer.status_code == 413
        assert answer.json()["error"] == '"Visit log.csv" is larger than 0 MB: split the table into smaller files.'

    def test_only_an_admin_of_the_project_reads_a_file(self, claims):
        answer = table(claims, sent(), who="handler")
        assert answer.status_code == 403
        assert answer.json()["error"] == (
            "Only an admin of the Claims project, or of the workspace, sees and changes its hooks."
        )


@pytest.mark.django_db
class TestANewTable:
    def test_a_plan_makes_the_states_fields_template_and_hook_the_project_lacks(self, claims):
        reading = table(claims, sent()).json()
        answer = table(claims, sent(plan=plan_from(reading)))
        assert answer.status_code == 201, answer.json()
        body = answer.json()
        assert body["made"] == {"states": 2, "fields": 3, "templates": 1, "hooks": 1}
        assert body["already"] == {"states": 0, "fields": 0, "templates": 0, "hooks": 0}
        assert "secret" not in body
        states = State.objects.filter(project=claims["project"]).order_by("sequence")
        assert [(s.name, s.group, s.color) for s in states if s.group != "triage"] == [
            ("Todo", "unstarted", states[0].color),
            ("Planned", "unstarted", "#60646C"),
            ("Completed", "completed", "#46A758"),
        ]
        assert sorted(Field.objects.values_list("key", "type")) == [
            ("attendees", "text"),
            ("location", "text"),
            ("outcome", "text"),
        ]
        template = WorkItemTemplate.objects.get(project=claims["project"])
        assert (template.name, template.is_default) == ("Visit log", False)
        assert template.about == 'The columns of the table "Visit log".'
        hook = IntakeHook.objects.get(id=body["hook"]["id"])
        assert (hook.name, hook.template_id, hook.mode, hook.adapter) == ("Visit log", template.id, "upsert", "json")
        assert hook.mapping == {
            "name": "{Workshop Name}",
            "start_date": "{$day.Visit Date}",
            "state": "{Status}",
            "external_id": "{Workshop Name}",
            "fields": {"attendees": "{Attendees}", "location": "{Location}", "outcome": "{Outcome}"},
        }
        # Each is in the audit trail as its own page writes it, and no row became a work item yet.
        said = set(Audit.objects.values_list("action", flat=True))
        assert {"state_added", "hook_added"} <= said
        assert not Issue.objects.exists()

    def test_what_the_project_has_already_is_used_and_not_made_twice(self, claims):
        set_up(claims)
        reading = table(claims, sent()).json()
        assert reading["names"] == {"hook": "Visit log (2)", "template": "Visit log (2)"}
        assert [v["state"] for c in reading["columns"] if c["to"] == "state" for v in c["values"]] == [
            "Planned",
            "Completed",
        ]
        assert all(c["field"]["known"] for c in reading["columns"] if c["to"] == "field")
        answer = table(claims, sent(plan=plan_from(reading, template="Visit log")))
        assert answer.status_code == 201, answer.json()
        assert answer.json()["made"] == {"states": 0, "fields": 0, "templates": 0, "hooks": 1}
        assert answer.json()["already"] == {"states": 0, "fields": 3, "templates": 1, "hooks": 0}
        assert WorkItemTemplate.objects.count() == 1

    def test_a_hook_of_that_name_is_refused_with_the_reason(self, claims):
        set_up(claims)
        reading = table(claims, sent()).json()
        answer = table(claims, sent(plan=plan_from(reading, hook="Visit log")))
        assert answer.status_code == 409
        assert answer.json()["error"] == 'The Claims project already has a hook called "Visit log".'

    def test_a_table_needs_the_column_of_its_rows_names(self, claims):
        reading = table(claims, sent()).json()
        answer = table(claims, sent(plan=plan_from(reading, columns=to(reading, Workshop_Name="nothing"))))
        assert answer.status_code == 400
        assert answer.json()["error"] == "Choose the column that holds each row's name: a work item needs one."
        assert not State.objects.filter(name="Planned").exists()

    def test_rows_found_again_by_what_two_of_them_share_are_refused(self, claims):
        reading = table(claims, sent()).json()
        answer = table(claims, sent(plan=plan_from(reading, found_by=["Location"])))
        assert answer.status_code == 400
        assert answer.json()["error"] == (
            'Rows 3 and 4 have the same Location ("Old town"): found again by it, they would be one work item. '
            "Choose columns that tell every row apart, or none."
        )
        # Two columns together may tell them apart, a date among them as it is read.
        hook = set_up(claims, found_by=["Workshop Name", "Visit Date"])
        assert hook["mapping"]["external_id"] == "{Workshop Name} | {$day.Visit Date}"

    def test_a_template_of_that_name_without_the_fields_is_refused(self, claims):
        survey(claims)
        reading = table(claims, sent()).json()
        answer = table(claims, sent(plan=plan_from(reading, template="Workshop survey")))
        assert answer.status_code == 400
        assert answer.json()["error"] == (
            'The Claims project already has a template "Workshop survey", without the fields attendees, location, '
            "outcome: give this table's template another name, or add them to that one on the Templates page."
        )

    def test_a_column_of_too_many_values_is_no_column_of_states(self, claims, monkeypatch):
        monkeypatch.setattr(intake_csv, "MAX_VALUES", 1)
        reading = table(claims, sent()).json()
        assert next(c for c in reading["columns"] if c["name"] == "Status")["to"] == "field"
        answer = table(claims, sent(plan=plan_from(reading, columns=to(reading, Status="state"))))
        assert answer.status_code == 400
        assert answer.json()["error"] == (
            'The column "Status" has 2 different values: too many to be the states of a project. Send it to a field '
            "instead."
        )

    def test_it_is_all_made_or_none_of_it(self, claims, monkeypatch):
        reading = table(claims, sent()).json()
        monkeypatch.setattr(intake_hooks, "MAX_HOOKS", 0)
        answer = table(claims, sent(plan=plan_from(reading)))
        assert answer.status_code == 409
        assert answer.json()["error"] == "The Claims project has 0 hooks: remove one first."
        assert not State.objects.filter(name="Planned").exists()
        assert not Field.objects.exists()
        assert not WorkItemTemplate.objects.exists()

    def test_only_an_admin_of_the_project_sets_a_table_up(self, claims):
        reading = table(claims, sent()).json()
        assert table(claims, sent(plan=plan_from(reading)), who="handler").status_code == 403
        assert not IntakeHook.objects.exists()


@pytest.mark.django_db
class TestItsRows:
    def test_each_row_becomes_a_work_item_through_the_hook(self, claims):
        hook = set_up(claims)
        answer = rows(claims, hook, sent())
        assert answer.status_code == 200, answer.json()
        body = answer.json()
        assert (body["rows"], body["start"], body["next"], body["more"]) == (4, 0, 4, False)
        assert body["counts"] == {**NONE, "created": 3, "refused": 1}
        # The row nobody named is left out, with its number in the file and the reason.
        assert body["refused"] == [
            {
                "row": 4,
                "reason": 'The work item has no name: the mapping\'s name, "{Workshop Name}", found nothing in this '
                "delivery.",
            }
        ]
        quay = Issue.objects.get(name="Quay Motors")
        assert (quay.state.name, quay.start_date.isoformat()) == ("Planned", "2026-12-23")
        assert (quay.external_source, quay.external_id) == (f"teamos-hook:{hook['id']}", "Quay Motors")
        values = FieldValue.objects.filter(issue=quay).values_list("field__key", "value_text")
        assert dict(values) == {"attendees": "hugo", "location": "Port", "outcome": "Assessed, all good"}
        assert Issue.objects.get(name="Harbour Garage").state.group == "completed"
        assert Issue.objects.get(name="Pier Auto").start_date.isoformat() == "2026-11-16"
        # Each row is in the hook's log, as a delivery's records are.
        log = IntakeDelivery.objects.filter(hook_id=hook["id"])
        assert sorted(log.values_list("result", flat=True)) == ["created", "created", "created", "refused"]
        assert set(log.values_list("channel", "sender")) == {("push", "file: Visit log.csv")}
        assert Audit.objects.get(action="hook_file_imported").summary == (
            'Imported rows 2 to 5 of "Visit log.csv" into the hook "Visit log" of the Claims project: 3 created, '
            "1 refused"
        )

    def test_the_same_table_again_updates_its_rows_and_makes_none_twice(self, claims):
        hook = set_up(claims)
        assert rows(claims, hook, sent()).json()["counts"]["created"] == 3
        later = VISITS.replace(
            "Pier Auto,hugo,Port,Nov 16,,Completed", "Pier Auto,hugo,Port,Nov 17,Not interested,Completed"
        )
        body = rows(claims, hook, sent(later, name="Visit log (1).csv")).json()
        assert body["counts"] == {**NONE, "updated": 3, "refused": 1}
        assert Issue.objects.count() == 3
        pier = Issue.objects.get(name="Pier Auto")
        assert pier.start_date.isoformat() == "2026-11-17"
        assert FieldValue.objects.get(issue=pier, field__key="outcome").value_text == "Not interested"

    def test_a_long_file_goes_in_a_part_at_a_time(self, claims, monkeypatch):
        monkeypatch.setattr(intake_csv, "PART", 2)
        hook = set_up(claims)
        first = rows(claims, hook, sent()).json()
        assert (first["next"], first["more"], first["counts"]) == (2, True, {**NONE, "created": 2})
        assert Issue.objects.count() == 2
        second = rows(claims, hook, sent(start=first["next"])).json()
        assert (second["start"], second["next"], second["more"]) == (2, 4, False)
        assert second["counts"] == {**NONE, "created": 1, "refused": 1}
        assert [r["row"] for r in second["refused"]] == [4]
        # Past its last row there is nothing left to do.
        assert rows(claims, hook, sent(start=4)).json()["counts"] == NONE
        assert rows(claims, hook, sent(start=5)).status_code == 400

    def test_a_cell_that_is_no_date_refuses_its_row_with_what_it_said(self, claims):
        soon = VISITS.replace("Port,Nov 16", "Port,soon")
        reading = table(claims, sent(soon)).json()
        # The column is not all dates any more, so it is proposed as a field: the plan sends it to the date.
        assert next(c for c in reading["columns"] if c["name"] == "Visit Date")["to"] == "field"
        hook = set_up(claims, soon, columns=to(reading, Visit_Date="start_date"))
        body = rows(claims, hook, sent(soon)).json()
        assert body["counts"] == {**NONE, "created": 2, "refused": 2}
        assert body["refused"][1] == {
            "row": 5,
            "reason": 'Start date: "soon" is not a date; send it as YYYY-MM-DD, or a date and time.',
        }

    def test_another_table_is_not_taken_for_this_one(self, claims):
        hook = set_up(claims)
        answer = rows(claims, hook, sent("Garage,Town\r\nQuay Motors,Port\r\n", name="Garages.csv"))
        assert answer.status_code == 409
        assert answer.json()["error"] == (
            '"Garages.csv" has no column "Workshop Name", where the hook "Visit log" reads each row\'s name. Its '
            "columns are: Garage, Town. If this is another table, import it as a new one."
        )
        assert not Issue.objects.exists()

    def test_a_paused_hook_takes_no_file(self, claims):
        hook = set_up(claims)
        IntakeHook.objects.filter(id=hook["id"]).update(paused=True)
        answer = rows(claims, hook, sent())
        assert answer.status_code == 409
        assert answer.json()["error"] == 'The hook "Visit log" is paused: turn it back on to import a file.'

    def test_only_an_admin_of_the_project_imports_rows(self, claims):
        hook = set_up(claims)
        assert rows(claims, hook, sent(), who="handler").status_code == 403
        assert not Issue.objects.exists()
