"""Account — the admin's dashboard, or a person's own account page.

Gil, 2026-09-28: *"make a tab for admin with dashboard and all relevant things
for admin to control properly, and … for users also tab which is a minimal
amount with what they are allowed to do"*. ONE tab whose content follows the
signed-in person's role, rather than two tabs of which one is always wrong for
whoever is looking: the admin gets the dashboard (every user, their devices,
sign-in policy, auto sign-out, what he sees of whom, vocabulary sharing,
resets, sign-outs); anyone else gets their own sharing, their two settings,
their password, and Sign out.

Its sign-in, people and sharing routes are `assistant/users/routes.py` (the
users surface owns them); its own History route (`GET /history`, TASKS 63)
ships here, in `features/account/routes.py`. NOT pinned — Gil asked for it as a
switch in Settings › Tabs like the others (2026-09-28). Hiding it hides no
control: the Mac's toolbar chip and the phone's Settings › Account still reach
the same pages, sign-out included.
"""

from __future__ import annotations

from assistant.features.base import Feature


class AccountFeature(Feature):
    name = "account"
    label = "MACAccount"
    icon = "person.crop.circle"
    mac_icon = "user_circle"
    order = 90
    pinned = False
    default_visible = True

    def blueprint(self):
        from assistant.features.account.routes import blueprint
        return blueprint

    def panel(self):
        from assistant.calendar_ui.account_panel import AccountPanel
        return AccountPanel
