/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import type { ReactNode } from "react";
import { useState } from "react";
import type { Control, RegisterOptions } from "react-hook-form";
import { Controller, useForm } from "react-hook-form";
import { HideOutline, ShowOutline } from "@makeplane/propel/icons";
import { Icon } from "@makeplane/propel/components/icon";
import { IconButton } from "@makeplane/propel/components/icon-button";
import { InputField } from "@makeplane/propel/components/input-field";
import { Button } from "@makeplane/propel/components/button";
import type { IFormattedInstanceConfiguration } from "@plane/types";
import { setToast } from "@plane/blocks/toast";
import { useInstance } from "@/hooks/store";
import { SendTestEmailModal } from "@/app/(all)/(dashboard)/email/test-email-modal";

/** EMAIL_HOST while Graph sends: Plane decides "is email set up?" from it (plane/teamos/mail.py, GRAPH_HOST). */
export const GRAPH_HOST = "graph.microsoft.com";
/** Days before the client secret expires that God mode starts warning. */
const WARN_DAYS = 30;

type TProvider = "smtp" | "graph";

type GraphFormValues = {
  GRAPH_TENANT_ID: string;
  GRAPH_CLIENT_ID: string;
  GRAPH_CLIENT_SECRET: string;
  GRAPH_SECRET_EXPIRES_ON: string;
  SENDER_ADDRESS: string;
  SENDER_NAME: string;
};

/** "Name <address>" or "address", as Plane keeps EMAIL_FROM, split in two. */
export function splitSender(from: string): { name: string; address: string } {
  const match = /^\s*"?([^"<]*?)"?\s*<([^>]+)>\s*$/.exec(from ?? "");
  if (match) return { name: match[1].trim(), address: match[2].trim() };
  return { name: "", address: (from ?? "").trim() };
}

