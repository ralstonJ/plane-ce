/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { useState } from "react";
import type { FormEvent } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import useSWR from "swr";
import { Button } from "@makeplane/propel/components/button";
import { InputField } from "@makeplane/propel/components/input-field";
import { renderFormattedDate } from "@plane/utils";
import { useUser } from "@/hooks/store/user";
import DefaultLayout from "@/layouts/default-layout";
import { toTeamosError } from "@/teamos/services/api.service";
import type { TeamosApiError } from "@/teamos/services/api.service";
import { TeamosInviteLinkService } from "@/teamos/services/invitations.service";
import type { TTeamosInviteLink } from "@/teamos/types";

const service = new TeamosInviteLinkService();

/**
 * /invite/<token>: the link in an invitation email (ADR 0022). The token is the proof that whoever opened it reads
 * the invited mailbox, so someone new sets up their account here, without a code, and joins the workspace in the
 * same step. Someone with an account signs in, and comes back here to join; someone signed in as another address is
 * asked to sign out first.
 */
export default function TeamosInvitePage() {
  const { token } = useParams();
  const link = token?.toString() ?? "";
  const { data, error, mutate } = useSWR<TTeamosInviteLink, TeamosApiError>(
    link ? `TEAMOS_INVITE_${link}` : null,
    () => service.details(link),
    { revalidateOnFocus: false, shouldRetryOnError: false }
  );

  return (
    <DefaultLayout>
      <main className="flex h-full w-full items-center justify-center overflow-y-auto px-6 py-10">
        <div className="flex w-full max-w-md flex-col gap-6 rounded-lg border border-subtle bg-surface-1 p-8 shadow-raised-100">
          {!data && !error && <p className="text-body-sm-regular text-tertiary">Reading your invitation…</p>}
          {error && <LinkRefused message={error.message} />}
          {data && <Invitation token={link} invitation={data} onChanged={() => void mutate()} />}
        </div>
      </main>
    </DefaultLayout>
  );
}

function LinkRefused({ message }: { message: string }) {
  return (
    <>
      <h1 className="text-h4-medium text-primary">This invitation link does not open</h1>
      <p role="alert" className="text-body-sm-regular text-secondary">
        {message}
      </p>
      <Button
        variant="secondary"
        size="lg"
        stretch="full"
        label="Go to sign in"
        nativeButton={false}
        render={<Link href="/" />}
      />
    </>
  );
}

function Invitation({
  token,
  invitation,
  onChanged,
}: {
  token: string;
  invitation: TTeamosInviteLink;
  onChanged: () => void;
}) {
  const by = invitation.invited_by ? `${invitation.invited_by} invited you` : "You are invited";
  const until = renderFormattedDate(invitation.expires_at) ?? invitation.expires_at;
  return (
    <>
      <header className="flex flex-col gap-2">
        <h1 className="text-h4-medium text-primary">Join {invitation.workspace.name}</h1>
        <p className="text-body-sm-regular text-secondary">
          {by} to {invitation.workspace.name} as {invitation.access}
          {invitation.instance_admin ? ", and as a super user (an instance admin, with God mode)" : ""}
          {`. This link works until ${until}.`}
        </p>
      </header>
      {invitation.next === "set_up" && <SetUp token={token} invitation={invitation} />}
      {invitation.next === "sign_in" && <SignIn token={token} invitation={invitation} />}
      {invitation.next === "join" && <Join token={token} invitation={invitation} />}
      {invitation.next === "switch" && <Switch invitation={invitation} onSignedOut={onChanged} />}
    </>
  );
}

