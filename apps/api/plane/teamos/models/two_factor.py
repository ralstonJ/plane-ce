# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""The second step of sign-in (two_factor.py, ADR 0028). An account's, not a workspace's: a person signs in once
for every workspace they are in."""

from django.db import models

from ..plane import User
from .base import PLANE, TeamosModel


class TwoFactor(TeamosModel):
    """A person's authenticator app. There is a row only once they have typed a right code from it."""

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name=PLANE)
    # Encrypted as Plane encrypts God mode's secrets, with SECRET_KEY.
    secret = models.TextField()
    # The 30-second step of the last code taken: a code works once.
    last_step = models.BigIntegerField(default=0)
    # Hashes of the recovery codes not used yet.
    recovery_hashes = models.JSONField(default=list)
    failures = models.PositiveSmallIntegerField(default=0)
    locked_until = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "teamos_two_factor"


class RememberedBrowser(TeamosModel):
    """A browser a person asked not to be asked again in. Its token is in that browser's cookie; here is only its
    SHA-256 hash."""

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name=PLANE)
    token_hash = models.CharField(max_length=64, unique=True)
    user_agent = models.CharField(max_length=300, blank=True, default="")
    expires_at = models.DateTimeField()

    class Meta:
        db_table = "teamos_remembered_browser"
