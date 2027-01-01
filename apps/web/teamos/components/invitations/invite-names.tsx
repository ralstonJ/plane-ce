/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import type { Control, FieldErrors } from "react-hook-form";
import { Controller, useController, useWatch } from "react-hook-form";
import { useEffect } from "react";
import { EUserPermissions } from "@plane/constants";
import { CheckboxField } from "@makeplane/propel/components/checkbox-field";
import { InputField } from "@makeplane/propel/components/input-field";
import { useTeamosIsSuperAdmin } from "@/teamos/components/members/instance-admin";

/**
 * The name of whom one row of Plane's invite form invites, which the form sends beside the address and role, and
 * whether it invites them as a super user (an instance admin: ADR 0023).
 */
export type TTeamosInviteName = { first_name?: string; last_name?: string; instance_admin?: boolean };

type TRow = { email: string; role: number } & TTeamosInviteName;

const SUPER_USER_HINT =
  "They also become an instance admin, with God mode, as you are. Only the super admin can send this invitation.";
type TForm = { emails: TRow[] };

const LENGTH = 255;

/**
 * First and last name under each address of Plane's invite form (ADR 0022). The account set up from the invitation
 * link takes them, so the invited person is not asked for a name. The first name is required, as the server says.
 */
export function TeamosInviteNameFields<T extends TForm>({
  index,
  control,
  errors,
  workspaceSlug,
}: {
  index: number;
  control: Control<T>;
  errors?: FieldErrors<T>;
  workspaceSlug?: string;
}) {
  const form = control as unknown as Control<TForm>;
  const rowErrors = (errors as FieldErrors<TForm> | undefined)?.emails?.[index];
  return (
    <>
      <div className="mt-2 grid grid-cols-2 gap-2">
        <Controller
          control={form}
          name={`emails.${index}.first_name`}
          rules={{
            validate: (value) => (value ?? "").trim() !== "" || "Type their first name.",
            maxLength: { value: LENGTH, message: `Keep the name to ${LENGTH} characters.` },
          }}
          render={({ field: { value, onChange, ref } }) => (
            <InputField
              ref={ref}
              size="md"
              orientation="vertical"
              name={`emails.${index}.first_name`}
              label="First name"
              required
              value={value ?? ""}
              onChange={(event) => onChange(event.target.value)}
              error={rowErrors?.first_name?.message}
            />
          )}
        />
        <Controller
          control={form}
          name={`emails.${index}.last_name`}
          rules={{ maxLength: { value: LENGTH, message: `Keep the name to ${LENGTH} characters.` } }}
          render={({ field: { value, onChange, ref } }) => (
            <InputField
              ref={ref}
              size="md"
              orientation="vertical"
              name={`emails.${index}.last_name`}
              label="Last name"
              value={value ?? ""}
              onChange={(event) => onChange(event.target.value)}
              error={rowErrors?.last_name?.message}
            />
          )}
        />
      </div>
      {workspaceSlug && <TeamosSuperUserField index={index} control={form} workspaceSlug={workspaceSlug} />}
    </>
  );
}

/**
 * "Super user" under an address invited as Admin, for the super admin only (ADR 0023): whoever accepts the invitation
 * also becomes an instance admin. The server refuses it from anyone else, and for a role other than Admin.
 */
function TeamosSuperUserField({
  index,
  control,
  workspaceSlug,
}: {
  index: number;
  control: Control<TForm>;
  workspaceSlug: string;
}) {
  const isSuperAdmin = useTeamosIsSuperAdmin(workspaceSlug);
  const role = useWatch({ control, name: `emails.${index}.role` });
  const { field } = useController({ control, name: `emails.${index}.instance_admin` });
  const shown = isSuperAdmin && Number(role) === EUserPermissions.ADMIN;
  const { value, onChange } = field;
  // Not invited as Admin any more: not a super user either, so the server does not refuse the row.
  useEffect(() => {
    if (!shown && value) onChange(false);
  }, [shown, value, onChange]);
  if (!shown) return null;
  return (
    <div className="mt-2" title={SUPER_USER_HINT}>
      <CheckboxField
        size="md"
        label="Super user (instance admin)"
        checked={value === true}
        onCheckedChange={(checked) => onChange(checked === true)}
      />
    </div>
  );
}
