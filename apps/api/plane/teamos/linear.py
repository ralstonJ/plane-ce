# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Reading Linear: everything one Linear team holds, as one JSON document, and Linear's Markdown as Plane's HTML.

read_team() asks Linear's GraphQL API with a personal API key and returns the document linear_import.py writes into
a workspace: the team, and a list for each of states, labels, users, cycles, projects, milestones, issues, comments,
attachments (links to other systems), relations, documents and updates, each as Linear gives it, and moves: each
time an issue was put in a cycle, moved to another or taken out, from the issue's history. Archived rows are
read too; rows in Linear's trash are not.

Nothing here writes to Linear, or to a workspace.
"""

import re
from urllib.parse import urlsplit

from bs4 import BeautifulSoup, NavigableString
from django.conf import settings
from django.utils import timezone
from markdown_it import MarkdownIt

from .intake_sources import FETCH_TIMEOUT, SourceError, fetch_json, read_capped
from .plane import pinned_fetch, validate_html_content

API = "https://api.linear.app/graphql"
UPLOADS = "uploads.linear.app"  # the one host, beside the API, that is given the key
MAX_PAGES = 1000  # a guard against a cursor that never ends

ID = "{ id }"
TEAMS = """query($after: String) { teams(first: 50, after: $after) {
  nodes { id key name } pageInfo { hasNextPage endCursor } } }"""
MOVE = "nodes { id createdAt actorId fromCycleId toCycleId } pageInfo { hasNextPage endCursor }"
ISSUE_HISTORY = (
    f"query($id: String!, $after: String) {{ issue(id: $id) {{ history(first: 50, after: $after) {{ {MOVE} }} }} }}"
)
TEAM = """query($id: String!) { team(id: $id) {
  id key name description timezone visibility defaultIssueState { id } organization { urlKey } } }"""

# What is read: {name: (Linear's query field, its filter's type, the filter, rows a page, the fields of a row)}.
# The filter's $team is the team's id. Pages are small where a row holds lists: Linear refuses a costly query.
OF_TEAM = "{ team: { id: { eq: $team } } }"
OF_ISSUE = "{ issue: { team: { id: { eq: $team } } } }"
OF_PROJECT = "{ project: { accessibleTeams: { some: { id: { eq: $team } } } } }"
READS = {
    "states": ("workflowStates", OF_TEAM, 50, "id name description color type position"),
    "labels": ("issueLabels", None, 100, f"id name description color isGroup parent {ID}"),
    "users": ("users", None, 100, "id name displayName email"),
    "cycles": ("cycles", OF_TEAM, 50, "id number name description startsAt endsAt"),
    "projects": (
        "projects",
        "{ accessibleTeams: { some: { id: { eq: $team } } } }",
        10,
        f"id name description content startDate targetDate createdAt updatedAt trashed url status {{ type }} lead {ID} "
        f"members(first: 100) {{ nodes {ID} }} externalLinks(first: 50) {{ nodes {{ id label url }} }}",
    ),
    "milestones": ("projectMilestones", OF_PROJECT, 50, f"id name description targetDate sortOrder project {ID}"),
    "issues": (
        "issues",
        OF_TEAM,
        50,
        "id number identifier title description priority estimate dueDate createdAt updatedAt completedAt archivedAt "
        f"addedToCycleAt trashed url labelIds state {ID} assignee {ID} creator {ID} parent {ID} cycle {ID} "
        f"project {ID} projectMilestone {ID}",
    ),
    "comments": (
        "comments",
        OF_ISSUE,
        50,
        f"id body createdAt updatedAt editedAt issue {ID} parent {ID} user {ID} externalUser {{ name }} "
        "botActor { name }",
    ),
    "attachments": ("attachments", None, 100, f"id title subtitle url issue {ID}"),
    "relations": ("issueRelations", None, 100, f"id type issue {ID} relatedIssue {ID}"),
    "documents": (
        "documents",
        "{ or: [{ team: { id: { eq: $team } } }, "
        "{ project: { accessibleTeams: { some: { id: { eq: $team } } } } }, "
        "{ issue: { team: { id: { eq: $team } } } }] }",
        20,
        f"id title content createdAt updatedAt trashed creator {ID} project {{ id name }} issue {{ id identifier }}",
    ),
    # The first of each issue's history: read_team() reads the rest of a long one, and keeps the cycle's changes.
    "moves": (
        "issues",
        OF_TEAM,
        20,
        f"id trashed history(first: 50) {{ {MOVE} }}",
    ),
    "updates": ("projectUpdates", OF_PROJECT, 50, f"id body health createdAt updatedAt user {ID} project {ID}"),
}


class LinearError(Exception):
    """Why Linear could not be read, in words for the person who runs the import."""


# ---- the API ----------------------------------------------------------------------------------------
def query_for(name):
    """(the GraphQL query that reads one page of READS[name], whether it takes $team)."""
    field, where, page, fields = READS[name]
    variables = "$after: String" + (", $team: ID!" if where else "")
    chosen = f", filter: {where}" if where else ""
    return (
        f"query({variables}) {{ {field}(first: {page}, after: $after, includeArchived: true{chosen}) "
        f"{{ nodes {{ {fields} }} pageInfo {{ hasNextPage endCursor }} }} }}",
        bool(where),
    )


class Linear:
    """Linear's API, asked with a personal API key. The key goes to Linear only, and into no message."""

    def __init__(self, key):
        self.headers = {"Authorization": key}

    def ask(self, query, variables):
        try:
            answer = fetch_json("POST", API, self.headers, {"query": query, "variables": variables})
        except SourceError as problem:
            if "(401)" in str(problem) or "(403)" in str(problem):
                raise LinearError(
                    "Linear refused the API key: check that it was copied whole, and that it was not revoked."
                ) from None
            raise LinearError(f"Linear could not be read: {problem}") from None
        if answer.get("errors"):
            said = "; ".join(str(e.get("message")) for e in answer["errors"])
            raise LinearError(f"Linear refused the request: {said}")
        return answer["data"]

    def pages(self, field, query, variables, after=None, inside=None):
        """Every row of a list, page after page: from the start, or after a cursor. inside: the field the list
        is in, when it is one row's own list."""
        rows = []
        for _ in range(MAX_PAGES):
            answer = self.ask(query, {**variables, "after": after})
            page = (answer[inside] if inside else answer)[field]
            rows += page["nodes"]
            if not page["pageInfo"]["hasNextPage"]:
                return rows
            after = page["pageInfo"]["endCursor"]
        raise LinearError(f"Linear's list of {field} did not end after {MAX_PAGES} pages.")

    def file(self, url):
        """(the content, its type) of a file uploaded to Linear. Raises LinearError with the reason."""
        headers = self.headers
        for _ in range(3):  # the file, or where Linear says it is, which is not given the key
            if headers and not is_upload(url):
                headers = {}
            try:
                response = pinned_fetch(
                    "GET",
                    url,
                    allowed_ips=getattr(settings, "WEBHOOK_ALLOWED_IPS", None),
                    allowed_hosts=getattr(settings, "WEBHOOK_ALLOWED_HOSTS", None),
                    headers=headers,
                    timeout=FETCH_TIMEOUT,
                    stream=True,
                )
            except Exception as problem:  # requests' network errors, or an address inside the network
                raise LinearError(type(problem).__name__) from None
            try:
                if response.status_code in (301, 302, 303, 307, 308) and response.headers.get("Location"):
                    url = response.headers["Location"]
                    continue
                if response.status_code != 200:
                    raise LinearError(f"Linear answered {response.status_code}")
                kind = (response.headers.get("Content-Type") or "").split(";")[0].strip()
                return read_capped(response, UPLOADS), kind or "application/octet-stream"
            except SourceError as problem:
                raise LinearError(str(problem)) from None
            finally:
                response.close()
        raise LinearError("Linear redirected too many times")


