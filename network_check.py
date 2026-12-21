"""Exercise public HTTPS and network isolation in a real Docker worker."""

import asyncio
import os
import tempfile


async def main():
    from gateway import tunnel

    with tempfile.TemporaryDirectory() as folder:
        os.chmod(folder, 0o711)
        path = folder + "/proxy"
        async with await asyncio.start_unix_server(tunnel, path):
            os.chmod(path, 0o666)
            proc = await asyncio.create_subprocess_exec(
                "docker",
                "run",
                "--rm",
                "--read-only",
                "--cap-drop",
                "ALL",
                "--security-opt",
                "no-new-privileges",
                "--network",
                "none",
                "-v",
                folder + ":/run/rz:ro",
                "rz-worker",
                "sh",
                "-ec",
                """
                socat TCP-LISTEN:8899,bind=127.0.0.1,reuseaddr,fork UNIX-CONNECT:/run/rz/proxy &
                sleep 1
                test "$(ls -d /sys/class/net/*/ | cut -d/ -f5)" = lo
                curl -fsS --max-time 15 https://example.org/ >/dev/null
                test "$(curl -s --max-time 5 -o /dev/null -w '%{http_connect}' https://10.0.0.1/ || true)" = 403
                echo 'Public HTTPS passed, private tunnel blocked, loopback only'
                """,
            )
            assert await asyncio.wait_for(proc.wait(), 30) == 0


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as d:
        os.chdir(d)
        asyncio.run(main())
