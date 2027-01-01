# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""The template fields as columns of the table of work items (table_columns.py)."""

import uuid

import pytest
from django.db.models import F

from plane.db.models import Issue
from plane.utils.order_queryset import order_issue_queryset

from .harbour import client_for
from .test_goals import link, work  # noqa: F401 (work is a fixture)
from .test_work_items import create, template


def url(claims, rest=""):
    return f"/api/teamos/workspaces/harbour/projects/{claims['project'].id}/table-columns/{rest}"


def read(claims, who="handler"):
    answer = client_for(claims[who]).get(url(claims))
    assert answer.status_code == 200, answer.json()
    return {f["label"]: f for f in answer.json()["fields"]}


@pytest.mark.django_db
def test_each_person_chooses_their_own_columns(claims):
    template(claims)
    before = read(claims)
    # The company goal is every project's first column, and the one shown until the person chooses.
    assert list(before) == ["Company goal", "Workshop name", "Cover", "Estimate", "Visit"]
    assert [label for label, f in before.items() if f["shown"]] == ["Company goal"]
    cover = before["Cover"]["field_id"]
    answer = client_for(claims["handler"]).put(url(claims), {"shown": [cover]}, format="json")
    assert answer.status_code == 200, answer.json()
    assert [label for label, f in read(claims).items() if f["shown"]] == ["Cover"]
    assert [label for label, f in read(claims, "head").items() if f["shown"]] == ["Company goal"]
    assert client_for(claims["handler"]).put(url(claims), {"shown": []}, format="json").status_code == 200
    assert not any(f["shown"] for f in read(claims).values())


@pytest.mark.django_db
def test_the_company_goal_is_a_column_of_every_project(work):  # noqa: F811
    # The Claims project has no template: its only column is the company goal.
    columns = read(work)
    assert list(columns) == ["Company goal"]
    assert columns["Company goal"] == {
        "field_id": "goal",
        "key": "company_goal",
        "label": "Company goal",
        "type": "choice",
        "options": [],
        "shown": True,
    }
    link(work["handler"], work, "Open")
    link(work["handler"], work, "Done", goal="other")
    ids = [str(pk) for pk in Issue.objects.filter(project=work["project"]).values_list("id", flat=True)]
    answer = client_for(work["handler"]).get(url(work, "values/"), {"work_items": ",".join(ids)})
    assert answer.status_code == 200, answer.json()
    named = {Issue.objects.get(id=pk).name: row for pk, row in answer.json()["values"].items()}
    assert named["Open"] == {"goal": "Faster claims"} and named["Done"] == {"goal": "Happier customers"}
    assert all(row == {} for name, row in named.items() if name not in ("Open", "Done"))
    # It sorts by the goal's name, the work items without a goal last either way.
    queryset, by = order_issue_queryset(Issue.objects.filter(project=work["project"]), "-teamos_field__goal")
    order = F(by.lstrip("-")).desc(nulls_last=True)
    assert list(queryset.order_by(order, "-created_at").values_list("name", flat=True))[:2] == ["Done", "Open"]
    # A person may take it out of their table.
    assert client_for(work["handler"]).put(url(work), {"shown": []}, format="json").status_code == 200
    assert read(work)["Company goal"]["shown"] is False


@pytest.mark.django_db
def test_what_is_not_a_column_is_refused(claims):
    template(claims)
    client = client_for(claims["handler"])
    for body in ({}, {"shown": "cover"}, {"shown": [1]}, {"shown": [str(uuid.uuid4())]}):
        assert client.put(url(claims), body, format="json").status_code == 400, body


