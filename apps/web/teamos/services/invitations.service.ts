/**
 * Copyright (c) 2026-present Axxion and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 */

import type {
  TTeamosInvitations,
  TTeamosInviteJoined,
  TTeamosInviteLink,
  TTeamosResentInvitation,
} from "@/teamos/types";
import { TeamosAPIService } from "./api.service";

/** The workspace's invitations for Plane's Members settings (apps/api/plane/teamos/invitations.py), for an admin. */
export class TeamosInvitationsService extends TeamosAPIService {
  /** When each invitation was sent and expires. */
  async list(workspaceSlug: string): Promise<TTeamosInvitations> {
    return this.read<TTeamosInvitations>(`/api/teamos/workspaces/${workspaceSlug}/invitations/`);
  }

  /** "Resend invite": a new invitation to the same address, valid for its days again. */
  async resend(workspaceSlug: string, invitationId: string): Promise<TTeamosResentInvitation> {
    return this.send<TTeamosResentInvitation>(
      "post",
      `/api/teamos/workspaces/${workspaceSlug}/invitations/${invitationId}/resend/`
    );
  }
}

/**
 * The link in an invitation email (apps/api/plane/teamos/invite_links.py): open to anyone holding it. The token
 * goes in the JSON body, never in the API's address, which access logs and the request log write (ADR 0022).
 */
export class TeamosInviteLinkService extends TeamosAPIService {
  private path(action = "") {
    return `/api/teamos/invite/${action}`;
  }

  /** The invitation, and what its holder does next. A POST only to keep the token out of the address. */
  async details(token: string): Promise<TTeamosInviteLink> {
    return this.send<TTeamosInviteLink>("post", this.path(), { token });
  }

  /** Someone new: the invited address's account, signed in and a member of the workspace. No code is mailed. */
  async setUp(
    token: string,
    account: { first_name?: string; last_name?: string; password?: string }
  ): Promise<TTeamosInviteJoined> {
    return this.send<TTeamosInviteJoined>("post", this.path("set-up/"), { ...account, token });
  }

  /** The signed-in person, whose address the invitation is for, joins the workspace. */
  async join(token: string): Promise<TTeamosInviteJoined> {
    return this.send<TTeamosInviteJoined>("post", this.path("join/"), { token });
  }
}
