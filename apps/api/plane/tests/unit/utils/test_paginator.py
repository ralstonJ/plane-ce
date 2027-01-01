# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import pytest
from django.db import connection  # TEAMOS: counts queries
from django.db.models import Func, OuterRef, Subquery  # TEAMOS: a page of a list
from django.test import RequestFactory
from django.test.utils import CaptureQueriesContext  # TEAMOS: counts queries
from rest_framework.exceptions import ParseError
from rest_framework.request import Request

from plane.db.models import Issue, IssueLabel, Label, Project, State  # TEAMOS: IssueLabel, Label
from plane.utils.paginator import (
    BasePaginator,
    Cursor,
    CursorResult,
    GroupedOffsetPaginator,
    SubGroupedOffsetPaginator,
)


class _StubGroupedPaginator:
    """Stand-in for GroupedOffsetPaginator/SubGroupedOffsetPaginator that
    records its constructor kwargs without touching the DB/ORM. The security
    property under test lives entirely in BasePaginator.paginate() — by the
    time a real paginator class would run a query, the field name has
    already been validated (or rejected)."""

    def __init__(self, **kwargs):
        self.kwargs = kwargs

    def get_result(self, limit, cursor):
        return CursorResult(
            results=[],
            next=Cursor(limit, 1, False, False),
            prev=Cursor(limit, -1, True, False),
            hits=0,
            max_hits=0,
        )

    def process_results(self, results):
        return results


def _make_request(**params):
    django_request = RequestFactory().get("/fake-url/", data=params)
    return Request(django_request)


@pytest.mark.unit
class TestPaginateGroupByValidation:
    """Regression tests for GHSA-wwgj-929g-42cm.

    BasePaginator.paginate() is the single chokepoint all group_by/sub_group_by
    call sites (public Spaces endpoint + 5 authenticated issue/cycle/module/
    workspace endpoints) funnel through. It must reject any field name outside
    ISSUE_GROUP_BY_ALLOWLIST with a 400 (ParseError), before the value ever
    reaches a real paginator's F()/.values()/.order_by()/Window partition_by.
    """

    def test_invalid_group_by_raises_parse_error(self):
        request = _make_request(group_by="created_by__password")
        with pytest.raises(ParseError):
            BasePaginator().paginate(
                request=request,
                queryset=None,
                paginator_cls=_StubGroupedPaginator,
                group_by_field_name="created_by__password",
                group_by_fields=[],
                count_filter=None,
            )

    def test_invalid_sub_group_by_raises_parse_error(self):
        # A valid group_by paired with an invalid sub_group_by must still be
        # rejected — the PoC in the advisory used exactly this combination
        # (group_by=state_id&sub_group_by=created_by__password).
        request = _make_request(group_by="priority", sub_group_by="workspace__secret_key")
        with pytest.raises(ParseError):
            BasePaginator().paginate(
                request=request,
                queryset=None,
                paginator_cls=_StubGroupedPaginator,
                group_by_field_name="priority",
                group_by_fields=[],
                sub_group_by_field_name="workspace__secret_key",
                sub_group_by_fields=[],
                count_filter=None,
            )

    def test_unrecognised_field_never_reaches_paginator_constructor(self):
        # Belt-and-braces: assert the stub paginator is never even
        # instantiated for a rejected field name.
        request = _make_request(group_by="not_a_field")

        class _ExplodingPaginator:
            def __init__(self, **kwargs):
                raise AssertionError("paginator_cls must not be constructed for an invalid group_by field")

        with pytest.raises(ParseError):
            BasePaginator().paginate(
                request=request,
                queryset=None,
                paginator_cls=_ExplodingPaginator,
                group_by_field_name="not_a_field",
                group_by_fields=[],
                count_filter=None,
            )

    def test_valid_group_by_and_sub_group_by_pass_through(self):
        request = _make_request(group_by="priority", sub_group_by="state_id")
        response = BasePaginator().paginate(
            request=request,
            queryset=None,
            paginator_cls=_StubGroupedPaginator,
            group_by_field_name="priority",
            group_by_fields=[],
            sub_group_by_field_name="state_id",
            sub_group_by_fields=[],
            count_filter=None,
        )
        assert response.data["grouped_by"] == "priority"
        assert response.data["sub_grouped_by"] == "state_id"

    def test_no_group_by_is_unaffected(self):
        # Plain (non-grouped) pagination must not be touched by this fix.
        request = _make_request()
        response = BasePaginator().paginate(
            request=request,
            queryset=None,
            paginator_cls=_StubGroupedPaginator,
        )
        assert response.data["grouped_by"] is None


class _ExplodingPaginator:
    """Fails if constructed: the cursor check runs before any paginator is built."""

    def __init__(self, **kwargs):
        raise AssertionError("paginator_cls must not be constructed for an invalid cursor")


