# 0033. An individual goal belongs to one role, and is archived rather than removed

- Status: Accepted
- Date: 2026-12-26
- Amends: [0032](0032-goals-in-three-levels-marked-from-work-items.md) (an individual goal was a library entry that any role of its department could put on its form)

## Context

Under [0032](0032-goals-in-three-levels-marked-from-work-items.md) an individual goal sat under a department goal, and each role chose, from a dropdown, which of its department's goals and the common ones went on its form. One goal could be on several forms. In use this was hard to follow: changing how a goal is marked, or its target, changed it for every role that had it, the dropdown offered goals written for other roles, and taking a goal off a form left it in the library where nobody looked for it. Whoever sets a role's goals thinks of that role only.

## Options

- **Keep sharing, explain it better**: a note on each goal saying which roles have it. The surprise stays: one edit, several roles.
- **A goal belongs to one role**: added on that role's form, changed for that role only. Two roles that want the same goal each have their own.
- **Getting rid of a goal**: remove it for good, or archive it. A goal has marks from past quarters, and a goal taken off by mistake should come back.

## Decision

- **An individual goal is one role's** (`teamos_kpi.role`). It is added from the role's form, to the role chosen there, by whoever may change that form. It goes on that role's form only, and its role does not change. It is still under a department goal, which must be the role's department's or a common one.
- **A name is taken once in a role**, not once in the workspace: "Personal growth" may be a goal of every role, each its own.
- **A goal that is not wanted is archived** (`retired_at`, as before): it leaves the form and the goals at once, its marks stay, and the role's form lists its archived goals with "Restore". Nothing refuses an archive.
- **What was shared is copied.** The migration gives each goal the role whose form it was on; a goal on several forms stays with the first and is copied for each of the others, with the marks given for it, so no role loses a goal or a mark. A goal that was on no form has no role until someone gives it one.

## Consequences

- Changing a goal can no longer change another role's results.
- A goal wanted by five roles is entered five times and kept in step by hand. Should that become a burden, copying a role's goals to another role is the feature to add, not sharing.
- A measure counted for "everyone with this goal" is now everyone who holds that one role.
- After archiving, a form's weights no longer total 100 until they are changed; a person's total is weighted over the goals that are left, as it is for goals with no mark.
