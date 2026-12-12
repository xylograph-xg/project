"""Run the public atlas CLI without importing its private graph implementation."""
import json
import os
import subprocess
import sys

from research_paths import ATLAS, ATLAS_OUT, ROOT


def run_atlas(script, *args, timeout=90):
    path = ATLAS / script
    if not path.is_file():
        raise ValueError(f"缺少 {path}，请用 FOMULA_ROOT 指定图谱源码目录")
    env = dict(os.environ, FOMULA_OUT=str(ATLAS_OUT), REASONING_ROOT=str(ROOT))
    if script == "build.py" or args[:1] == ("physics",):
        env.setdefault("REASONING_PYTHON", sys.executable)
    try:
        result = subprocess.run([sys.executable, path, *args], env=env, timeout=timeout,
                                capture_output=True, check=True)
    except subprocess.TimeoutExpired as exc:
        raise ValueError(f"{script} 超时（{timeout} 秒），请先核对当前发布状态") from exc
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or b"").decode(errors="replace").strip().splitlines()
        reason = detail[-1][:500] if detail else "无错误信息"
        raise ValueError(f"{script} 失败（退出码 {exc.returncode}）：{reason}") from exc
    if result.stderr:
        print(result.stderr.decode(errors="replace").rstrip(), file=sys.stderr)
    return result.stdout


def query(kind, *options, snapshot=None):
    args = [kind, *options, "--trust", "execute"]
    if snapshot:
        args.extend(["--snapshot", snapshot.resolve()])
    try:
        packet = json.loads(run_atlas("study.py", *args))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ValueError(f"study.py {kind} 返回的 JSON 无效：{exc}") from exc
    if not isinstance(packet, dict) or not packet.get("snapshot"):
        raise ValueError(f"study.py {kind} 未返回带快照指纹的对象")
    return packet


def parse_args(parser):
    # Old invocations already used execute, regardless of the flag.
    parser.add_argument("--include-unverified", action="store_true",
                        help="已弃用，仅兼容旧命令，始终按 execute 校验")
    args = parser.parse_args()
    if args.include_unverified:
        print("--include-unverified 已弃用，请移除此参数。仍只使用通过 execute 校验的签名。", file=sys.stderr)
    return args