@pytest.mark.unit
class TestCursorBounds:
    """paginate() accepts a cursor value in [0, max_per_page] and a non-negative offset."""

    @pytest.mark.parametrize("cursor", ["-1:0:0", "1001:0:0", "20:-1:0"])
    def test_out_of_bounds_cursor_rejected_before_paginator(self, cursor):
        request = _make_request(cursor=cursor)
        with pytest.raises(ParseError):
            BasePaginator().paginate(
                request=request,
                queryset=None,
                paginator_cls=_ExplodingPaginator,
                default_per_page=20,
                max_per_page=1000,
            )

    def test_valid_cursor_passes_the_guard(self):
        request = _make_request(cursor="20:0:0")
        response = BasePaginator().paginate(
            request=request,
            queryset=None,
            paginator_cls=_StubGroupedPaginator,
            default_per_page=20,
            max_per_page=1000,
        )
        assert response.data["results"] == []

    def test_cursor_value_at_max_is_allowed(self):
        request = _make_request(cursor="1000:0:0")
        response = BasePaginator().paginate(
            request=request,
            queryset=None,
            paginator_cls=_StubGroupedPaginator,
            default_per_page=20,
            max_per_page=1000,
        )
        assert response.data["results"] == []


@pytest.mark.unit
class TestGetPerPageNonPositiveRejected:
    """per_page must be a positive integer."""

    @pytest.mark.parametrize("per_page", [-1, -50, -1000, 0])
    def test_non_positive_per_page_rejected_by_get_per_page(self, per_page):
        request = _make_request(per_page=str(per_page))
        with pytest.raises(ParseError):
            BasePaginator().get_per_page(request, default_per_page=20, max_per_page=1000)

    @pytest.mark.parametrize("per_page", ["-1", "0"])
    def test_non_positive_per_page_rejected_before_paginator_runs(self, per_page):
        request = _make_request(per_page=per_page)
        with pytest.raises(ParseError):
            BasePaginator().paginate(
                request=request,
                queryset=None,
                paginator_cls=_ExplodingPaginator,
                default_per_page=20,
                max_per_page=1000,
            )


@pytest.mark.unit
@pytest.mark.django_db
class TestGroupedPageSize:
    """Grouped paginators size each group's page by per_page, whatever the cursor value."""

    @pytest.fixture
    def issues(self, workspace):
        project = Project.objects.create(name="Paginate", identifier="PAGE", workspace=workspace)
        state = State.objects.create(name="Todo", project=project, workspace=workspace)
        for i in range(3):
            for priority in ("high", "low"):
                Issue.objects.create(
                    name=f"{priority}-{i}", priority=priority, state=state, project=project, workspace=workspace
                )
        return Issue.issue_objects.filter(project=project)

    @pytest.mark.parametrize(
        "paginator_cls,extra",
        [
            (GroupedOffsetPaginator, {}),
            (SubGroupedOffsetPaginator, {"sub_group_by_field_name": "state_id", "sub_group_by_fields": []}),
        ],
    )
    def test_cursor_value_does_not_change_page_size(self, issues, paginator_cls, extra):
        paginator = paginator_cls(
            queryset=issues,
            order_by="-created_at",
            group_by_field_name="priority",
            group_by_fields=["high", "low"],
            count_filter=None,
            **extra,
        )
        seen = []
        for page in range(3):
            result = paginator.get_result(limit=1, cursor=Cursor(1000, page, False))
            rows = list(result.results.values("id", "priority"))
            assert sorted(r["priority"] for r in rows) == ["high", "low"]
            assert str(result.next) == f"1:{page + 1}:0"
            seen += [r["id"] for r in rows]
        assert len(set(seen)) == 6
        assert not result.next.has_results

    # TEAMOS: begin (the grouped paginators count each work item once, and read the groups' totals once)
    @pytest.mark.parametrize(
        "paginator_cls,extra",
        [
            (GroupedOffsetPaginator, {}),
            (SubGroupedOffsetPaginator, {"sub_group_by_field_name": "state_id", "sub_group_by_fields": []}),
        ],
    )
    def test_total_and_group_totals(self, issues, paginator_cls, extra):
        first = issues.order_by("created_at").first()
        labels = [Label.objects.create(name=n, project=first.project, workspace=first.workspace) for n in ("a", "b")]
        for label in labels:
            IssueLabel.objects.create(issue=first, label=label, project=first.project, workspace=first.workspace)
        groups = [str(label.id) for label in labels] + ["None"]
        paginator = paginator_cls(
            queryset=issues,
            order_by="-created_at",
            group_by_field_name="labels__id",
            group_by_fields=groups,
            count_filter=None,
            total_count_queryset=issues,
            **extra,
        )
        with CaptureQueriesContext(connection) as queries:
            result = paginator.get_result(limit=2, cursor=Cursor(2, 0, False))
            rows = list(result.results.values("id", "labels__id", "state_id"))
            found = paginator.process_results(rows)
        assert result.hits == 6  # the one with two labels counts once
        assert result.max_hits == 3  # five without a label, two a page
        assert {group: found[group]["total_results"] for group in groups} == dict(zip(groups, (1, 1, 5)))
        totals = [q["sql"] for q in queries if "COUNT(DISTINCT" in q["sql"]]
        assert len(totals) == (1 if paginator_cls is GroupedOffsetPaginator else 2)

    def test_a_work_item_is_on_the_page_of_some_of_its_groups(self, issues):
        """Two labels, a page of one: the older work item has both, and is on the first page of only the second."""
        first = issues.first()
        a, b = [Label.objects.create(name=n, project=first.project, workspace=first.workspace) for n in ("a", "b")]
        older, newer = issues.order_by("created_at")[:2]
        for issue, label in ((older, a), (older, b), (newer, a)):
            IssueLabel.objects.create(issue=issue, label=label, project=first.project, workspace=first.workspace)

        def page(number):
            paginator = GroupedOffsetPaginator(
                queryset=issues,
                order_by="-created_at",
                group_by_field_name="labels__id",
                group_by_fields=[str(a.id), str(b.id), "None"],
                count_filter=None,
                total_count_queryset=issues,
            )
            result = paginator.get_result(limit=1, cursor=Cursor(1, number, False))
            found = paginator.process_results(result.results.values("id", "labels__id"))
            ids = {group: [row["id"] for row in found[group]["results"]] for group in found if group != "None"}
            return ids, len(result), result.next.has_results

        assert page(0) == ({str(a.id): [newer.id], str(b.id): [older.id]}, 3, True)
        assert page(1)[0] == {str(a.id): [older.id]}

    @pytest.mark.parametrize(
        "paginator_cls,extra",
        [
            (GroupedOffsetPaginator, {}),
            (SubGroupedOffsetPaginator, {"sub_group_by_field_name": "state_id", "sub_group_by_fields": []}),
        ],
    )
    def test_a_filter_by_two_labels_does_not_repeat_a_work_item(self, issues, paginator_cls, extra):
        first = issues.first()
        labels = [Label.objects.create(name=n, project=first.project, workspace=first.workspace) for n in ("a", "b")]
        for label in labels:
            IssueLabel.objects.create(issue=first, label=label, project=first.project, workspace=first.workspace)
        paginator = paginator_cls(
            queryset=issues.filter(label_issue__label__in=labels),
            order_by="-created_at",
            group_by_field_name="priority",
            group_by_fields=["high", "low"],
            count_filter=None,
            **extra,
        )
        result = paginator.get_result(limit=5, cursor=Cursor(5, 0, False))
        found = paginator.process_results(result.results.values("id", "priority", "state_id"))[first.priority]
        rows = found["results"]
        if extra:
            rows = rows[str(first.state_id)]["results"]
        assert [row["id"] for row in rows] == [first.id] and len(result) == 1