def find_team(linear, key=None):
    """The id of the team with the key, or of the only team there is."""
    teams = linear.pages("teams", TEAMS, {})
    if key:
        found = [team for team in teams if team["key"].lower() == key.lower()]
    else:
        found = teams
    if len(found) == 1:
        return found[0]["id"]
    known = ", ".join(f"{team['key']} ({team['name']})" for team in teams) or "none"
    if key:
        raise LinearError(f'The API key reads no Linear team "{key}". The teams it reads: {known}.')
    raise LinearError(f"Say which Linear team to import with --team. The teams the API key reads: {known}.")


def read_team(linear, key=None, said=lambda line: None):
    """The document of the team (the module's docstring). said is told what was read, a line at a time."""
    read_at = timezone.now().isoformat()
    team_id = find_team(linear, key)
    team = linear.ask(TEAM, {"id": team_id})["team"]
    document = {"read_at": read_at, "team": team}
    for name, (field, *_) in READS.items():
        query, of_team = query_for(name)
        rows = linear.pages(field, query, {"team": team_id} if of_team else {})
        document[name] = [row for row in rows if not row.get("trashed")]
    document["moves"] = moves_of(linear, document["moves"])
    # Linear lists attachments and relations for the whole workspace: only the team's are kept.
    ours = {issue["id"] for issue in document["issues"]}
    document["attachments"] = [row for row in document["attachments"] if row["issue"]["id"] in ours]
    document["relations"] = [row for row in document["relations"] if row["issue"]["id"] in ours]
    said(f"Read from Linear, team {team['name']}: " + ", ".join(f"{len(document[name])} {name}" for name in READS))
    return document


