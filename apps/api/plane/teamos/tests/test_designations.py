# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Designations on Plane's Members settings page (designations.py): every member reads each member's role in the org
chart; the instance admin and the workspace's admins give a member a role, or change it.

In Harbour the HR officer is the instance admin, `admin` is an admin of the workspace who is not, the head of claims
is a member like any other, and the newcomer is a member who is not in the chart yet."""

import datetime
import uuid

import pytest
from django.utils import timezone

from plane.db.models import User, WorkspaceMember
from plane.teamos.models import Audit, Person, PersonHistory, Role
from plane.teamos.permissions import DESIGNATION_ASSIGNERS_ONLY, NOT_A_MEMBER, workspace_today

from .harbour import LONG_AGO, client_for, user

URL = "/api/teamos/workspaces/harbour/designations/"
NOT_TODAY = (
    "{name} is in the org chart but not today (due to start, or has left): ask the instance admin to change them on "
    "the People page."
)
DEACTIVATED = (
    'The role "HR Officer" is deactivated: those who hold it keep it, and it cannot be given to anyone new. Choose '
    "another role, or reactivate it on the Structure page."
)


def answer(response):
    return response.status_code, response.json()


def read(company, who):
    return client_for(company[who]).get(URL)


def give(company, member, role, who="admin"):
    """Give the member the role (a Role, or an id), as the Members page does."""
    role_id = getattr(role, "id", role)
    return client_for(company[who]).post(f"{URL}members/{member.id}/", {"role_id": str(role_id)}, format="json")


def shown(company, role):
    """A member's role as the answer gives it."""
    return {"role_id": str(role.id), "role_name": role.name, "department_name": role.department.name}


def today_of(company):
    return workspace_today(company["ws"])


def hugo():
    return Person.objects.get(full_name="Hugo")


def changes():
    """The history rows and the audit rows a given role writes."""
    return PersonHistory.objects.count(), Audit.objects.filter(action__in=("person_added", "person_changed")).count()


@pytest.mark.django_db
class TestReading:
    def test_every_member_reads_each_member_s_role(self, company):
        body = read(company, "handler").json()
        assert (body["can_assign"], body["assign_refusal"]) == (False, DESIGNATION_ASSIGNERS_ONLY)
        assert body["members"][str(company["handler"].id)] == {
            "person_id": str(hugo().id),
            **shown(company, company["handler_role"]),
        }
        assert [(r["department_name"], r["name"], r["is_active"], r["member_count"]) for r in body["roles"]] == [
            ("Claims", "Head of Claims", True, 1),
            ("Claims", "Handler", True, 1),
            ("People", "HR Officer", True, 1),
        ]

    def test_a_member_who_is_not_in_the_chart_today_has_no_role_to_show(self, company):
        Person.objects.filter(full_name="Hugo").update(end_date=today_of(company) - datetime.timedelta(days=1))
        members = read(company, "head").json()["members"]
        assert sorted(members) == sorted(str(company[who].id) for who in ("head", "hr"))

    def test_the_admins_and_the_instance_admin_are_told_they_may_give_roles(self, company):
        for who in ("admin", "hr"):
            body = read(company, who).json()
            assert (body["can_assign"], body["assign_refusal"]) == (True, None)

    def test_someone_outside_the_workspace_reads_nothing(self, company):
        refused = client_for(user("stranger")).get(URL)
        assert answer(refused) == (403, {"error": NOT_A_MEMBER, "code": "not_a_member"})


@pytest.mark.django_db
class TestWhoGivesARole:
    def test_a_member_is_refused(self, company):
        refused = give(company, company["newcomer"], company["handler_role"], who="head")
        assert answer(refused) == (403, {"error": DESIGNATION_ASSIGNERS_ONLY, "code": "not_allowed"})
        assert not Person.objects.filter(user=company["newcomer"]).exists()
        moved = give(company, company["handler"], company["officer"], who="head")
        assert answer(moved) == (403, {"error": DESIGNATION_ASSIGNERS_ONLY, "code": "not_allowed"})
        assert hugo().role_id == company["handler_role"].id

    def test_an_admin_of_the_workspace_gives_a_member_a_role(self, company):
        assert give(company, company["newcomer"], company["handler_role"], who="admin").status_code == 200
        assert Person.objects.get(user=company["newcomer"]).role_id == company["handler_role"].id

    def test_the_instance_admin_gives_one_too(self, company):
        assert give(company, company["newcomer"], company["handler_role"], who="hr").status_code == 200
        assert Person.objects.get(user=company["newcomer"]).role_id == company["handler_role"].id