/** Someone new: the invited address, fixed; their name; a password when God mode's Passwords are on. */
function SetUp({ token, invitation }: { token: string; invitation: TTeamosInviteLink }) {
  const [form, setForm] = useState({ first_name: "", last_name: "", password: "", again: "" });
  const [problem, setProblem] = useState<{ message: string; fields?: Record<string, string> } | null>(null);
  const [saving, setSaving] = useState(false);
  // Joined, the page goes on to the workspace: the button stays busy until it has gone.
  const [joined, setJoined] = useState(false);
  const set = (change: Partial<typeof form>) => setForm((now) => ({ ...now, ...change }));

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (invitation.passwords && form.password !== form.again) {
      setProblem({
        message: "The two passwords are not the same.",
        fields: { again: "Type the same password again." },
      });
      return;
    }
    setSaving(true);
    setProblem(null);
    try {
      const answer = await service.setUp(token, {
        // The name the admin typed when inviting is the account's: it is sent only for an invitation without one.
        ...(invitation.name ? {} : { first_name: form.first_name, last_name: form.last_name }),
        ...(invitation.passwords ? { password: form.password } : {}),
      });
      setJoined(true);
      window.location.assign(answer.redirect);
    } catch (refused) {
      const failure = toTeamosError(refused);
      setProblem({ message: failure.message, fields: failure.fields });
    } finally {
      setSaving(false);
    }
  };

  return (
    <form className="flex flex-col gap-4" onSubmit={(event) => void submit(event)} noValidate>
      <p className="text-body-sm-regular text-secondary">
        Set up your account to join. The link in your email shows that the address is yours, so no code is sent.
      </p>
      <InputField
        size="lg"
        orientation="vertical"
        name="email"
        type="email"
        label="Email"
        description="The address you were invited with."
        value={invitation.email}
        disabled
        onChange={() => undefined}
      />
      {invitation.name ? (
        <div className="flex flex-col gap-1">
          <span className="text-body-sm-medium text-primary">Name</span>
          <span className="text-body-sm-regular text-secondary">
            {`${invitation.name.first_name} ${invitation.name.last_name}`.trim()}, as the admin who invited you typed
            it. You can change it later in your profile settings.
          </span>
        </div>
      ) : (
        <div className="grid grid-cols-2 gap-3">
          <InputField
            size="lg"
            orientation="vertical"
            name="first_name"
            label="First name"
            required
            autoComplete="given-name"
            value={form.first_name}
            onChange={(event) => set({ first_name: event.target.value })}
          />
          <InputField
            size="lg"
            orientation="vertical"
            name="last_name"
            label="Last name"
            autoComplete="family-name"
            value={form.last_name}
            onChange={(event) => set({ last_name: event.target.value })}
          />
        </div>
      )}
      {invitation.passwords ? (
        <>
          <InputField
            size="lg"
            orientation="vertical"
            name="password"
            type="password"
            label="Password"
            description="At least 8 characters, with upper and lower case letters, a number and a symbol."
            required
            autoComplete="new-password"
            value={form.password}
            onChange={(event) => set({ password: event.target.value })}
          />
          <InputField
            size="lg"
            orientation="vertical"
            name="again"
            type="password"
            label="Password again"
            required
            autoComplete="new-password"
            value={form.again}
            onChange={(event) => set({ again: event.target.value })}
          />
        </>
      ) : (
        <p className="text-body-sm-regular text-secondary">
          You will sign in with a code emailed to this address each time: this workspace uses no passwords.
        </p>
      )}
      {problem && (
        <p role="alert" className="text-body-sm-regular text-danger-primary">
          {Object.values(problem.fields ?? {}).join(" ") || problem.message}
        </p>
      )}
      <Button
        type="submit"
        variant="primary"
        size="lg"
        stretch="full"
        label={saving || joined ? "Setting up…" : `Set up account and join ${invitation.workspace.name}`}
        disabled={saving || joined}
      />
    </form>
  );
}

/** The address has an account: sign in as ever, then back here to join. */
function SignIn({ token, invitation }: { token: string; invitation: TTeamosInviteLink }) {
  const back = encodeURIComponent(`/invite/${token}`);
  return (
    <>
      <p className="text-body-sm-regular text-secondary">
        {invitation.email} already has an account. Sign in with it, and you come back here to join.
      </p>
      <Button
        variant="primary"
        size="lg"
        stretch="full"
        label="Sign in to join"
        nativeButton={false}
        render={<Link href={`/?next_path=${back}`} />}
      />
    </>
  );
}

/** The invited person, signed in: one click. */
function Join({ token, invitation }: { token: string; invitation: TTeamosInviteLink }) {
  const [problem, setProblem] = useState<string | null>(null);
  const [joining, setJoining] = useState(false);
  const join = async () => {
    setJoining(true);
    setProblem(null);
    try {
      const joined = await service.join(token);
      window.location.assign(joined.redirect);
    } catch (refused) {
      setProblem(toTeamosError(refused).message);
      setJoining(false);
    }
  };
  return (
    <>
      <p className="text-body-sm-regular text-secondary">You are signed in as {invitation.email}.</p>
      {problem && (
        <p role="alert" className="text-body-sm-regular text-danger-primary">
          {problem}
        </p>
      )}
      <Button
        variant="primary"
        size="lg"
        stretch="full"
        label={joining ? "Joining…" : `Join ${invitation.workspace.name}`}
        disabled={joining}
        onClick={() => void join()}
      />
    </>
  );
}

/** Signed in as someone else: the invitation is for one address only. */
function Switch({ invitation, onSignedOut }: { invitation: TTeamosInviteLink; onSignedOut: () => void }) {
  const { signOut } = useUser();
  const [problem, setProblem] = useState<string | null>(null);
  const leave = async () => {
    try {
      await signOut();
      onSignedOut();
    } catch (failure) {
      setProblem(failure instanceof Error ? failure.message : "You could not be signed out. Try again.");
    }
  };
  return (
    <>
      <p className="text-body-sm-regular text-secondary">
        This invitation is for {invitation.email}, and you are signed in as {invitation.signed_in_as}. Sign out, then
        sign in or set up the account as {invitation.email}.
      </p>
      {problem && (
        <p role="alert" className="text-body-sm-regular text-danger-primary">
          {problem}
        </p>
      )}
      <Button variant="primary" size="lg" stretch="full" label="Sign out" onClick={() => void leave()} />
    </>
  );
}
