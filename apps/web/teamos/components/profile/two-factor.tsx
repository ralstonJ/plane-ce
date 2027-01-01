/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { useState } from "react";
import type { FormEvent } from "react";
import useSWR from "swr";
import { Button } from "@makeplane/propel/components/button";
import { InputField } from "@makeplane/propel/components/input-field";
import { RecoveryCodes, ScanTheApp } from "@/teamos/components/second-step";
import type { TAuthenticatorApp } from "@/teamos/components/second-step";
import { toTeamosError } from "@/teamos/services/api.service";
import type { TeamosApiError } from "@/teamos/services/api.service";
import { TeamosTwoFactorService } from "@/teamos/services/two-factor.service";
import type { TMyTwoFactor } from "@/teamos/services/two-factor.service";

const service = new TeamosTwoFactorService();

type TAsking = "recovery_codes" | "turn_off";
const ASKING: Record<TAsking, string> = { recovery_codes: "Make new codes", turn_off: "Turn off" };

/** Profile › Security's "Two-factor sign-in" (ADR 0028): the person's own authenticator app. */
export function TeamosTwoFactor() {
  const { data, error, mutate } = useSWR<TMyTwoFactor, TeamosApiError>("TEAMOS_TWO_FACTOR", () => service.mine(), {
    revalidateOnFocus: false,
  });
  const [app, setApp] = useState<TAuthenticatorApp | null>(null);
  const [asking, setAsking] = useState<TAsking | null>(null);
  const [codes, setCodes] = useState<string[] | null>(null);
  const [typed, setTyped] = useState({ code: "", current: "" });
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const close = () => {
    setApp(null);
    setAsking(null);
    setTyped({ code: "", current: "" });
    setProblem(null);
  };

  const run = async (work: () => Promise<void>) => {
    setBusy(true);
    setProblem(null);
    try {
      await work();
    } catch (refused) {
      setProblem(toTeamosError(refused).message);
    } finally {
      setBusy(false);
    }
  };

  const change = (...asked: Parameters<typeof service.change>) =>
    run(async () => {
      const { recovery_codes: fresh, ...now } = await service.change(...asked);
      close();
      setCodes(fresh ?? null);
      await mutate(now, { revalidate: false });
    });

  const start = () =>
    run(async () => {
      close();
      const answer = await service.start();
      setApp(answer.app);
    });

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (app) void change("confirm", typed);
    else if (asking) void change(asking, { code: typed.code });
  };

  return (
    <section
      aria-labelledby="teamos-two-factor"
      className="mt-10 flex max-w-xl flex-col gap-4 border-t border-subtle pt-7"
    >
      <h3 id="teamos-two-factor" className="text-h6-medium text-primary">
        Two-factor sign-in
      </h3>
      {error && (
        <p role="alert" className="text-body-sm-regular text-danger-primary">
          {error.message}
        </p>
      )}
      {codes && <RecoveryCodes codes={codes} done="I saved them" onDone={() => setCodes(null)} />}
      {data && !codes && (
        <>
          <p className="text-body-sm-regular text-secondary">
            {data.on
              ? `On. After your password or emailed code, you type a code from your authenticator app. Recovery codes left: ${data.recovery_codes_left}. Browsers that are not asked: ${data.browsers}.`
              : "Off. Turn it on to be asked for a code from an app on your phone each time you sign in."}
            {data.required && " Your administrator requires it."}
          </p>
          {!app && !asking && (
            <div className="flex flex-wrap gap-2">
              <Button
                variant={data.on ? "secondary" : "primary"}
                size="lg"
                stretch="auto"
                label={data.on ? "Change authenticator app" : "Turn on"}
                disabled={busy}
                onClick={() => void start()}
              />
              {data.on && (
                <Button
                  variant="secondary"
                  size="lg"
                  stretch="auto"
                  label="New recovery codes"
                  disabled={busy}
                  onClick={() => setAsking("recovery_codes")}
                />
              )}
              {data.browsers > 0 && (
                <Button
                  variant="secondary"
                  size="lg"
                  stretch="auto"
                  label="Ask again in every browser"
                  disabled={busy}
                  onClick={() => void change("forget_browsers")}
                />
              )}
              {data.on && !data.required && (
                <Button
                  variant="secondary"
                  size="lg"
                  stretch="auto"
                  label="Turn off"
                  disabled={busy}
                  onClick={() => setAsking("turn_off")}
                />
              )}
            </div>
          )}
          {(app || asking) && (
            <form className="flex flex-col gap-4" onSubmit={submit} noValidate>
              {app && <ScanTheApp app={app} />}
              {app && data.on && (
                <InputField
                  size="lg"
                  orientation="vertical"
                  name="current"
                  label="Code from the app you have now, or a recovery code"
                  autoComplete="off"
                  value={typed.current}
                  onChange={(event) => setTyped((now) => ({ ...now, current: event.target.value }))}
                />
              )}
              <InputField
                size="lg"
                orientation="vertical"
                name="code"
                label={app ? "The 6-digit code the new app shows" : "Code from your app, or a recovery code"}
                autoComplete="one-time-code"
                value={typed.code}
                onChange={(event) => setTyped((now) => ({ ...now, code: event.target.value }))}
              />
              <div className="flex gap-2">
                <Button
                  type="submit"
                  variant="primary"
                  size="lg"
                  stretch="auto"
                  label={asking ? ASKING[asking] : "Confirm"}
                  disabled={busy || !typed.code.trim()}
                />
                <Button variant="secondary" size="lg" stretch="auto" label="Cancel" onClick={close} />
              </div>
            </form>
          )}
        </>
      )}
      {problem && (
        <p role="alert" className="text-body-sm-regular text-danger-primary">
          {problem}
        </p>
      )}
    </section>
  );
}