@pytest.mark.unit
@pytest.mark.django_db
class TestPageOfAList:
    """A list of work items finds which are on the page first, and works out the rest for those alone."""

    @pytest.fixture
    def issues(self, workspace):
        project = Project.objects.create(name="List", identifier="LIST", workspace=workspace)
        state = State.objects.create(name="Todo", project=project, workspace=workspace)
        for i in range(5):
            Issue.objects.create(name=f"Item {i}", state=state, project=project, workspace=workspace)
        return Issue.issue_objects.filter(project=project).distinct()

    @staticmethod
    def page(issues, number, total=None):
        """What a page answers, with the queries it made: each work item with how many labels it has."""
        counted = IssueLabel.objects.filter(issue=OuterRef("pk")).order_by()
        counted = counted.annotate(n=Func("id", function="COUNT")).values("n")
        with CaptureQueriesContext(connection) as queries:
            answer = BasePaginator().paginate(
                request=_make_request(per_page="2", cursor=f"2:{number}:0"),
                queryset=issues.annotate(label_count=Subquery(counted)),
                order_by="name",
                on_results=lambda rows: [(row.name, row.label_count) for row in rows],
                total_count_queryset=issues if total is None else total,
            )
        return answer.data, [query["sql"] for query in queries]

    def test_pages(self, issues):
        pages = [self.page(issues, number)[0] for number in range(4)]
        assert [[name for name, _ in page["results"]] for page in pages] == [
            ["Item 0", "Item 1"],
            ["Item 2", "Item 3"],
            ["Item 4"],
            [],
        ]
        assert [page["count"] for page in pages] == [2, 2, 1, 0]
        assert [page["next_page_results"] for page in pages] == [True, True, False, False]
        assert {(page["total_count"], page["total_pages"]) for page in pages} == {(5, 3)}

    def test_only_the_page_is_annotated(self, issues):
        _, queries = self.page(issues, 0)
        assert len(queries) == 3  # the ids of the page, how many there are, and the page
        annotated = [sql for sql in queries if "issue_labels" in sql]
        assert len(annotated) == 1 and '"issues"."id" IN (' in annotated[0]

    def test_none(self, issues):
        page, _ = self.page(issues.filter(name="Nothing"), 0)
        assert page["results"] == [] and page["total_count"] == 0 and not page["next_page_results"]


# TEAMOS: end