def moves_of(linear, issues):
    """The changes of cycle in the issues' histories, the oldest first: {id, issue, createdAt, actorId, fromCycleId,
    toCycleId}. A history longer than its first page is read to its end."""
    moves = []
    for issue in issues:
        history = issue.get("history") or {"nodes": [], "pageInfo": {"hasNextPage": False}}
        entries = list(history["nodes"])
        if history["pageInfo"]["hasNextPage"]:
            entries += linear.pages(
                "history", ISSUE_HISTORY, {"id": issue["id"]}, after=history["pageInfo"]["endCursor"], inside="issue"
            )
        moves += [
            {**entry, "issue": issue["id"]}
            for entry in entries
            if (entry.get("fromCycleId") or entry.get("toCycleId"))
            and entry.get("fromCycleId") != entry.get("toCycleId")
        ]
    return sorted(moves, key=lambda move: move["createdAt"])


# ---- Markdown ---------------------------------------------------------------------------------------
MARKDOWN = MarkdownIt("commonmark", {"html": False, "breaks": True}).enable(["table", "strikethrough"])
SECTION = re.compile(r"^\+\+\+[ \t]+(.+?)[ \t]*$", re.MULTILINE)  # Linear's collapsible section, and its end
SECTION_END = re.compile(r"^\+\+\+[ \t]*$", re.MULTILINE)
TASK = re.compile(r"^\s*\[([ xX])\]\s+")


def is_upload(url):
    parts = urlsplit(url or "")
    return parts.scheme == "https" and parts.hostname == UPLOADS


def to_html(text, keep=lambda url, name, image: None):
    """Linear's Markdown as the HTML Plane's editor reads, sanitized as Plane does. keep(url, name, image) is asked
    for each file uploaded to Linear: it returns the file's new address (for an image, its asset id), or None to
    leave a link to Linear."""
    if not (text or "").strip():
        return "<p></p>"
    text = SECTION_END.sub("", SECTION.sub(r"**\1**", text))
    soup = BeautifulSoup(MARKDOWN.render(text), "html.parser")
    links = soup.find_all("a")  # before an image that cannot be had becomes one more
    for image in soup.find_all("img"):
        src, name = image.get("src", ""), image.get("alt") or "image"
        if not is_upload(src):
            continue
        asset = keep(src, name, True)
        if asset:
            new = soup.new_tag("image-component", attrs={"src": str(asset), "id": str(asset), "status": "uploaded"})
            holder = image.parent
            # The editor's image is a block: one alone in its paragraph takes the paragraph's place.
            if holder.name == "p" and all(c is image or not str(c).strip() for c in holder.contents):
                holder.replace_with(new)
            else:
                image.replace_with(new)
        else:
            link = soup.new_tag("a", href=src)
            link.string = name
            image.replace_with(link)
    for link in links:
        if is_upload(link.get("href")):
            link["href"] = keep(link["href"], link.get_text() or "file", False) or link["href"]
    for items in soup.find_all("ul"):
        rows = items.find_all("li", recursive=False)
        marks = [(row, first_text(row)) for row in rows]
        if not any(first is not None and TASK.match(first) for _, first in marks):
            continue
        items["data-type"] = "taskList"
        for row, first in marks:
            found = TASK.match(first) if first is not None else None
            row["data-type"] = "taskItem"
            row["data-checked"] = "true" if found and found.group(1) != " " else "false"
            if found:
                first.replace_with(NavigableString(first[found.end() :]))
    valid, problem, clean = validate_html_content(str(soup))
    if not valid:
        raise LinearError(f"A text from Linear was refused: {problem}")
    return clean or "<p></p>"


def first_text(row):
    """The text a list item starts with, or None when it starts with something else."""
    for child in row.children:
        if isinstance(child, NavigableString):
            if child.strip():
                return child
        elif child.name == "p":
            first = next(iter(child.children), None)
            return first if isinstance(first, NavigableString) else None
        else:
            return None
    return None
