# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""A person's name is the org chart's: not changed in Plane's profile settings but by the instance admin, and a
rename in the chart is their login's name too (names.py, ADR 0024)."""

import pytest
from rest_framework.test import APIClient

from plane.db.models import User
from plane.teamos.models import Person
from plane.teamos.names import LOCKED, NAME_LOCKED

from .harbour import client_for, make_instance_admin

ME = "/api/users/me/"
PEOPLE = "/api/teamos/workspaces/harbour/people/"


def session(someone):
    """Signed in as the web app is, through Django's session, which the middleware reads."""
    client = APIClient()
    client.force_login(someone)
    return client


@pytest.mark.django_db
class TestProfileSettings:
    def test_a_member_cannot_change_their_name(self, company):
        handler = company["handler"]
        answer = session(handler).patch(ME, {"first_name": "Hugh", "last_name": "Hale"}, format="json")
        assert answer.status_code == 403
        assert answer.json() == {"error": LOCKED, "error_code": NAME_LOCKED, "fields": ["first_name", "last_name"]}
        handler.refresh_from_db()
        assert (handler.first_name, handler.last_name) == ("Handler", "")

    def test_a_workspace_admin_cannot_either(self, company):
        answer = session(company["admin"]).patch(ME, {"last_name": "Someone"}, format="json")
        assert (answer.status_code, answer.json()["fields"]) == (403, ["last_name"])

    def test_the_rest_of_the_profile_still_saves(self, company):
        handler = company["handler"]
        answer = session(handler).patch(
            ME, {"first_name": " Handler ", "last_name": "", "display_name": "hugo"}, format="json"
        )
        assert answer.status_code == 200
        handler.refresh_from_db()
        assert handler.display_name == "hugo"

    def test_a_form_body_cannot_change_it_either(self, company):
        handler = company["handler"]
        answer = session(handler).patch(
            ME, "first_name=Hugh&last_name=Hale", content_type="application/x-www-form-urlencoded"
        )
        assert answer.status_code == 403, answer.content
        assert answer.json()["fields"] == ["first_name", "last_name"]
        assert User.objects.get(id=handler.id).first_name == "Handler"

    def test_a_multipart_body_is_refused(self, company):
        handler = company["handler"]
        answer = session(handler).patch(ME, {"first_name": "Hugh"}, format="multipart")
        assert answer.status_code == 403, answer.content
        assert answer.json()["error_code"] == NAME_LOCKED
        assert User.objects.get(id=handler.id).first_name == "Handler"

    def test_the_instance_admin_changes_their_own(self, company):
        hr = company["hr"]
        assert session(hr).patch(ME, {"first_name": "Harper"}, format="json").status_code == 200
        hr.refresh_from_db()
        assert hr.first_name == "Harper"

    def test_an_account_with_no_name_yet_gives_itself_one(self, company):
        nameless = User.objects.create(email="nameless@example.com", username="nameless", first_name="")
        assert session(nameless).patch(ME, {"first_name": "Nia"}, format="json").status_code == 200
        nameless.refresh_from_db()
        assert nameless.first_name == "Nia"


@pytest.mark.django_db
class TestTheChartNamesTheLogin:
    def test_a_rename_in_the_chart_is_the_login_s_name(self, company):
        hugo = Person.objects.get(full_name="Hugo")
        make_instance_admin(company["hr"])
        answer = client_for(company["hr"]).patch(
            f"{PEOPLE}{hugo.id}/", {"full_name": "Hugo  van der Hale"}, format="json"
        )
        assert answer.status_code == 200
        handler = User.objects.get(pk=company["handler"].pk)
        assert (handler.first_name, handler.last_name) == ("Hugo", "van der Hale")

    def test_a_person_without_a_login_changes_no_one(self, company):
        hugo = Person.objects.get(full_name="Hugo")
        Person.objects.filter(pk=hugo.pk).update(user=None, email="hugo.private@example.com")
        answer = client_for(company["hr"]).patch(f"{PEOPLE}{hugo.id}/", {"full_name": "Hugh"}, format="json")
        assert answer.status_code == 200
        handler = User.objects.get(pk=company["handler"].pk)
        assert handler.first_name == "Handler"
