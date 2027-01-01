/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { Button } from "@makeplane/propel/components/button";
import { Checkbox } from "@makeplane/propel/components/checkbox";
import { InputField } from "@makeplane/propel/components/input-field";
import { API_BASE_URL } from "@plane/constants";

/*
 * The page that asks for the second step of sign-in (ADR 0028). The web app and God mode each build from their own
 * folder, so this file is in both, the same: apps/web/teamos/components/second-step/ and
 * apps/admin/teamos/components/second-step/. Change both.
 */

/** What an authenticator app needs: the key, and its QR code as an SVG path (plane/teamos/two_factor.py). */
export type TAuthenticatorApp = { secret: string; qr: { size: number; path: string } };

type TWaiting = { email: string; next: "code" | "set_up"; remember_days: number; app?: TAuthenticatorApp };
type TSignedIn = { redirect: string; recovery_codes: string[] | null };

/** Asks our API without Plane's service, which would send a refused sign-in away before its reason is read. */
async function ask<T>(url: string, body?: object): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${url}`, {
    credentials: "include",
    ...(body && {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  });
  const data: unknown = await response.json().catch(() => null);
  if (response.ok) return data as T;
  const said = data && typeof data === "object" && "error" in data ? data.error : null;
  const failure = new Error(typeof said === "string" && said ? said : `The server answered ${response.status}.`);
  failure.name = response.status === 401 ? "SignInAgain" : "Refused";
  throw failure;
}

/** The QR code to scan, black on white in every theme so that a phone reads it, and the key to type instead. */
export function ScanTheApp({ app }: { app: TAuthenticatorApp }) {
  return (
    <div className="flex flex-col gap-3">
      <p className="text-body-sm-regular text-secondary">
        Scan this with an authenticator app, such as Microsoft Authenticator or Google Authenticator.
      </p>
      <svg
        role="img"
        aria-label="QR code for your authenticator app"
        viewBox={`0 0 ${app.qr.size} ${app.qr.size}`}
        shapeRendering="crispEdges"
        className="size-48 self-center rounded-md"
      >
        <rect width="100%" height="100%" fill="#ffffff" />
        <path d={app.qr.path} fill="#000000" />
      </svg>
      <p className="text-body-sm-regular text-secondary">
        Can&apos;t scan it? Type this key into the app:{" "}
        <code className="[overflow-wrap:anywhere] text-primary select-all">
          {app.secret.match(/.{1,4}/g)?.join(" ")}
        </code>
      </p>
    </div>
  );
}

/** The recovery codes, shown once. */
export function RecoveryCodes({ codes, onDone, done }: { codes: string[]; onDone: () => void; done: string }) {
  const [copied, setCopied] = useState<string | null>(null);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(codes.join("\n"));
      setCopied("Copied.");
    } catch {
      setCopied("Your browser did not allow copying. Select the codes and copy them.");
    }
  };
  return (
    <div className="flex flex-col gap-4">
      <p className="text-body-sm-regular text-secondary">
        Save these recovery codes somewhere safe. If you lose your phone, each one signs you in once. They are not shown
        again.
      </p>
      <ul className="grid grid-cols-1 gap-2 rounded-md border border-subtle bg-layer-1 p-4 sm:grid-cols-2">
        {codes.map((code) => (
          <li key={code}>
            <code className="text-body-sm-regular text-primary">{code}</code>
          </li>
        ))}
      </ul>
      {copied && (
        <p role="status" className="text-body-sm-regular text-secondary">
          {copied}
        </p>
      )}
      <div className="flex gap-2">
        <Button variant="secondary" size="lg" stretch="auto" label="Copy codes" onClick={() => void copy()} />
        <Button variant="primary" size="lg" stretch="auto" label={done} onClick={onDone} />
      </div>
    </div>
  );
}

export function SecondStep({ url, signIn }: { url: string; signIn: string }) {
  const [waiting, setWaiting] = useState<TWaiting | null>(null);
  const [signedIn, setSignedIn] = useState<TSignedIn | null>(null);
  const [code, setCode] = useState("");
  const [remember, setRemember] = useState(false);
  const [problem, setProblem] = useState<Error | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    ask<TWaiting>(url).then(setWaiting, (failure: Error) => setProblem(failure));
  }, [url]);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setProblem(null);
    try {
      const answer = await ask<TSignedIn>(url, { code, remember });
      // Recovery codes are shown before the sign-in goes on. Otherwise the button stays busy until the page has gone.
      if (answer.recovery_codes) setSignedIn(answer);
      else window.location.assign(answer.redirect);
    } catch (failure) {
      setProblem(failure as Error);
      setCode("");
      setBusy(false);
    }
  };

  const again = problem?.name === "SignInAgain";
  const heading = signedIn
    ? "Save your recovery codes"
    : waiting?.next === "set_up"
      ? "Set up two-factor sign-in"
      : "Enter your sign-in code";

  return (
    <main className="flex h-full min-h-screen w-full items-center justify-center overflow-y-auto bg-surface-1 px-6 py-10">
      <div className="flex w-full max-w-md flex-col gap-6 rounded-lg border border-subtle bg-surface-1 p-8 shadow-raised-100">
        <h1 className="text-h4-medium text-primary">{again ? "Sign in again" : heading}</h1>
        {signedIn?.recovery_codes && (
          <RecoveryCodes
            codes={signedIn.recovery_codes}
            done="I saved them, continue"
            onDone={() => window.location.assign(signedIn.redirect)}
          />
        )}
        {!signedIn && !waiting && !problem && <p className="text-body-sm-regular text-tertiary">Loading…</p>}
        {!signedIn && waiting && !again && (
          <form className="flex flex-col gap-4" onSubmit={(event) => void submit(event)} noValidate>
            {waiting.app ? (
              <ScanTheApp app={waiting.app} />
            ) : (
              <p className="text-body-sm-regular text-secondary">
                Open your authenticator app and type the code it shows for {waiting.email}. Lost your phone? Type a
                recovery code, or ask your administrator to reset it.
              </p>
            )}
            <InputField
              size="lg"
              orientation="vertical"
              name="code"
              label={waiting.app ? "The 6-digit code the app shows" : "Code"}
              autoComplete="one-time-code"
              // oxlint-disable-next-line jsx-a11y/no-autofocus -- the only field of a page that asks for a code
              autoFocus
              required
              value={code}
              onChange={(event) => setCode(event.target.value)}
            />
            <Checkbox
              label={`Don't ask again in this browser for ${waiting.remember_days} days`}
              stretch="auto"
              checked={remember}
              onCheckedChange={setRemember}
            />
            {problem && (
              <p role="alert" className="text-body-sm-regular text-danger-primary">
                {problem.message}
              </p>
            )}
            <Button
              type="submit"
              variant="primary"
              size="lg"
              stretch="full"
              label={busy ? "Checking…" : "Continue"}
              disabled={busy || !code.trim()}
            />
          </form>
        )}
        {problem && (again || !waiting) && (
          <p role="alert" className="text-body-sm-regular text-secondary">
            {problem.message}
          </p>
        )}
        {!signedIn && (
          <a href={signIn} className="text-body-sm-medium text-accent-primary hover:underline">
            Back to sign in
          </a>
        )}
      </div>
    </main>
  );
}
