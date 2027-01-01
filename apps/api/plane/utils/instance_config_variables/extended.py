# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from plane.teamos.mail import graph_config_variables  # TEAMOS: the Microsoft Graph email settings
from plane.teamos.two_factor import two_factor_config_variables  # TEAMOS: whether two-factor sign-in is required

# TEAMOS: begin (the Microsoft Graph email settings, two-factor sign-in)
# extended_config_variables = []
extended_config_variables = [*graph_config_variables, *two_factor_config_variables]
# TEAMOS: end
