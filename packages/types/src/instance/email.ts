/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

export type TInstanceEmailConfigurationKeys =
  | "EMAIL_HOST"
  | "EMAIL_PORT"
  | "EMAIL_HOST_USER"
  | "EMAIL_HOST_PASSWORD"
  | "EMAIL_USE_TLS"
  | "EMAIL_USE_SSL"
  | "EMAIL_FROM"
  | "ENABLE_SMTP"
  // TEAMOS: begin (Microsoft 365 through Microsoft Graph, beside SMTP)
  | "EMAIL_PROVIDER"
  | "GRAPH_TENANT_ID"
  | "GRAPH_CLIENT_ID"
  | "GRAPH_CLIENT_SECRET"
  | "GRAPH_SECRET_EXPIRES_ON";
// TEAMOS: end
