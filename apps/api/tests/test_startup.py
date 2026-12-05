import os
import subprocess
from pathlib import Path

import pytest


@pytest.mark.parametrize("failures,attempts,started", [(0, 1, True), (2, 3, True), (3, 3, False)])
def test_startup_requires_successful_migrations(tmp_path, failures, attempts, started):
    scripts = {
        "alembic": """#!/bin/sh
n=0
[ ! -f "$STATE/attempts" ] || read -r n < "$STATE/attempts"
n=$((n + 1))
echo "$n" > "$STATE/attempts"
[ "$n" -gt "$FAILURES" ]
""",
        "sleep": "#!/bin/sh\nexit 0\n",
        "uvicorn": '#!/bin/sh\necho "$*" > "$STATE/server"\n',
    }
    for name, content in scripts.items():
        executable = tmp_path / name
        executable.write_text(content)
        executable.chmod(0o755)
    result = subprocess.run(
        ["/bin/sh", str(Path(__file__).parents[1] / "start.sh")],
        env={**os.environ, "PATH": str(tmp_path), "STATE": str(tmp_path), "FAILURES": str(failures)},
        capture_output=True,
        text=True,
        timeout=5,
        check=False,
    )
    assert int((tmp_path / "attempts").read_text()) == attempts
    assert (tmp_path / "server").exists() is started
    assert result.returncode == (0 if started else 1)
    if started:
        assert "driftguard.main:app" in (tmp_path / "server").read_text()
    else:
        assert "API startup aborted" in result.stderr
