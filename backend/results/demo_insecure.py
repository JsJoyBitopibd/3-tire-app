"""DEMO ONLY - a deliberately insecure file.

It exists to prove that the SonarQube Quality Gate blocks bad code:
the hard-coded password below breaks rule python:S2068, the Security
rating drops below A, the gate fails, and the CI pipeline stops before
any image is built or deployed.

Nothing imports this file. It is removed again (git revert) right after the demo.
"""

db_password = "SuperSecret123"


def demo_connection_settings():
    return {"user": "results", "password": db_password}
