/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import { WEB_BASE_URL } from "@plane/constants";

/**
 * "Forgot password?" under God mode's password. Plane has no reset in God mode, but the instance admin's password is
 * the one of their Plane account, so Plane's own reset in the web app (/accounts/forgot-password) emails them a link to
 * set a new one; they sign in to God mode with it after. The address typed above is carried over.
 */
export function TeamosForgotPassword({ email }: { email: string }) {
  const query = email.trim() ? `?email=${encodeURIComponent(email.trim())}` : "";
  return (
    <div className="flex justify-end">
      <a
        href={`${WEB_BASE_URL}/accounts/forgot-password${query}`}
        className="text-body-xs-medium text-accent-primary hover:underline"
      >
        Forgot password?
      </a>
    </div>
  );
}
