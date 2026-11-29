# SPDX-License-Identifier: LGPL-2.1-or-later
"""Shop Floor Setup Sheet: a printable sheet for the machine operator, made from a CAM job."""

import os

VERSION = "0.1.0"
HERE = os.path.dirname(__file__)
ICON = os.path.join(HERE, "resources", "ShopFloorSetupSheet.svg")
SETTINGS_ICON = os.path.join(HERE, "resources", "ShopFloorSetupSheetSettings.svg")
TEMPLATE = os.path.join(HERE, "templates", "default.html")
