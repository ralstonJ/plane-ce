/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { useState } from "react";
import type { MetaFunction } from "react-router";
import { Button } from "@makeplane/propel/components/button";
import { InputField } from "@makeplane/propel/components/input-field";
import { Switch } from "@makeplane/propel/components/switch";
import { PageWrapper } from "@/components/common/page-wrapper";
import { changeTwoFactor, useInstanceTwoFactor } from "@/teamos/two-factor";

/** /god-mode/two-factor/: whether everyone must have two-factor sign-in, who has it, and resets (ADR 0028). */
export default function TeamosTwoFactorPage() {
  const { data, error, mutate } = useInstanceTwoFactor();
  const [search, setSearch] = useState("");
  // The person whose reset waits for a second click.
  const [resetting, setResetting] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const change = async (asked: Parameters<typeof changeTwoFactor>[0]) => {
    setBusy(true);
    setProblem(null);
    try {
      await mutate(await changeTwoFactor(asked), { revalidate: false });
      setResetting(null);
    } catch (refused) {
      setProblem(refused instanceof Error ? refused.message : String(refused));
    } finally {
      setBusy(false);
    }
  };

  const wanted = search.trim().toLowerCase();
  const people = data?.people.filter((p) => `${p.name} ${p.email}`.toLowerCase().includes(wanted)) ?? [];

  return (
    <PageWrapper
      header={{
        title: "Two-factor sign-in",
        description:
          "A code from an app on the person's phone, after their password or emailed code. Anyone can turn it on for themselves in the web app, in Profile › Security.",
      }}
    >
      <div className="flex flex-col gap-6">
        {(problem || error) && (
          <p role="alert" className="text-body-sm-regular text-danger-primary">
            {problem ?? error?.message}
          </p>
        )}
        {!data && !error && <p className="text-body-sm-regular text-tertiary">Loading…</p>}
        {data && (
          <>
            <div className="flex items-center justify-between gap-6 rounded-lg border border-subtle p-4">
              <div className="flex flex-col gap-1">
                <span className="text-body-sm-medium text-primary">Require it for everyone</span>
                <span className="text-body-sm-regular text-secondary">
                  Whoever has no authenticator app yet sets one up at their next sign-in, God mode included. People
                  already signed in stay signed in.
                </span>
              </div>
              <Switch
                aria-label="Require two-factor sign-in for everyone"
                size="sm"
                checked={data.required}
                disabled={busy}
                onCheckedChange={(required) => void change({ required })}
              />
            </div>
            <InputField
              size="lg"
              orientation="vertical"
              name="search"
              label={`People (${data.people.filter((p) => p.on).length} of ${data.people.length} have it on)`}
              placeholder="Search by name or email"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
            />
            <ul className="flex flex-col divide-y divide-subtle">
              {people.map((person) => (
                <li key={person.id} className="flex min-h-14 flex-wrap items-center justify-between gap-3 py-2">
                  <div className="flex min-w-0 flex-col">
                    <span className="truncate text-body-sm-medium text-primary">{person.name}</span>
                    <span className="truncate text-body-sm-regular text-secondary">
                      {person.email}
                      {person.is_instance_admin && " · Instance admin"}
                    </span>
                  </div>
                  <div className="flex items-center gap-3">
                    {resetting === person.id ? (
                      <>
                        <span className="text-body-sm-regular text-secondary">
                          Remove their app and recovery codes? Check that it is really them who asked.
                        </span>
                        <Button
                          variant="primary"
                          size="sm"
                          stretch="auto"
                          label="Reset"
                          disabled={busy}
                          onClick={() => void change({ reset: person.id })}
                        />
                        <Button
                          variant="secondary"
                          size="sm"
                          stretch="auto"
                          label="Cancel"
                          onClick={() => setResetting(null)}
                        />
                      </>
                    ) : (
                      <>
                        <span className="text-body-sm-regular text-secondary">{person.on ? "On" : "Off"}</span>
                        {person.can_reset && (
                          <Button
                            variant="secondary"
                            size="sm"
                            stretch="auto"
                            label="Reset"
                            aria-label={`Reset two-factor sign-in of ${person.name}`}
                            onClick={() => setResetting(person.id)}
                          />
                        )}
                      </>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          </>
        )}
      </div>
    </PageWrapper>
  );
}

export const meta: MetaFunction = () => [{ title: "Two-factor sign-in - God Mode" }];