@pytest.mark.django_db
def test_the_values_are_as_a_person_reads_them(claims):
    survey = template(claims)
    given = {"workshop_name": "Harbour Motors", "cover": "motor", "estimate": "1200.50"}
    first = create(claims, teamos={"template_id": survey["id"], "values": given}).json()["id"]
    ids = {label: f["field_id"] for label, f in read(claims).items()}
    client = client_for(claims["handler"])
    # One that is not a work item of the project is left out.
    answer = client.get(url(claims, "values/"), {"work_items": f"{first},{uuid.uuid4()}"})
    assert answer.status_code == 200, answer.json()
    assert answer.json()["values"] == {
        first: {ids["Workshop name"]: "Harbour Motors", ids["Cover"]: "Motor", ids["Estimate"]: "1200.5"}
    }
    # As a form sends each back, for every field the work item has: a choice by its option's id, an empty one None.
    cover = read(claims)["Cover"]
    motor = next(o["id"] for o in cover["options"] if o["label"] == "Motor")
    sent = {ids["Workshop name"]: "Harbour Motors", ids["Cover"]: motor, ids["Estimate"]: "1200.5", ids["Visit"]: None}
    assert answer.json()["raw"] == {first: sent}
    assert read(claims)["Workshop name"]["options"] == []
    assert client.get(url(claims, "values/"), {"work_items": "nonsense"}).status_code == 400
    many = ",".join(str(uuid.uuid4()) for _ in range(101))
    assert client.get(url(claims, "values/"), {"work_items": many}).status_code == 400


@pytest.mark.django_db
def test_a_guest_gets_only_the_work_items_plane_shows_them(claims, django_user_model):
    survey = template(claims)
    item = create(claims, teamos={"template_id": survey["id"], "values": {"workshop_name": "Harbour"}}).json()["id"]
    project = claims["project"]

    def seen(who):
        answer = client_for(claims[who]).get(url(claims, "values/"), {"work_items": item})
        assert answer.status_code == 200, answer.json()
        return list(answer.json()["values"])

    project.guest_view_all_features = False
    project.save()
    assert seen("handler") == [item]
    assert seen("hr") == []
    project.guest_view_all_features = True
    project.save()
    assert seen("hr") == [item]


@pytest.mark.django_db
def test_the_table_sorts_by_a_field_with_the_empty_ones_last(claims):
    survey = template(claims)

    def item(name, **values):
        given = {"workshop_name": name, **values}
        answer = create(claims, name=name, teamos={"template_id": survey["id"], "values": given})
        assert answer.status_code == 201, answer.json()

    item("beta", cover="Property", estimate="5")
    item("Alpha", cover="Motor", estimate="40")
    item("gamma")
    ids = {label: f["field_id"] for label, f in read(claims).items()}

    def names(order_by):
        # As Plane's paginator orders what order_issue_queryset gives it (plane/utils/paginator.py).
        queryset, by = order_issue_queryset(Issue.objects.filter(project=claims["project"]), order_by)
        descending = by.startswith("-")
        key = F(by.lstrip("-"))
        order = key.desc(nulls_last=True) if descending else key.asc(nulls_last=True)
        return list(queryset.order_by(order, "-created_at").values_list("name", flat=True))

    assert names(f"teamos_field__{ids['Workshop name']}") == ["Alpha", "beta", "gamma"]
    assert names(f"-teamos_field__{ids['Workshop name']}") == ["gamma", "beta", "Alpha"]
    assert names(f"teamos_field__{ids['Cover']}") == ["Alpha", "beta", "gamma"]
    assert names(f"-teamos_field__{ids['Cover']}") == ["beta", "Alpha", "gamma"]
    # A number by its size, not as text.
    assert names(f"teamos_field__{ids['Estimate']}") == ["beta", "Alpha", "gamma"]
    assert names(f"-teamos_field__{ids['Estimate']}") == ["Alpha", "beta", "gamma"]
    # What names no field is Plane's default order.
    for other in ("teamos_field__nonsense", f"teamos_field__{uuid.uuid4()}"):
        assert order_issue_queryset(Issue.objects.all(), other)[1] == "-created_at"

    # And through Plane's own request for the project's work items.
    answer = client_for(claims["handler"]).get(
        f"/api/workspaces/harbour/projects/{claims['project'].id}/issues/",
        {"order_by": f"-teamos_field__{ids['Estimate']}", "per_page": 10, "cursor": "10:0:0"},
    )
    assert answer.status_code == 200, answer.json()
    assert [row["name"] for row in answer.json()["results"]] == ["Alpha", "beta", "gamma"]