/** The two halves put back as EMAIL_FROM. */
export function joinSender(name: string, address: string): string {
  const cleanName = name.trim().replace(/["<>]/g, "");
  return cleanName ? `${cleanName} <${address.trim()}>` : address.trim();
}

/** Whole days from today until the date (YYYY-MM-DD), or undefined when there is no date. */
export function daysUntil(date: string, today: Date = new Date()): number | undefined {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(date ?? "")) return undefined;
  const [y, m, d] = date.split("-").map(Number);
  const end = Date.UTC(y, m - 1, d);
  const start = Date.UTC(today.getFullYear(), today.getMonth(), today.getDate());
  return Math.round((end - start) / 86_400_000);
}

const GUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

function ProviderCard(props: { selected: boolean; title: ReactNode; description: string; onSelect: () => void }) {
  const { selected, title, description, onSelect } = props;
  return (
    <button
      type="button"
      role="radio"
      aria-checked={selected}
      onClick={onSelect}
      className={`flex items-start gap-3 rounded-md border px-4 py-3 text-left ${
        selected ? "border-accent-strong bg-accent-subtle" : "border-subtle hover:border-strong"
      }`}
    >
      <span
        className={`mt-0.5 grid size-4 shrink-0 place-items-center rounded-full border ${
          selected ? "border-accent-strong" : "border-strong"
        }`}
      >
        {selected && <span className="size-2 rounded-full bg-accent-primary" />}
      </span>
      <span>
        <span className="block text-body-sm-medium text-primary">{title}</span>
        <span className="block text-caption-md-regular text-tertiary">{description}</span>
      </span>
    </button>
  );
}

function MicrosoftLogo() {
  return (
    <span aria-hidden className="mr-1.5 inline-grid grid-cols-2 gap-px align-[-1px]">
      <span className="size-[6px] bg-[#f25022]" />
      <span className="size-[6px] bg-[#7fba00]" />
      <span className="size-[6px] bg-[#00a4ef]" />
      <span className="size-[6px] bg-[#ffb900]" />
    </span>
  );
}

/** What God mode says about the client secret's expiry date: nothing, a warning, or that mail has stopped. */
export function expiryNotice(days: number | undefined): { tone: "warn" | "danger"; text: string } | undefined {
  if (days === undefined || days > WARN_DAYS) return undefined;
  if (days < 0)
    return { tone: "danger", text: "The client secret has expired: TeamOS can't send email until you add a new one." };
  if (days === 0)
    return { tone: "danger", text: "The client secret expires today. Add a new one now so email keeps working." };
  return {
    tone: "warn",
    text: `The client secret expires in ${days} day${days === 1 ? "" : "s"}. Add a new one before then so email keeps working.`,
  };
}

/** One field of the Graph form: Plane's ControllerInput, with rules of its own and a date input. */
function Field(props: {
  control: Control<GraphFormValues>;
  name: keyof GraphFormValues;
  type: "text" | "password" | "date";
  label: string;
  description: string;
  placeholder: string;
  required: boolean;
  rules?: RegisterOptions<GraphFormValues, keyof GraphFormValues>;
}) {
  const { control, name, type, label, description, placeholder, required, rules } = props;
  const [showSecret, setShowSecret] = useState(false);
  return (
    <Controller
      control={control}
      name={name}
      rules={rules ?? { required: required ? `${label} is required.` : false }}
      render={({ field: { value, onChange, onBlur, ref }, fieldState }) => (
        <InputField
          size="lg"
          orientation="vertical"
          id={name}
          name={name}
          type={type === "password" && showSecret ? "text" : type}
          label={label}
          required={required}
          value={value ?? ""}
          onChange={onChange}
          onBlur={onBlur}
          ref={ref}
          error={fieldState.error ? (fieldState.error.message ?? `${label} is invalid.`) : undefined}
          hint={description}
          placeholder={placeholder}
          autoComplete={type === "password" ? "off" : undefined}
          endIcon={
            type === "password" ? (
              <IconButton
                variant="ghost"
                size="sm"
                aria-label={showSecret ? "Hide client secret" : "Show client secret"}
                aria-pressed={showSecret}
                icon={<Icon icon={showSecret ? HideOutline : ShowOutline} />}
                onClick={() => setShowSecret((visible) => !visible)}
              />
            ) : undefined
          }
        />
      )}
    />
  );
}

function GraphEmailForm({ config }: { config: IFormattedInstanceConfiguration }) {
  const { updateInstanceConfigurations } = useInstance();
  const [isTestOpen, setIsTestOpen] = useState(false);
  const sender = splitSender(config.EMAIL_FROM);
  const {
    handleSubmit,
    control,
    reset,
    watch,
    formState: { isValid, isDirty, isSubmitting },
  } = useForm<GraphFormValues>({
    mode: "onChange",
    defaultValues: {
      GRAPH_TENANT_ID: config.GRAPH_TENANT_ID ?? "",
      GRAPH_CLIENT_ID: config.GRAPH_CLIENT_ID ?? "",
      GRAPH_CLIENT_SECRET: config.GRAPH_CLIENT_SECRET ?? "",
      GRAPH_SECRET_EXPIRES_ON: config.GRAPH_SECRET_EXPIRES_ON ?? "",
      SENDER_ADDRESS: sender.address,
      SENDER_NAME: sender.name,
    },
  });
  // Saved as Microsoft 365 already: the test email goes through Graph, so it can be sent before any change.
  const isSaved = config.EMAIL_PROVIDER === "graph" && config.ENABLE_SMTP === "1";
  const notice = expiryNotice(daysUntil(watch("GRAPH_SECRET_EXPIRES_ON")));

  const onSubmit = async (values: GraphFormValues) => {
    const payload: Partial<IFormattedInstanceConfiguration> = {
      EMAIL_PROVIDER: "graph",
      ENABLE_SMTP: "1",
      EMAIL_HOST: GRAPH_HOST,
      // Turning email off blanks the port, and Plane's senders read it as a number even when Graph sends.
      EMAIL_PORT: "587",
      EMAIL_FROM: joinSender(values.SENDER_NAME, values.SENDER_ADDRESS),
      GRAPH_TENANT_ID: values.GRAPH_TENANT_ID.trim(),
      GRAPH_CLIENT_ID: values.GRAPH_CLIENT_ID.trim(),
      GRAPH_CLIENT_SECRET: values.GRAPH_CLIENT_SECRET.trim(),
      GRAPH_SECRET_EXPIRES_ON: values.GRAPH_SECRET_EXPIRES_ON,
    };
    try {
      await updateInstanceConfigurations(payload);
      reset(values);
      setToast({ type: "success", title: "Saved", message: "TeamOS now sends email through Microsoft 365." });
    } catch (err) {
      const message = (err as { error?: string } | undefined)?.error ?? "The settings were not saved. Try again.";
      setToast({ type: "error", title: "Not saved", message });
    }
  };

  const guidRule = (label: string) => ({
    required: `${label} is required.`,
    pattern: { value: GUID, message: `${label} looks like 00000000-0000-0000-0000-000000000000.` },
  });

  return (
    <div className="space-y-8">
      <SendTestEmailModal isOpen={isTestOpen} handleClose={() => setIsTestOpen(false)} />

      {notice && (
        <div
          role="status"
          className={`max-w-4xl rounded-md border px-4 py-3 text-body-xs-regular ${
            notice.tone === "danger"
              ? "border-danger-subtle bg-danger-subtle text-danger-primary"
              : "border-warning-subtle bg-warning-subtle text-warning-primary"
          }`}
        >
          {notice.text}
        </div>
      )}

      <div className="grid w-full max-w-4xl grid-cols-1 items-start gap-10 lg:grid-cols-2">
        <Field
          control={control}
          type="text"
          name="GRAPH_TENANT_ID"
          label="Directory (tenant) ID"
          description="Entra ID › App registrations › your app › Overview."
          placeholder="00000000-0000-0000-0000-000000000000"
          required={true}
          rules={guidRule("Directory (tenant) ID")}
        />
        <Field
          control={control}
          type="text"
          name="GRAPH_CLIENT_ID"
          label="Application (client) ID"
          description="On the same Overview page."
          placeholder="00000000-0000-0000-0000-000000000000"
          required={true}
          rules={guidRule("Application (client) ID")}
        />
        <Field
          control={control}
          type="password"
          name="GRAPH_CLIENT_SECRET"
          label="Client secret"
          description="The secret's Value, not its Secret ID (Certificates & secrets). Stored encrypted."
          placeholder="Client secret value"
          required={true}
        />
        <Field
          control={control}
          type="date"
          name="GRAPH_SECRET_EXPIRES_ON"
          label="Client secret expires on"
          description={`Optional. God mode warns you ${WARN_DAYS} days before, because email stops when the secret expires.`}
          placeholder="YYYY-MM-DD"
          required={false}
        />
        <Field
          control={control}
          type="text"
          name="SENDER_ADDRESS"
          label="Send from mailbox"
          description="A user or shared mailbox in this Microsoft 365 tenant. Everyone gets TeamOS email from this address."
          placeholder="teamos@yourdomain.com"
          required={true}
          rules={{
            required: "Send from mailbox is required.",
            pattern: { value: /^[^\s@<>"]+@[^\s@<>"]+\.[^\s@<>"]+$/, message: "Type an email address." },
          }}
        />
        <Field
          control={control}
          type="text"
          name="SENDER_NAME"
          label="Sender name"
          description="Optional. Shown beside the address in people's inboxes."
          placeholder="TeamOS"
          required={false}
        />
      </div>

      <div className="flex max-w-4xl items-center gap-4 py-1">
        <Button
          variant="primary"
          size="md"
          stretch="auto"
          onClick={handleSubmit(onSubmit)}
          loading={isSubmitting}
          disabled={!isValid || (!isDirty && isSaved)}
          label={isSubmitting ? "Saving" : "Save changes"}
        />
        <Button
          variant="secondary"
          size="md"
          stretch="auto"
          onClick={() => setIsTestOpen(true)}
          disabled={!isSaved || isDirty}
          label="Send test email"
        />
        {(!isSaved || isDirty) && (
          <span className="text-caption-md-regular text-tertiary">
            Save first: the test email uses the saved settings.
          </span>
        )}
      </div>
    </div>
  );
}

type Props = {
  config: IFormattedInstanceConfiguration;
  /** Plane's own SMTP form, given the settings it should start from. */
  smtpForm: (config: IFormattedInstanceConfiguration) => ReactNode;
};

/**
 * God mode › Email's body: how TeamOS sends email, SMTP (Plane's form) or Microsoft 365 through Microsoft Graph
 * (plane/teamos/mail.py). Choosing one only shows its form; nothing changes until that form is saved.
 */
export function TeamosEmailSettings({ config, smtpForm }: Props) {
  const saved: TProvider = config.EMAIL_PROVIDER === "graph" ? "graph" : "smtp";
  const [provider, setProvider] = useState<TProvider>(saved);
  // Plane's form should not start from the placeholder host Graph keeps in EMAIL_HOST.
  const smtpConfig =
    saved === "graph" ? { ...config, EMAIL_HOST: "", EMAIL_HOST_USER: "", EMAIL_HOST_PASSWORD: "" } : config;

  return (
    <div className="space-y-8">
      <div className="max-w-4xl">
        <span className="mb-2 block text-body-xs-medium text-primary">Send emails with</span>
        <div role="radiogroup" aria-label="Send emails with" className="grid grid-cols-1 gap-3 lg:grid-cols-2">
          <ProviderCard
            selected={provider === "smtp"}
            onSelect={() => setProvider("smtp")}
            title="SMTP server"
            description="Gmail, a mail relay, SendGrid, or any server that takes a username and password."
          />
          <ProviderCard
            selected={provider === "graph"}
            onSelect={() => setProvider("graph")}
            title={
              <>
                <MicrosoftLogo />
                Microsoft 365
              </>
            }
            description="Sends through Microsoft Graph with an Entra ID app. No SMTP password needed."
          />
        </div>
        {provider !== saved && (
          <p className="mt-2 text-caption-md-regular text-tertiary">
            TeamOS keeps sending with {saved === "graph" ? "Microsoft 365" : "SMTP"} until you save this form.
          </p>
        )}
      </div>
      {provider === "graph" ? <GraphEmailForm config={config} /> : smtpForm(smtpConfig)}
    </div>
  );
}
