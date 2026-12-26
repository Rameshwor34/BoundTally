"""Run the integration suite against a separate, disposable DB in the demo container."""

import os
import subprocess
import sys

from enterprise_demo import scratch_database, setup

if __name__ == "__main__":
    runtime, _ = setup()
    with scratch_database(runtime) as (owner, runtime):
        env = dict(os.environ, AGENTSHIELD_TEST_OWNER=owner, AGENTSHIELD_TEST_DB=runtime)
        sys.exit(subprocess.call([sys.executable, "-m", "pytest", "-q", *sys.argv[1:]], env=env))