@pytest.mark.django_db
class TestGivingARole:
    def test_a_member_who_is_not_in_the_chart_joins_it_today_in_that_role(self, company):
        given = give(company, company["newcomer"], company["handler_role"])
        assert given.status_code == 200
        person = Person.objects.get(user=company["newcomer"])
        assert (person.full_name, person.email, person.role_id) == (
            "Newcomer",
            "newcomer@example.com",
            company["handler_role"].id,
        )
        assert (person.start_date, person.end_date) == (today_of(company), None)
        assert given.json()["members"][str(company["newcomer"].id)] == {
            "person_id": str(person.id),
            **shown(company, company["handler_role"]),
        }
        joined = PersonHistory.objects.get(person=person)
        assert (joined.kind, joined.role_id, joined.effective_date) == (
            "join",
            company["handler_role"].id,
            today_of(company),
        )
        assert joined.applied_at is not None and joined.changed_by_id == company["admin"].id
        row = Audit.objects.get(action="person_added")
        assert row.summary == 'Gave Newcomer the role "Handler" in "Claims" from the Members page'
        assert row.actor_user_id == company["admin"].id

    def test_a_member_who_is_in_the_chart_moves_to_the_role_today(self, company):
        # A reporting role of his own, which the move ends: he follows the role map again.
        Person.objects.filter(full_name="Hugo").update(reports_to_role=company["officer"])
        given = give(company, company["handler"], company["officer"])
        assert given.status_code == 200
        person = hugo()
        assert (person.role_id, person.reports_to_role_id) == (company["officer"].id, None)
        assert given.json()["members"][str(company["handler"].id)] == {
            "person_id": str(person.id),
            **shown(company, company["officer"]),
        }
        moved = PersonHistory.objects.get(person=person)
        assert (moved.kind, moved.role_id, moved.effective_date) == ("move", company["officer"].id, today_of(company))
        assert moved.applied_at is not None and moved.changed_by_id == company["admin"].id
        row = Audit.objects.get(action="person_changed")
        assert row.summary == 'Hugo: role changed from "Handler" to "HR Officer" from the Members page'
        assert (row.before, row.after) == (
            {"role_id": str(company["handler_role"].id)},
            {"role_id": str(company["officer"].id)},
        )
        assert row.actor_user_id == company["admin"].id

    def test_the_role_they_hold_already_changes_nothing(self, company):
        assert give(company, company["handler"], company["handler_role"]).status_code == 200
        assert hugo().role_id == company["handler_role"].id
        assert changes() == (0, 0)

    def test_someone_given_the_role_they_stood_in_for_no_longer_stands_in(self, company):
        senior = Role.objects.create(
            workspace=company["ws"],
            department=company["claims"],
            level=company["staff"],
            name="Senior Handler",
            reports_to_role=company["head_role"],
            acting_person=hugo(),
        )
        assert give(company, company["handler"], senior).status_code == 200
        senior.refresh_from_db()
        assert senior.acting_person_id is None and hugo().role_id == senior.id


