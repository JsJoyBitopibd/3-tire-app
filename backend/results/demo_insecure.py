"""DEMO ONLY - a deliberately insecure file.

It exists to prove that the SonarQube Quality Gate blocks bad code:
the hard-coded passwords below break rule python:S2068, the Security
rating drops below A, the gate fails, and the CI pipeline stops before
any image is built or deployed.

First try (commit 9788ff1) used `db_password = "..."`: SonarQube did not
flag that name, so the gate passed. This version uses the same shape that
SonarQube flagged in config/settings.py during Task 9: a "PASSWORD" entry
in a Django-style settings dictionary.

Nothing imports this file. It is removed again (git revert) right after the demo.
"""

password = "SuperSecret123"

DEMO_DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": "results",
        "USER": "results",
        "PASSWORD": "SuperSecret123",
        "HOST": "postgres",
        "PORT": "5432",
    }
}