@pytest.mark.django_db
class TestRefusals:
    """Each refusal says why, and changes nothing."""

    def test_a_role_is_required(self, company):
        url = f"{URL}members/{company['newcomer'].id}/"
        none = client_for(company["admin"]).post(url, {}, format="json")
        assert answer(none) == (
            400,
            {"error": "role_id is required.", "code": "invalid", "fields": {"role_id": "role_id is required."}},
        )
        bad = client_for(company["admin"]).post(url, {"role_id": "the best one"}, format="json")
        assert (bad.status_code, bad.json()["fields"]) == (
            400,
            {"role_id": "role_id must be an id, not 'the best one'."},
        )
        assert changes() == (0, 0)

    def test_a_role_that_is_not_in_the_chart_is_refused(self, company):
        refused = give(company, company["newcomer"], uuid.uuid4())
        assert answer(refused) == (
            409,
            {"error": "The role does not exist, or it has been retired.", "code": "breaks_the_chart"},
        )
        assert not Person.objects.filter(user=company["newcomer"]).exists()

    def test_a_deactivated_role_is_given_to_nobody_new(self, company):
        Role.objects.filter(pk=company["officer"].pk).update(deactivated_at=timezone.now())
        refused = give(company, company["newcomer"], company["officer"])
        assert answer(refused) == (409, {"error": DEACTIVATED, "code": "breaks_the_chart"})
        assert not Person.objects.filter(user=company["newcomer"]).exists()

    def test_nor_to_someone_who_holds_another_role(self, company):
        Role.objects.filter(pk=company["officer"].pk).update(deactivated_at=timezone.now())
        refused = give(company, company["handler"], company["officer"])
        assert answer(refused) == (409, {"error": DEACTIVATED, "code": "breaks_the_chart"})
        assert hugo().role_id == company["handler_role"].id
        assert changes() == (0, 0)

    def test_those_who_hold_a_deactivated_role_keep_it(self, company):
        Role.objects.filter(pk=company["officer"].pk).update(deactivated_at=timezone.now())
        kept = give(company, company["hr"], company["officer"])
        assert kept.status_code == 200
        assert kept.json()["members"][str(company["hr"].id)]["role_id"] == str(company["officer"].id)
        assert changes() == (0, 0)

    @pytest.mark.parametrize("how", ["never a member", "removed from the workspace", "switched off in God mode"])
    def test_an_account_that_is_not_an_active_member_is_not_found(self, company, how):
        someone = user("stranger") if how == "never a member" else company["newcomer"]
        if how == "removed from the workspace":
            WorkspaceMember.objects.filter(workspace=company["ws"], member=someone).update(is_active=False)
        if how == "switched off in God mode":
            User.objects.filter(pk=someone.pk).update(is_active=False)
        refused = give(company, someone, company["handler_role"])
        message = "That account is not an active member of this workspace."
        assert answer(refused) == (404, {"error": message, "code": "not_found", "fields": {"user_id": message}})
        assert not Person.objects.filter(user=someone).exists()

    def test_someone_who_has_left_the_chart_is_the_instance_admin_s_to_change(self, company):
        Person.objects.filter(full_name="Hugo").update(end_date=today_of(company) - datetime.timedelta(days=1))
        refused = give(company, company["handler"], company["officer"])
        message = NOT_TODAY.format(name="Hugo")
        assert answer(refused) == (409, {"error": message, "code": "conflict", "fields": {"user_id": message}})
        assert hugo().role_id == company["handler_role"].id
        assert changes() == (0, 0)

    def test_so_is_someone_who_is_due_to_start(self, company):
        Person.objects.create(
            workspace=company["ws"],
            full_name="Newcomer",
            email="newcomer@example.com",
            role=company["handler_role"],
            user=company["newcomer"],
            start_date=today_of(company) + datetime.timedelta(days=1),
        )
        refused = give(company, company["newcomer"], company["officer"])
        message = NOT_TODAY.format(name="Newcomer")
        assert answer(refused) == (409, {"error": message, "code": "conflict", "fields": {"user_id": message}})
        assert Person.objects.get(user=company["newcomer"]).role_id == company["handler_role"].id
        assert changes() == (0, 0)

    def test_a_member_whose_email_another_person_has_is_refused(self, company):
        Person.objects.create(
            workspace=company["ws"],
            full_name="Nora",
            email="newcomer@example.com",
            role=company["handler_role"],
            start_date=LONG_AGO,
            link_by_email=False,
        )
        refused = give(company, company["newcomer"], company["handler_role"])
        message = "Nora already has the email newcomer@example.com in the chart."
        assert answer(refused) == (409, {"error": message, "code": "conflict", "fields": {"email": message}})
        assert not Person.objects.filter(user=company["newcomer"]).exists()
